import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import fitz

from bank import BOLD_END, BOLD_START, STYLED_BANKS, SUBJECTS, index_document

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('PHYSIO_DATA', ROOT / 'local-data'))
LOCK = threading.Lock()
KINDS = ('Book', 'MCQ bank', 'Past paper', 'Syllabus')
MAX_BYTES = 32 * 1024 * 1024


def styled_text(page):
    lines = []
    for block in page.get_text('dict', flags=fitz.TEXTFLAGS_TEXT)['blocks']:
        for line in block.get('lines', []):
            lines.append(''.join(BOLD_START + span['text'] + BOLD_END if span['flags'] & 16 else span['text']
                                 for span in line['spans']))
    return '\n'.join(lines)


def extract(pdf, ocr=True, styled=False):
    with fitz.open(stream=pdf, filetype='pdf') as doc:
        if doc.needs_pass or len(doc) > 450:
            raise ValueError('Use an unlocked PDF with 450 pages or fewer.')
        pages = [styled_text(page) if styled else page.get_text() for page in doc]
    missing = [index for index, value in enumerate(pages) if len(value.strip()) < 65]
    if ocr and missing:
        def read(index):
            with fitz.open(stream=pdf, filetype='pdf') as document:
                image = document[index].get_pixmap(dpi=190, colorspace=fitz.csGRAY).tobytes('png')
            result = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '3'], input=image,
                                    capture_output=True, timeout=35, check=True,
                                    env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
            return index, result.stdout.decode()
        with ThreadPoolExecutor(max_workers=4) as pool:
            for index, value in pool.map(read, missing):
                pages[index] = value or pages[index]
    return pages


def ingest(name, subject, kind, pdf, pages=None):
    ident = hashlib.sha256((subject + '\0' + kind + '\0').encode() + pdf).hexdigest()[:24]
    pages = extract(pdf, styled=name in STYLED_BANKS) if pages is None else pages
    doc = index_document(name, subject, kind, pages)
    doc['id'] = ident
    if not any(page.strip() for page in pages):
        raise ValueError('No readable text was found in this PDF.')
    DATA.mkdir(parents=True, exist_ok=True)
    with LOCK:
        (DATA / (ident + '.pdf')).write_bytes(pdf)
        temp = DATA / (ident + '.tmp')
        temp.write_text(json.dumps(doc, ensure_ascii=False))
        temp.replace(DATA / (ident + '.json'))
    return summary(doc)


def library():
    return [json.loads(p.read_text()) for p in sorted(DATA.glob('*.json'))]


def summary(doc):
    result = {key: doc[key] for key in ('id', 'name', 'subject', 'kind', 'pages')}
    result['count'] = len(doc['questions']) + len(doc['facts'])
    result['chapters'] = sorted({q['chapter'] for q in doc['questions'] + doc['facts']}, key=chapter_order)
    return result


def chapter_order(value):
    return re.sub(r'\d+', lambda m: m[0].zfill(4), value)


def quiz(request):
    docs = library()
    subject = request.get('subject', '')
    source = request.get('source', '')
    chapter = request.get('chapter', '')
    topic = str(request.get('topic', '')).casefold().strip()
    mode = request.get('mode', 'Mixed')
    count = max(1, min(100, int(request.get('count', 10))))
    generated, imported = [], []
    for doc in docs:
        if doc['kind'] == 'Syllabus' or (subject and doc['subject'] != subject) or (source and doc['id'] != source):
            continue
        citation = {'id': doc['id'], 'name': doc['name'], 'kind': doc['kind'], 'subject': doc['subject']}
        if mode in ('Mixed', 'Existing', 'Past paper') and (mode != 'Past paper' or doc['kind'] == 'Past paper'):
            imported.extend({**q, 'source': citation} for q in doc['questions'])
        if mode in ('Mixed', 'Book'):
            terms = list({fact['term'] for fact in doc['facts']})
            for fact in doc['facts']:
                alternatives = [term for term in terms if term.casefold() != fact['term'].casefold()
                                and term.casefold() not in fact['definition'].casefold()]
                if len(alternatives) < 3:
                    continue
                choices = random.sample(alternatives, 3) + [fact['term']]
                random.shuffle(choices)
                generated.append(dict(stem='Which term matches this description? “' + fact['definition'] + '”',
                                      options=choices, answer=choices.index(fact['term']), chapter=fact['chapter'],
                                      explanation=fact['term'] + ' — ' + fact['definition'],
                                      page=fact['page'], source=citation))
    def matches(q):
        if chapter and q['chapter'] != chapter:
            return False
        searchable = ' '.join([q['stem'], *q['options'], q['chapter']]).casefold()
        return not topic or topic in searchable
    imported = [q for q in imported if matches(q)]
    generated = [q for q in generated if matches(q)]
    random.shuffle(imported)
    random.shuffle(generated)
    candidates = []
    while imported or generated:
        if generated:
            candidates.append(generated.pop())
        if imported:
            candidates.append(imported.pop())
    unique = {}
    for question in candidates:
        unique.setdefault(re.sub(r'\W+', '', question['stem'].casefold()), question)
    return list(unique.values())[:count]


class App(BaseHTTPRequestHandler):
    def send_data(self, content, media, status=200):
        self.send_response(status)
        self.send_header('Content-Type', media)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(content)

    def json(self, payload, status=200):
        self.send_data(json.dumps(payload, ensure_ascii=False).encode(), 'application/json; charset=utf-8', status)

    def do_GET(self):
        path = urlsplit(self.path).path
        static = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
                  '/style.css': ('style.css', 'text/css')}
        if path in static:
            name, media = static[path]
            self.send_data((ROOT / 'web' / name).read_bytes(), media + '; charset=utf-8')
        elif path == '/api/library':
            self.json([summary(doc) for doc in library()])
        elif match := re.fullmatch(r'/api/syllabus/([0-9a-f]{24})', path):
            file = DATA / (match[1] + '.json')
            doc = json.loads(file.read_text()) if file.exists() else {}
            if doc.get('kind') == 'Syllabus':
                self.json(doc['text'])
            else:
                self.json({'error': 'Syllabus not found.'}, 404)
        elif match := re.fullmatch(r'/pdf/([0-9a-f]{24})', path):
            file = DATA / (match[1] + '.pdf')
            if file.exists():
                self.send_data(file.read_bytes(), 'application/pdf')
            else:
                self.json({'error': 'PDF not found.'}, 404)
        else:
            self.json({'error': 'Page not found.'}, 404)

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_BYTES:
                return self.json({'error': 'Upload a PDF up to 32 MB.'}, 413)
            if self.path == '/api/upload':
                name = Path(unquote(self.headers.get('X-Filename', 'Document.pdf'))).name
                subject = unquote(self.headers.get('X-Subject', ''))
                kind = self.headers.get('X-Kind')
                if subject not in SUBJECTS or kind not in KINDS:
                    raise ValueError('Choose a subject and document type.')
                pdf = self.rfile.read(length)
                if not pdf.startswith(b'%PDF-'):
                    raise ValueError('Select a valid PDF file.')
                return self.json(ingest(name, subject, kind, pdf), 201)
            if self.path == '/api/quiz':
                return self.json(quiz(json.loads(self.rfile.read(length))))
            self.json({'error': 'Page not found.'}, 404)
        except (ValueError, TypeError, fitz.FileDataError) as error:
            self.json({'error': str(error)}, 400)
        except (FileNotFoundError, subprocess.SubprocessError):
            self.json({'error': 'OCR could not read this scan. Try a text-based PDF.'}, 422)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=3000)
    parser.add_argument('--host', default='127.0.0.1')
    args = parser.parse_args()
    ThreadingHTTPServer((args.host, args.port), App).serve_forever()
