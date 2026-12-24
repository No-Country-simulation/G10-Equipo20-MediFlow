"""Verify a temporary synthetic case end-to-end in Chromium.

Config is private and contains a temporary admin session and document_id.
This submits a real human review; use only a dedicated test copy.
"""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def run(config_path):
    config=json.loads(config_path.read_text())
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce')
        context.add_cookies([{'name':'mediflow_session','value':config['token'],'url':config['base_url']}])
        page=context.new_page()
        page.goto(config['base_url']+'/review/'+config['document_id'])
        expect(page.locator('.triage-summary[data-priority="AMBIGUOUS"] strong')).to_have_text('Prioridad: Pendiente de confirmar')
        take_case = page.get_by_role('button', name='Tomar caso')
        if take_case.count():
            take_case.click()
        form=page.locator('app-review-form')
        expect(form.get_by_text('Resolver prioridad pendiente',exact=True)).to_be_visible()
        button=form.get_by_role('button',name='Resolver y registrar destino',exact=True)
        form.locator('[name="notes"]').fill('Prueba sintética: prioridad de rutina confirmada para verificar este flujo.')
        form.locator('[name="confirmed"]').check()
        expect(button).to_be_disabled()
        expect(form.locator('[name="priorityResolution"]')).to_have_value('')
        form.locator('[name="priorityResolution"]').select_option('ROUTINE')
        form.locator('[name="notes"]').fill('corto')
        expect(button).to_be_disabled()
        form.locator('[name="notes"]').fill('Prueba sintética: prioridad de rutina confirmada para verificar este flujo.')
        expect(button).to_be_enabled()
        form.screenshot(path=str(config_path.parent/'confirmacion.png'))
        with page.expect_response(lambda response: response.request.method=='POST' and response.url.endswith('/review')) as response_info:
            button.click()
        response=response_info.value
        assert response.status==200, response.text()
        result=response.json()
        assert result['priority']['source']=='HUMAN_REVIEW'
        assert result['priority']['human_decision']['actor_id']==config['actor_id']
        assert result['routing']['destination']=='LABORATORIO' and result['status']=='ENTREGADO'
        before=json.loads((config_path.parent/'before.json').read_text())
        assert result['content']==before['content']
        expect(page.locator('.delivery-destination a')).to_contain_text('Laboratorio')
        expect(page.get_by_text('Confirmada en revisión humana.',exact=True)).to_be_visible()
        page.locator('.triage-summary').first.screenshot(path=str(config_path.parent/'prioridad-resuelta.png'))
        browser.close()
    print('PASS: blocked missing priority/short reason, explicit confirmation, real review, audited human source, original preserved and document delivered to Laboratorio.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config',type=Path)
    run(parser.parse_args().config)
