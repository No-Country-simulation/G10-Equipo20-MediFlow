#!/usr/bin/python3
"""Restore MediFlow after EC2 stop/start, including a changed public IPv4."""
import argparse
import ipaddress
from pathlib import Path
import subprocess
import urllib.request
from urllib.parse import urlsplit


def public_ip():
    base = 'http://169.254.169.254/latest/'
    # EC2 metadata never goes through an environment-configured HTTP proxy.
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(base + 'api/token', method='PUT',
        headers={'X-aws-ec2-metadata-token-ttl-seconds': '60'})
    with client.open(request, timeout=5) as response:
        token = response.read().decode()
    request = urllib.request.Request(base + 'meta-data/public-ipv4',
        headers={'X-aws-ec2-metadata-token': token})
    with client.open(request, timeout=5) as response:
        address = str(ipaddress.IPv4Address(response.read().decode().strip()))
    if not ipaddress.ip_address(address).is_global:
        raise ValueError('EC2 must have a public IPv4 address')
    return address


def nginx_config(address, tls):
    challenge = '''    location ^~ /.well-known/acme-challenge/ {
        root /var/www/letsencrypt;
        default_type text/plain;
        try_files $uri =404;
    }
'''
    proxy = '''    client_max_body_size 12m;
    location / {
        proxy_pass http://127.0.0.1:4200;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 10s;
        proxy_read_timeout 600s;
    }
'''
    config = f'# Managed by mediflow-start.service\nserver {{\n    listen 80;\n    server_name {address};\n' + challenge
    if not tls:
        return config + proxy + '}\n'
    return config + f'''    location / {{ return 301 https://{address}$request_uri; }}
}}
server {{
    listen 443 ssl;
    server_name {address};
    ssl_certificate /etc/letsencrypt/live/{address}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{address}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:MediFlowTLS:10m;
    ssl_session_timeout 1d;
    server_tokens off;
''' + proxy + '}\n'


def install_nginx(config):
    path = Path('/etc/nginx/sites-available/mediflow')
    previous = path.read_text()
    if previous == config:
        return
    path.write_text(config)
    try:
        subprocess.run(['/usr/sbin/nginx', '-t'], check=True)
    except subprocess.CalledProcessError:
        path.write_text(previous)
        raise
    subprocess.run(['/usr/bin/systemctl', 'reload', 'nginx'], check=True)


def start(project):
    address = public_ip()
    print('EC2 public address: ' + address, flush=True)
    cert = Path(f'/etc/letsencrypt/live/{address}/fullchain.pem')
    usable = cert.is_file() and subprocess.run(
        ['/usr/bin/openssl', 'x509', '-in', str(cert), '-checkend', '3600', '-noout'],
        stdout=subprocess.DEVNULL).returncode == 0
    if not usable:
        Path('/var/www/letsencrypt/.well-known/acme-challenge').mkdir(parents=True, exist_ok=True)
        # Keep HTTP available while ACME validates the newly assigned IP.
        install_nginx(nginx_config(address, tls=False))
        subprocess.run(['/snap/bin/certbot', 'certonly', '--non-interactive', '--agree-tos',
            '--register-unsafely-without-email', '--preferred-profile', 'shortlived',
            '--webroot', '--webroot-path', '/var/www/letsencrypt',
            '--ip-address', address, '--cert-name', address], check=True, timeout=240)
    install_nginx(nginx_config(address, tls=True))
    env = project / '.env'
    lines = env.read_text().splitlines()
    old_urls = [line.split('=', 1)[1].strip().strip('\"\'')
                for line in lines if line.startswith('PUBLIC_FRONTEND_URL=')]
    desired = f'PUBLIC_FRONTEND_URL=https://{address}'
    if [line for line in lines if line.startswith('PUBLIC_FRONTEND_URL=')] != [desired]:
        env.write_text('\n'.join([line for line in lines if not line.startswith('PUBLIC_FRONTEND_URL=')]
                                 + [desired]) + '\n')
    subprocess.run(['/usr/bin/docker', 'compose', '--profile', 'ui', 'up', '-d', '--no-build',
        '--wait', '--wait-timeout', '120', 'db', 'api', 'worker', 'frontend'],
        cwd=project, check=True, timeout=240)
    # Previous IPs no longer belong to this instance. Their certificates must
    # not remain in the renewal schedule, which would validate another host.
    for old_url in old_urls:
        try:
            old_address = str(ipaddress.IPv4Address(urlsplit(old_url).hostname))
        except (ipaddress.AddressValueError, ValueError):
            continue
        if old_address != address and Path(f'/etc/letsencrypt/renewal/{old_address}.conf').is_file():
            subprocess.run(['/snap/bin/certbot', 'delete', '--non-interactive',
                '--cert-name', old_address], check=True, timeout=60)
    print('MediFlow ready at https://' + address, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-dir', type=Path, required=True)
    args = parser.parse_args()
    start(args.project_dir.resolve())
