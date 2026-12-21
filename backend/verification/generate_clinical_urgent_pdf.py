"""Create a realistic, fictional Colombian urgent laboratory order."""
import argparse
from pathlib import Path

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer

BLUE = colors.HexColor('#124670')
INK = colors.HexColor('#253746')
RED = colors.HexColor('#B32F32')
PALE = colors.HexColor('#EDF3F8')
LINE = colors.HexColor('#CCD8E1')
FILENAME = 'OL-2026-1042_Urgencia.pdf'


def generate(directory):
    directory.mkdir(parents=True, exist_ok=True)
    fonts = Path(reportlab.__file__).parent / 'fonts'
    pdfmetrics.registerFont(TTFont('Clinical', str(fonts / 'Vera.ttf')))
    pdfmetrics.registerFont(TTFont('ClinicalBold', str(fonts / 'VeraBd.ttf')))
    pdfmetrics.registerFontFamily('Clinical', normal='Clinical', bold='ClinicalBold')
    body = ParagraphStyle('Body', fontName='Clinical', fontSize=9.2, leading=14, textColor=INK)
    small = ParagraphStyle('Small', parent=body, fontSize=8, leading=12)
    section = ParagraphStyle('Section', parent=body, fontName='ClinicalBold', fontSize=10.2,
                             textColor=BLUE, spaceBefore=13, spaceAfter=7)
    title = ParagraphStyle('Title', parent=section, fontSize=14, leading=20, alignment=TA_CENTER,
                           spaceBefore=0, spaceAfter=4)
    subtitle = ParagraphStyle('Subtitle', parent=small, alignment=TA_CENTER, spaceAfter=12)
    urgent = ParagraphStyle('Urgent', parent=body, fontName='ClinicalBold', fontSize=13, textColor=RED, leading=18)
    path = directory / FILENAME
    document = SimpleDocTemplate(str(path), pagesize=(595.28, 841.89), leftMargin=38, rightMargin=38,
        topMargin=113, bottomMargin=80, title='Orden de laboratorio OL-2026-1042 · Prioridad urgente',
        author='Instituto Clínico del Bosque Andino · Simulación documental')
    width = document.width
    def p(text, style=body): return Paragraph(text, style)
    def table(rows, widths=None, header=False):
        t = Table([[p(cell, small) for cell in row] for row in rows], colWidths=widths or [width / len(rows[0])] * len(rows[0]))
        rules = [('VALIGN',(0,0),(-1,-1),'TOP'), ('BOX',(0,0),(-1,-1),.6,LINE),
                 ('INNERGRID',(0,0),(-1,-1),.35,LINE), ('LEFTPADDING',(0,0),(-1,-1),9),
                 ('RIGHTPADDING',(0,0),(-1,-1),9), ('TOPPADDING',(0,0),(-1,-1),7),
                 ('BOTTOMPADDING',(0,0),(-1,-1),7)]
        if header:
            rules += [('BACKGROUND',(0,0),(-1,0),PALE)]
        t.setStyle(TableStyle(rules))
        return t
    story = [p('ORDEN DE LABORATORIO', title),
             p('Servicio solicitante: Urgencias · Servicio receptor: Laboratorio clínico', subtitle)]
    banner = Table([[p('Prioridad: Urgente', urgent)]], colWidths=[width])
    banner.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#FFF0EE')),
        ('BOX',(0,0),(-1,-1),.8,colors.HexColor('#E3B7B2')), ('LEFTPADDING',(0,0),(-1,-1),12),
        ('TOPPADDING',(0,0),(-1,-1),10), ('BOTTOMPADDING',(0,0),(-1,-1),10)]))
    story += [banner, p('1. Datos de la solicitud', section), table([
        ['<b>N.º de orden</b><br/>OL-2026-1042', '<b>Fecha de emisión</b><br/>27/10/2026', '<b>Hora</b><br/>10:35'],
        ['<b>Institución solicitante</b><br/>Instituto Clínico del Bosque Andino', '<b>Ciudad / país</b><br/>Bogotá D.C., Colombia', '<b>Modalidad</b><br/>Atención presencial'],
    ]), p('2. Identificación del paciente', section), table([
        ['<b>PACIENTE</b><br/>Camilo Andrés Salcedo Rincón', '<b>DOCUMENTO</b><br/>C.C. 1.026.784.953'],
        ['<b>EDAD / SEXO</b><br/>44 años / Masculino', '<b>Fecha de nacimiento</b><br/>14/06/1982'],
        ['<b>Historia clínica</b><br/>HC-2026-08317', '<b>Régimen</b><br/>Contributivo'],
    ]), p('3. Motivo de la solicitud y atención actual', section),
        p('<b>Motivo:</b> Dolor torácico de inicio reciente, en valoración en el servicio de Urgencias.'),
        Spacer(1,5), p('Se requiere evaluación urgente en la atención actual.'),
        p('4. Examen solicitado', section), table([
            ['<b>Examen solicitado</b>', '<b>Muestra</b>', '<b>Solicitud</b>'],
            ['Troponina I ultrasensible', 'Sangre venosa', 'Una determinación'],
        ], [width*.48,width*.27,width*.25], header=True),
        Spacer(1,8), p('Entregar el resultado al servicio solicitante e incorporarlo a la historia clínica.'),
        p('5. Profesional solicitante', section), table([
            ['<b>Nombre</b><br/>Dra. Valeria Isabel Rojas Molina', '<b>Registro médico</b><br/>RM 11-08-7632'],
        ]), Spacer(1,13), p('Registro de solicitud: Dra. Valeria Isabel Rojas Molina', small)]

    def frame(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(BLUE); canvas.roundRect(38,767,45,43,4,fill=1,stroke=0)
        canvas.setFillColor(colors.white); canvas.setFont('ClinicalBold',11); canvas.drawCentredString(60.5,784,'ICBA')
        canvas.setFillColor(BLUE); canvas.setFont('ClinicalBold',11)
        canvas.drawString(94,799,'Instituto Clínico del Bosque Andino')
        canvas.setFont('Clinical',8); canvas.setFillColor(INK)
        canvas.drawString(94,784,'Dirección de Atención Clínica · Laboratorio clínico')
        canvas.drawString(94,772,'Bogotá D.C. · Colombia')
        canvas.setStrokeColor(BLUE); canvas.setLineWidth(1.5); canvas.line(38,757,557,757)
        canvas.setStrokeColor(LINE); canvas.setLineWidth(.5); canvas.line(38,66,557,66)
        canvas.setFont('Clinical',7.2); canvas.setFillColor(INK)
        canvas.drawString(38,53,'OL-2026-1042 · HC-2026-08317 · Documento de circulación interna')
        canvas.drawRightString(557,53,f'Página {doc.page}')
        canvas.setFillColor(colors.HexColor('#657480'))
        canvas.drawString(38,39,'Documento de simulación clínica. Datos ficticios para validación de software; sin validez asistencial.')
        canvas.restoreState()

    document.build(story,onFirstPage=frame,onLaterPages=frame)
    print(path)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    generate(parser.parse_args().directory)
