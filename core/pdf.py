"""Простые PDF-документы: заголовок и таблица «подпись — значение»."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import FileResponse
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .images import private


def fonts_ready():
    return Path(settings.VOLUNTEER_CERTIFICATE_FONT).is_file()


def pdf_response(filename, title, blocks, note=''):
    """blocks: список пар (подзаголовок, [(подпись, значение), …])."""
    font = Path(settings.VOLUNTEER_CERTIFICATE_FONT)
    bold = font.with_name(font.stem + '-Bold' + font.suffix)
    pdfmetrics.registerFont(TTFont('Island', str(font)))
    pdfmetrics.registerFont(TTFont('IslandBold', str(bold if bold.is_file() else font)))
    text = ParagraphStyle('text', fontName='Island', fontSize=10, leading=14, textColor=HexColor('#3E2723'))
    strong = ParagraphStyle('strong', parent=text, fontName='IslandBold')
    head = ParagraphStyle('head', parent=strong, fontSize=20, leading=26, spaceAfter=4)
    part = ParagraphStyle('part', parent=strong, fontSize=13, leading=18, spaceBefore=14, spaceAfter=6, textColor=HexColor('#855232'))

    def cell(value, style=text):
        return Paragraph(escape(str(value or '—')).replace('\n', '<br/>'), style)

    story = [cell('Островок Заботы', part), cell(title, head)]
    for caption, rows in blocks:
        if caption:
            story.append(cell(caption, part))
        if rows:
            table = Table([[cell(name, strong), cell(value)] for name, value in rows], colWidths=(165, 330))
            table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 0.5, HexColor('#DFCEBC')),
                                       ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
            story.append(table)
    if note:
        story += [Spacer(1, 16), cell(note)]
    output = BytesIO()
    SimpleDocTemplate(output, pagesize=A4, title=title, leftMargin=50, rightMargin=50, topMargin=45, bottomMargin=45).build(story)
    output.seek(0)
    return private(FileResponse(output, as_attachment=True, filename=filename, content_type='application/pdf'))
