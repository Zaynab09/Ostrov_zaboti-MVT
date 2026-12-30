from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import KeepInFrame, Paragraph, Spacer


INK = "#3E2723"
MUTED = "#765F52"
COFFEE = "#855232"
CREAM = "#FAF6F0"
PAPER = "#FFFCF7"
LINE = "#DFCEBC"
CARAMEL = "#DAAC82"


def draw_paw(pdf, x, y, scale, angle, color):
    pdf.saveState()
    pdf.translate(x, y)
    pdf.rotate(angle)
    pdf.scale(scale, scale)
    pdf.setFillColor(HexColor(color))
    for toe_x, toe_y, rx, ry in [(-10, 3, 3, 4.4), (-4, 9, 3.2, 4.2),
                                  (4, 9, 3.2, 4.2), (10, 3, 3, 4.4)]:
        pdf.ellipse(toe_x-rx, toe_y-ry, toe_x+rx, toe_y+ry, fill=1, stroke=0)
    pad = pdf.beginPath()
    pad.moveTo(0, 3)
    pad.curveTo(-4, 3, -6, -2, -9, -5)
    pad.curveTo(-13, -11, -7, -15, -3, -12)
    pad.curveTo(-1, -10, 1, -10, 3, -12)
    pad.curveTo(7, -15, 13, -11, 9, -5)
    pad.curveTo(6, -2, 4, 3, 0, 3)
    pad.close()
    pdf.drawPath(pad, fill=1, stroke=0)
    pdf.restoreState()


def draw_border_and_paws(pdf, width, height):
    pdf.setFillColor(HexColor(CREAM))
    pdf.rect(0, 0, width, height, fill=1, stroke=0)
    pdf.setFillColor(HexColor("#F0DFCE"))
    pdf.circle(8, height-26, 120, fill=1, stroke=0)
    pdf.circle(width-6, 5, 148, fill=1, stroke=0)
    pdf.setFillColor(HexColor("#ECDCDB"))
    pdf.roundRect(47, 38, width-94, height-87, 27, fill=1, stroke=0)
    pdf.setFillColor(HexColor(PAPER))
    pdf.setStrokeColor(HexColor(LINE))
    pdf.roundRect(42, 45, width-84, height-86, 27, fill=1, stroke=1)
    pdf.setStrokeColor(HexColor("#EADDD0"))
    pdf.roundRect(52, 55, width-104, height-106, 21, fill=0, stroke=1)

    for x, y, size, angle in [(83, 119, .64, -30), (106, 152, .81, -18), (91, 191, .5, -31),
                              (width-80, height-121, .61, 151), (width-105, height-155, .83, 162),
                              (width-90, height-195, .52, 148)]:
        draw_paw(pdf, x, y, size, angle, "#E9D7C6")

    center = width/2
    crest_y = height-112
    pdf.setFillColor(HexColor("#F4E7DA"))
    pdf.setStrokeColor(HexColor(CARAMEL))
    pdf.circle(center, crest_y, 29, fill=1, stroke=1)
    draw_paw(pdf, center, crest_y+1, 1.32, -12, COFFEE)


def render_certificate(certificate):
    font = Path(settings.VOLUNTEER_CERTIFICATE_FONT)
    bold = font.with_name(font.stem + "-Bold" + font.suffix)
    pdfmetrics.registerFont(TTFont("VolunteerCertificate", str(font)))
    pdfmetrics.registerFont(TTFont("VolunteerCertificateBold", str(bold if bold.is_file() else font)))
    output = BytesIO()
    width, height = landscape(A4)
    pdf = canvas.Canvas(output, pagesize=(width, height))
    pdf.setTitle("Сертификат волонтёра | Островок Заботы")
    draw_border_and_paws(pdf, width, height)

    def paragraph(text, size, color=INK, bold=False):
        style = ParagraphStyle("certificate", fontName="VolunteerCertificateBold" if bold else "VolunteerCertificate",
                               fontSize=size, leading=size*1.28, alignment=TA_CENTER,
                               textColor=HexColor(color))
        return Paragraph(escape(text), style)

    content = [
        paragraph("Островок Заботы", 14, COFFEE, bold=True), Spacer(1, 13),
        paragraph("Сертификат волонтёра", 32, bold=True), Spacer(1, 17),
        paragraph("За помощь животным", 13, MUTED), Spacer(1, 11),
        paragraph(certificate.recipient_name, 28, COFFEE, bold=True), Spacer(1, 13),
        paragraph(certificate.activity_title, 17), Spacer(1, 6),
        paragraph(certificate.shelter_name, 13, MUTED),
    ]
    content_width, content_height = width-270, height-274
    layout = KeepInFrame(content_width, content_height, content, mode="shrink")
    _, text_height = layout.wrapOn(pdf, content_width, content_height)
    layout.drawOn(pdf, (width-content_width)/2, 125+(content_height-text_height)/2)

    center = width/2
    pdf.setStrokeColor(HexColor(LINE))
    pdf.line(center-102, 118, center+102, 118)
    pdf.setFillColor(HexColor("#F4E7DA"))
    pdf.roundRect(center-106, 82, 212, 24, 12, fill=1, stroke=0)
    date = timezone.localtime(certificate.issued_at).strftime("%d.%m.%Y")
    pdf.setFillColor(HexColor(COFFEE))
    pdf.setFont("VolunteerCertificateBold", 10)
    pdf.drawCentredString(center, 90, f"{date}  ·  Баллы: {certificate.contribution.points}")
    pdf.setFillColor(HexColor(MUTED))
    pdf.setFont("VolunteerCertificate", 8)
    pdf.drawCentredString(center, 67, f"Номер: {certificate.number}")
    pdf.showPage()
    pdf.save()
    output.seek(0)
    return output
