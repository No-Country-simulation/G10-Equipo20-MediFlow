"""Read-only browser verification of an existing document; config contains a temporary session.

Run with Playwright/Chromium installed. Never creates documents or sends Slack
messages. Screenshots and credentials must remain outside the repository.
"""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright, expect


def run(config_path):
    config = json.loads(config_path.read_text())
    base, document_id = config['base_url'], config['document_id']
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={'width': 1440, 'height': 1000}, reduced_motion='reduce')
        context.add_cookies([{'name': 'mediflow_session', 'value': config['token'], 'url': base}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base + '/documents/' + document_id)
        expect(page.locator('.patient-name')).to_have_text(config['patient_name'])
        expect(page.locator('.delivery-destination a')).to_contain_text('Historia clínica')
        expect(page.locator('.slack-notice')).to_have_text('Slack: aviso enviado.')
        expect(page.locator('.slack-notice')).to_have_attribute('data-status', 'SENT')
        expect(page.get_by_text('Sin aviso a Slack:', exact=False)).to_have_count(0)
        expect(page.get_by_text('Ficha #', exact=False)).to_have_count(0)
        notice, main = page.locator('.slack-notice').bounding_box(), page.locator('main').bounding_box()
        assert notice['width'] < main['width'] * .65, 'Slack notice still stretches across the page'
        assert page.locator('.delivery-destination a').evaluate('el => parseFloat(getComputedStyle(el).fontSize)') >= 20
        assert page.locator('.routing-assignment').evaluate('el => parseFloat(getComputedStyle(el).paddingLeft)') >= 12
        assert page.locator('.routing-assignment').evaluate('el => parseFloat(getComputedStyle(el).marginLeft)') >= 20
        expect(page.locator('.original-image')).to_be_visible(timeout=30000)
        page.screenshot(path=str(config_path.parent / 'desktop.png'))
        page.set_viewport_size({'width': 390, 'height': 844})
        expect(page.locator('.delivery-destination a')).to_be_visible()
        expect(page.locator('.slack-notice')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), 'Horizontal overflow on mobile'
        page.screenshot(path=str(config_path.parent / 'mobile.png'))

        # Exercise alternate delivery outcomes without changing the database.
        for state, message in [('PENDING', 'Slack: envío pendiente.'),
                               ('FAILED', 'Slack: no se pudo enviar el aviso.'),
                               ('UNKNOWN', 'Slack: recepción sin confirmar.'),
                               ('PARTIAL', 'Slack: aviso enviado; hay otros envíos sin completar.')]:
            def notices(route):
                status = state
                rows = [{'id': 1, 'level': 'DELIVERED', 'status': 'FAILED' if status == 'PARTIAL' else status,
                         'destination_code': 'HISTORIA_CLINICA', 'attempts': 1, 'will_retry': False,
                         'error_code': None, 'sent_at': None}]
                if status == 'PARTIAL':
                    rows.append({**rows[0], 'id': 2, 'status': 'SENT'})
                route.fulfill(json=rows)
            page.route(f'**/api/documents/{document_id}/notifications', notices)
            def summary(route):
                route.fulfill(json={'delivery_status': state, 'reason': 'SLACK_DELIVERY_' + state})
            page.route(f'**/api/documents/{document_id}/notifications/status', summary)
            page.reload()
            expect(page.locator('.slack-notice')).to_contain_text(message)
            page.unroute(f'**/api/documents/{document_id}/notifications')
            page.unroute(f'**/api/documents/{document_id}/notifications/status')
        assert not errors, errors
        browser.close()
    print('PASS: patient name, prominent destination, compact/accurate Slack state, spacing, desktop/mobile and failed/partial deliveries.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path)
    run(parser.parse_args().config)
