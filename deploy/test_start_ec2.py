import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import start_ec2


class StartupRecoveryTests(unittest.TestCase):
    def test_metadata_uses_token_and_rejects_private_address(self):
        client = Mock()
        client.open.side_effect = [io.BytesIO(b'test-token'), io.BytesIO(b'127.0.0.1')]
        with patch.object(start_ec2.urllib.request, 'build_opener', return_value=client):
            with self.assertRaises(ValueError):
                start_ec2.public_ip()
        request = client.open.call_args_list[1].args[0]
        self.assertEqual(request.full_url, 'http://169.254.169.254/latest/meta-data/public-ipv4')
        headers = {k.lower(): v for k, v in request.header_items()}
        self.assertEqual(headers['x-aws-ec2-metadata-token'], 'test-token')

    def test_changed_ip_reissues_certificate_updates_url_and_removes_only_previous_certificate(self):
        self.check_recovery(changed=True)

    def test_same_ip_reuses_certificate_and_preserves_environment(self):
        self.check_recovery(changed=False)

    def check_recovery(self, changed):
        address, previous = '3.15.43.77', '3.17.63.167' if changed else '3.15.43.77'
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / 'project'
            project.mkdir()
            original = f'OTHER_SETTING=keep_me\nPUBLIC_FRONTEND_URL=https://{previous}\n'
            (project / '.env').write_text(original)
            renewal = root / f'etc/letsencrypt/renewal/{previous}.conf'
            renewal.parent.mkdir(parents=True)
            renewal.touch()
            unrelated = root / 'etc/letsencrypt/renewal/1.1.1.1.conf'
            unrelated.touch()
            if not changed:
                cert = root / f'etc/letsencrypt/live/{address}/fullchain.pem'
                cert.parent.mkdir(parents=True)
                cert.touch()

            def paths(value):
                value = str(value)
                return root / value.lstrip('/') if value.startswith(('/etc/', '/var/')) else Path(value)

            with patch.object(start_ec2, 'public_ip', return_value=address), \
                    patch.object(start_ec2, 'Path', side_effect=paths), \
                    patch.object(start_ec2, 'install_nginx') as nginx, \
                    patch.object(start_ec2.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as run:
                start_ec2.start(project)
            commands = [call.args[0] for call in run.call_args_list]
            issuance = [command for command in commands if 'certonly' in command]
            deletion = [command for command in commands if 'delete' in command]
            self.assertEqual(len(issuance), int(changed))
            self.assertEqual(len(deletion), int(changed))
            if changed:
                self.assertEqual(issuance[0][-1], address)
                self.assertEqual(deletion[0][-1], previous)
                self.assertEqual(nginx.call_args_list[0].args[0], start_ec2.nginx_config(address, False))
            self.assertTrue(unrelated.exists())
            config = nginx.call_args.args[0]
            self.assertIn(f'return 301 https://{address}$request_uri;', config)
            self.assertIn(f'/etc/letsencrypt/live/{address}/fullchain.pem', config)
            self.assertIn('X-Forwarded-Proto $scheme', config)
            self.assertEqual((project / '.env').read_text(), f'OTHER_SETTING=keep_me\nPUBLIC_FRONTEND_URL=https://{address}\n')
            compose = next(command for command in commands if command[0] == '/usr/bin/docker')
            self.assertEqual(compose[-4:], ['db', 'api', 'worker', 'frontend'])
            self.assertIn('--wait', compose)


if __name__ == '__main__':
    unittest.main()
