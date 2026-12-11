import argparse
import hashlib
import json
import os
import random
import re
import secrets
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import fitz

from bank import BOLD_END, BOLD_START, CHAPTER, STYLED_BANKS, SUBJECTS, index_document
from paper import BLANK, make_paper, select_paper_questions

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('PHYSIO_DATA', ROOT / 'local-data'))
LOCK = threading.Lock()
KINDS = ('Book', 'MCQ bank', 'Past paper', 'Syllabus')
MAX_BYTES = 32 * 1024 * 1024
TWO_COLUMN_SCAN = 'Physiology & Anatomy McQs 1st Year.pdf'
ANATOMY_BANK = 'Anatomy,  physiology mcq .pdf'
PAPER_TTL = 60 * 60
PAPER_CACHE = {}
PAPER_LOCK = threading.Lock()


def store_paper(pdf, filename):
    token = secrets.token_hex(16)
    now = time.monotonic()
    with PAPER_LOCK:
        for key, (_, _, expiry) in list(PAPER_CACHE.items()):
            if expiry <= now:
                del PAPER_CACHE[key]
        if len(PAPER_CACHE) >= 32:
            del PAPER_CACHE[next(iter(PAPER_CACHE))]
        PAPER_CACHE[token] = (pdf, filename, now + PAPER_TTL)
    return '/api/paper/' + token + '/' + filename


def get_paper(token):
    with PAPER_LOCK:
        entry = PAPER_CACHE.get(token)
        if entry and entry[2] <= time.monotonic():
            del PAPER_CACHE[token]
            return None
        return entry


def styled_text(page):
    lines = []
    for block in page.get_text('dict', flags=fitz.TEXTFLAGS_TEXT)['blocks']:
        for line in block.get('lines', []):
            lines.append(''.join(BOLD_START + span['text'] + BOLD_END if span['flags'] & 16 else span['text']
                                 for span in line['spans']))
    return '\n'.join(lines)


def extract(pdf, ocr=True, styled=False, two_columns=False):
    with fitz.open(stream=pdf, filetype='pdf') as doc:
        if doc.needs_pass or len(doc) > 450:
            raise ValueError('Use an unlocked PDF with 450 pages or fewer.')
        pages = [styled_text(page) if styled else page.get_text() for page in doc]
    missing = [index for index, value in enumerate(pages) if len(value.strip()) < 65]
    if ocr and missing:
        def read(index):
            with fitz.open(stream=pdf, filetype='pdf') as document:
                page = document[index]
                clips = [page.rect]
                if two_columns:
                    left, top, right, bottom = page.rect
                    middle = (left + right) / 2
                    clips = [fitz.Rect(left, top, middle, bottom), fitz.Rect(middle, top, right, bottom)]
                parts = []
                for clip in clips:
                    image = page.get_pixmap(clip=clip, dpi=200, colorspace=fitz.csGRAY).tobytes('png')
                    result = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '6' if two_columns else '3'],
                                            input=image, capture_output=True, timeout=35, check=True,
                                            env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
                    parts.append(result.stdout.decode())
            return index, '\n'.join(parts)
        with ThreadPoolExecutor(max_workers=4) as pool:
            for index, value in pool.map(read, missing):
                pages[index] = value or pages[index]
    return pages


def ingest(name, subject, kind, pdf, pages=None):
    ident = hashlib.sha256((subject + '\0' + kind + '\0').encode() + pdf).hexdigest()[:24]
    if pages is None:
        pages = extract(pdf, styled=name in STYLED_BANKS, two_columns=name == TWO_COLUMN_SCAN)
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
    docs = [json.loads(p.read_text()) for p in sorted(DATA.glob('*.json'))]
    by_name = {doc['name']: doc for doc in docs
               if doc['subject'] == 'Anatomy & Physiology' and doc['kind'] == 'MCQ bank'}
    scan, bank = by_name.get(TWO_COLUMN_SCAN), by_name.get(ANATOMY_BANK)
    if scan and bank:
        match_scan_answers(scan, bank)
    return docs


def match_scan_answers(scan, bank):
    def normalize(text):
        return re.sub(r'\s+', ' ', text).strip().casefold().rstrip(' .?')

    def signature(question):
        return normalize(question['stem']), tuple(sorted(map(normalize, question['options'])))

    matches = {}
    for q in bank['questions']:
        if q['answer'] is not None:
            matches.setdefault(signature(q), []).append(q)
    for q in scan['questions']:
        verified = matches.get(signature(q), [])
        if len(verified) != 1:
            continue
        original = verified[0]
        verified_option = normalize(original['options'][original['answer']])
        positions = [index for index, option in enumerate(q['options']) if normalize(option) == verified_option]
        if len(positions) != 1:
            continue
        q['chapter'] = original['chapter']
        if q['answer'] is None:
            q['answer'] = positions[0]
            q['answer_source'] = {'id': bank['id'], 'name': bank['name'], 'page': original['page']}


def summary(doc):
    result = {key: doc[key] for key in ('id', 'name', 'subject', 'kind', 'pages')}
    result['count'] = len(doc['questions']) + len(doc['facts'])
    result['chapters'] = sorted({q['chapter'] for q in doc['questions'] + doc['facts']}, key=chapter_order)
    return result


def chapter_order(value):
    return re.sub(r'\d+', lambda m: m[0].zfill(4), value)


def topic_words(value):
    words = re.findall(r'[^\W_]+', value.casefold())
    return [word[:-1] if len(word) > 3 and word.endswith('s') and not word.endswith(('ss', 'us', 'is')) else word
            for word in words]


def matches_topic(topic, *fields):
    if not topic:
        return True
    needle = ' ' + ' '.join(topic) + ' '
    return any(needle in ' ' + ' '.join(topic_words(field)) + ' ' for field in fields if field)


def quiz(request):
    if not isinstance(request, dict):
        raise ValueError('Quiz filters must be an object.')
    docs = library()
    subject = request.get('subject', '')
    source = request.get('source', '')
    chapter = request.get('chapter', '')
    topic_label = str(request.get('topic', '')).strip()
    if heading := CHAPTER.fullmatch(topic_label):
        topic_label = heading[2] or topic_label
    topic = topic_words(topic_label)
    mode = request.get('mode', 'Mixed')
    count = max(1, min(100, int(request.get('count', 10))))
    generated, imported = [], []
    chapter_subjects = {
        doc['subject'] for doc in docs
        if any(item['chapter'] == chapter for item in doc['facts'] + doc['questions'])
    }
    _, _, title = str(chapter).partition(' · ')
    if title.startswith('Chapter '):
        _, _, title = title.partition(' · ')
    chapter_topic = topic_words(title)

    def matches(q, doc, *fields):
        if chapter and q['chapter'] != chapter:
            if (mode != 'Mixed' or source or doc['kind'] == 'Book' or not chapter_topic
                    or doc['subject'] not in chapter_subjects):
                return False
            if not matches_topic(chapter_topic, q['chapter'], *fields):
                return False
        return matches_topic(topic, q['chapter'], *fields)

    for doc in docs:
        if doc['kind'] == 'Syllabus' or (subject and doc['subject'] != subject) or (source and doc['id'] != source):
            continue
        citation = {'id': doc['id'], 'name': doc['name'], 'kind': doc['kind'], 'subject': doc['subject']}
        if mode in ('Mixed', 'Existing', 'Past paper') and (mode != 'Past paper' or doc['kind'] == 'Past paper'):
            for q in doc['questions']:
                answer_text = q['options'][q['answer']] if q['answer'] is not None else ''
                if matches(q, doc, q['stem'], answer_text):
                    imported.append({**q, 'source': citation})
        if mode in ('Mixed', 'Book'):
            terms = {tuple(topic_words(fact['term'])): fact['term'] for fact in doc['facts']}
            for fact in doc['facts']:
                if not matches(fact, doc, fact['term'], fact['definition']):
                    continue
                answer_words = tuple(topic_words(fact['term']))
                alternatives = [term for words, term in terms.items() if words != answer_words
                                and not matches_topic(words, fact['definition'])]
                if len(alternatives) < 3:
                    continue
                choices = random.sample(alternatives, 3) + [fact['term']]
                random.shuffle(choices)
                phrase = fact.get('connector', 'is') + ' ' + fact['definition']
                generated.append(dict(stem='Which term matches this description? “' + fact['definition'] + '”',
                                      fill_stem='__________ ' + phrase + '.',
                                      options=choices, answer=choices.index(fact['term']), chapter=fact['chapter'],
                                      explanation=fact['term'] + ' ' + phrase + '.',
                                      page=fact['page'], source=citation))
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
        key = re.sub(r'\W+', '', question['stem'].casefold())
        if key not in unique or (unique[key]['answer'] is None and question['answer'] is not None):
            unique[key] = question
    if request.get('paper') is True:
        return select_paper_questions(unique.values(), count)
    return [q for q in unique.values() if not BLANK.search(q['stem'])][:count]


class App(BaseHTTPRequestHandler):
    def send_data(self, content, media, status=200, filename=None, disposition='attachment'):
        self.send_response(status)
        self.send_header('Content-Type', media)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        if filename:
            self.send_header('Content-Disposition', f'{disposition}; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def json(self, payload, status=200):
        self.send_data(json.dumps(payload, ensure_ascii=False).encode(), 'application/json; charset=utf-8', status)

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        static = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
                  '/style.css': ('style.css', 'text/css')}
        if path in static:
            name, media = static[path]
            self.send_data((ROOT / 'web' / name).read_bytes(), media + '; charset=utf-8')
        elif path == '/api/library':
            self.json([summary(doc) for doc in library()])
        elif match := re.fullmatch(r'/api/paper/([0-9a-f]{32})/([a-z0-9-]+\.pdf)', path):
            entry = get_paper(match[1])
            if not entry or match[2] != entry[1]:
                return self.send_data(b'This PDF link has expired. Prepare the PDF again from your exam review.',
                                      'text/plain; charset=utf-8', status=404)
            pdf, filename, _ = entry
            disposition = 'inline' if url.query == 'view=1' else 'attachment'
            self.send_data(pdf, 'application/pdf', filename=filename, disposition=disposition)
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
            if self.path in ('/api/paper', '/api/paper/prepare'):
                if length > 2 * 1024 * 1024:
                    return self.json({'error': 'The paper draft is too large.'}, 413)
                pdf, filename = make_paper(json.loads(self.rfile.read(length)))
                if self.path.endswith('/prepare'):
                    return self.json({'url': store_paper(pdf, filename), 'filename': filename}, 201)
                return self.send_data(pdf, 'application/pdf', filename=filename)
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
