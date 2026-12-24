"""Exercise a dedicated replay copy of a prescription in a real browser.

Config contains a temporary authorized session. Submits actual reviews; never
run against a user's pending original. Save configuration/screenshots privately.
"""
import argparse,json,re
from pathlib import Path
from playwright.sync_api import sync_playwright,expect


def run(config_path):
    config=json.loads(config_path.read_text())
    before=json.loads((config_path.parent/'before.json').read_text())
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce')
        context.add_cookies([{'name':'mediflow_session','value':config['token'],'url':config['base_url']}])
        page=context.new_page()
        page.goto(config['base_url']+'/documents/'+config['document_id']+'#dato-15')
        cards=page.locator('.result-panel > app-validation-issues')
        expect(cards).to_contain_text('El valor no coincide con la cita del original')
        expect(cards).to_contain_text('Salbutamol (Ventilan)')
        expect(cards).to_contain_text('Una cantidad se guardó como duración')
        cards.screenshot(path=str(config_path.parent/'incidencias.png'))
        cards.get_by_role('button',name='Corregir dato #15',exact=True).click()
        take_case = page.get_by_role('button', name='Tomar caso')
        if take_case.count():
            take_case.click()
        form=page.locator('app-review-form')
        expect(form.locator('input[name="value14"]')).to_be_focused()
        expect(form.locator('select[name="action"]')).to_have_value('CORRECT')
        editor=form.locator('#editar-dato-15')
        editor.get_by_role('button',name='Usar cita literal del original',exact=True).click()
        expect(editor.locator('input[name="value14"]')).to_have_value(before['extraction']['fields'][14]['evidence']['quote'])
        form.locator('[name="notes"]').fill('Verifiqué el original: conservé la instrucción completa y corregí la cantidad a entregar.')
        form.locator('[name="confirmed"]').check()
        button=form.get_by_role('button',name='Resolver y registrar destino',exact=True)
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/review')) as response:
            button.click()
        assert response.value.status==422
        body=response.value.json()
        assert any(i['suggested_field']=='medication_quantity' for i in body['validation']['details'])
        expect(form.locator('input[name="value14"]')).to_have_value(before['extraction']['fields'][14]['evidence']['quote'])
        form.locator('#editar-dato-16').get_by_role('button',name='Cambiar a cantidad a entregar',exact=True).click()
        expect(form.locator('select[name="name15"]')).to_have_value('medication_quantity')
        form.locator('#editar-dato-16').screenshot(path=str(config_path.parent/'cantidad.png'))
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/review')) as response:
            button.click()
        assert response.value.status==200,response.value.text()
        result=response.value.json()
        assert result['status']=='ENTREGADO' and result['routing']['destination']=='FARMACIA_HOSPITALARIA'
        assert result['content']==before['content']
        expect(page.locator('.delivery-destination a')).to_contain_text(re.compile('Farmacia',re.I))
        browser.close()
    print('PASS: actionable source comparison, direct field focus, literal quote correction, precise remaining errors, quantity reclassification and real delivery.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('config',type=Path)
    run(parser.parse_args().config)
