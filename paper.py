import re
from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

COLLEGE = 'The Physio College'
FONT_DIR = Path('/usr/share/fonts/truetype/dejavu')
REGULAR, BOLD = 'Helvetica', 'Helvetica-Bold'
if all((FONT_DIR / filename).is_file() for filename in ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf')):
    REGULAR, BOLD = 'PaperRegular', 'PaperBold'
    pdfmetrics.registerFont(TTFont(REGULAR, str(FONT_DIR / 'DejaVuSans.ttf')))
    pdfmetrics.registerFont(TTFont(BOLD, str(FONT_DIR / 'DejaVuSans-Bold.ttf')))


def field(text, label, limit, required=True):
    if not isinstance(text, str):
        raise ValueError(f'{label} must be text.')
    text = ' '.join(text.split())
    if required and not text:
        raise ValueError(f'Enter {label.lower()}.')
    if len(text) > limit:
        raise ValueError(f'{label} must be {limit} characters or fewer.')
    return text


def make_paper(payload):
    if not isinstance(payload, dict):
        raise ValueError('Send a paper to download.')
    title = field(payload.get('title', ''), 'Paper title', 100)
    subject = field(payload.get('subject', ''), 'Subject', 80, required=False)
    minutes = payload.get('minutes')
    if minutes is not None and (type(minutes) is not int or not 1 <= minutes <= 600):
        raise ValueError('Set the time limit to 1–600 minutes.')
    questions = payload.get('questions')
    if not isinstance(questions, list) or not 1 <= len(questions) <= 100:
        raise ValueError('Include 1–100 questions in the paper.')

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, author=COLLEGE,
                            leftMargin=42, rightMargin=42, topMargin=42, bottomMargin=42)
    body = ParagraphStyle('Body', fontName=REGULAR, fontSize=10, leading=14)
    institution = ParagraphStyle('Institution', parent=body, alignment=TA_CENTER, fontName=BOLD,
                                 fontSize=11, leading=16, spaceAfter=4)
    heading = ParagraphStyle('Title', parent=institution, fontSize=20, leading=26, spaceAfter=7)
    details = ParagraphStyle('Details', parent=body, alignment=TA_CENTER, spaceAfter=13)
    stem_style = ParagraphStyle('Question', parent=body, fontName=BOLD, leftIndent=23,
                                firstLineIndent=-23, spaceAfter=4)
    choice_style = ParagraphStyle('Option', parent=body, leftIndent=40, firstLineIndent=-17, spaceAfter=1)

    def paragraph(text, style=body):
        return Paragraph(escape(text), style)

    metadata = [f'{len(questions)} questions', f'Total marks: {len(questions)}']
    if minutes is not None:
        metadata.append(f'Time allowed: {minutes} min')
    if subject:
        metadata.insert(0, subject)
    story = [
        paragraph(COLLEGE, institution), paragraph(title, heading),
        paragraph('  |  '.join(metadata), details),
        paragraph('Name: ____________________________   Roll No.: ____________   Date: ____________'),
        Spacer(1, 9), paragraph('Circle one answer for each question. Each question carries one mark.'),
        Spacer(1, 15)
    ]
    for number, question in enumerate(questions, 1):
        if not isinstance(question, dict):
            raise ValueError(f'Question {number} is invalid.')
        stem = field(question.get('stem', ''), f'Question {number}', 1200)
        options = question.get('options')
        if not isinstance(options, list) or len(options) != 4:
            raise ValueError(f'Question {number} must have four options.')
        choices = [field(option, f'Question {number}, option {letter}', 500)
                   for letter, option in zip('ABCD', options)]
        if len({choice.casefold() for choice in choices}) != 4:
            raise ValueError(f'Question {number} must have four different options.')
        block = [paragraph(f'{number}. {stem}', stem_style)]
        block.extend(paragraph(f'{letter}. {choice}', choice_style) for letter, choice in zip('ABCD', choices))
        story.append(KeepTogether(block + [Spacer(1, 10)]))

    def footer(canvas, document):
        left = document.leftMargin
        right = A4[0] - document.rightMargin
        canvas.setStrokeColor(colors.grey)
        canvas.setLineWidth(0.35)
        canvas.line(left, 34, right, 34)
        canvas.setFont(REGULAR, 8)
        canvas.drawString(left, 22, COLLEGE)
        canvas.drawRightString(right, 22, f'Page {document.page}')

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:75].strip('-')
    return buffer.getvalue(), (slug or 'physio-college-exam') + '.pdf'
