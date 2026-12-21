"""Synthetic, complete documents differing in explicit/ambiguous priority."""
import argparse
from pathlib import Path

import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


def generate(directory):
    directory.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(TTFont('FixtureFont', str(Path(reportlab.__file__).parent / 'fonts/Vera.ttf')))
    cases = [
        ('PRUEBA-URGENCIA-CO-2026-020.pdf', 'Urgente', 'Carlos Prueba Prioridad', '1.099.900.201'),
        ('PRUEBA-AMBIGUEDAD-CO-2026-020.pdf', 'Pendiente de confirmación', 'Luisa Prueba Ambiguedad', '1.099.900.202'),
    ]
    for filename, priority, patient, identity in cases:
        lines = [
            'MEDIFLOW - DOCUMENTO SINTÉTICO PARA PRUEBAS',
            'ORDEN DE LABORATORIO',
            'País: Colombia', 'Fecha: 20/10/2026', 'Especialidad: Laboratorio',
            'Prioridad: ' + priority, '',
            'PACIENTE', patient, 'DOCUMENTO', 'C.C. ' + identity, 'Edad: 40 años', '',
            'PRUEBA SOLICITADA: Hemograma completo.',
            'INDICACIÓN: Control de laboratorio.', '',
            'PROFESIONAL: Dra. Marcela Prueba Laboratorio',
            'Registro médico: 900201', 'Firma: Marcela Prueba Laboratorio', '',
            'Sin datos de personas reales. No es una orden clínica válida.',
        ]
        pdf = canvas.Canvas(str(directory / filename), pagesize=(595, 842))
        pdf.setTitle(filename.removesuffix('.pdf'))
        pdf.setFont('FixtureFont', 11)
        y = 790
        for line in lines:
            pdf.drawString(38, y, line)
            y -= 28
        pdf.save()
        print(filename)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    generate(parser.parse_args().directory)
