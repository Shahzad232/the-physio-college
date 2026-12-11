import re
import unicodedata

SUBJECTS = ('Anatomy & Physiology', 'Biochemistry', 'Microbiology', 'Pharmaceutics', 'Pharmacognosy')
CHAPTER = re.compile(r'^\|?chapter\s*(?:no\.?\s*|#\s*)?(\d+(?:\s*&\s*\d+)?)\b[.|:\s-]*(.*)$', re.I)
QUESTION = re.compile(r'(?m)^\s*(?:Q\s*)?\d{1,3}[.)]\s*(?=\S)', re.I)
OPTION = re.compile(r'(?:^|\n|\t| {2,})\s*(?:\(([a-d])\)|([a-d])[.):])', re.I)
BOLD_START, BOLD_END = '\ufff9', '\ufffa'
STYLED_BANKS = {'Biochemistry mcq.pdf', 'Microbiology mcq.pdf',
                'Anatomy,  physiology mcq .pdf', 'PHARMACOGNOSY MCQs.pdf', 'PHARMACEUTICS MCQS.pdf'}
KEY = re.compile(r'\b(?:correct\s+answer|answer|ans)\s*[:.-]\s*\(?([a-d])\b', re.I)
DEFINITION = re.compile(r'^(.{3,65}?)[ :]+(is defined as|is|are|refers to|means|deals with)\s+(.{18,250})$', re.I)
HEADER = re.compile(r'\b(?:pharmacy council[, ]+lahore|block no\s*\.?\s*7|arranged by mam)\b', re.I)
NON_TERM = re.compile(
    r'^(?:the|a|an|in|some|any|each|if|when|while|with|those|from|such|according|one|both|or|'
    r'examples?|types of|functions of|millions of)\b'
    r'|\b(?:it|its|there|that|these|they|their|which|who|this|can|will|may|should|also)\b', re.I
)
INCOMPLETE = re.compile(r'\b(?:a|an|the|of|are|as|by|here|below|following|i{1,3}|iv)\.?$', re.I)
SENTENCE_BREAK = re.compile(r'(?<!\be\.g)(?<!\bi\.e)(?<=[.!?])\s+(?=[A-Z])')
RESTRICTED = re.compile(r'\b(?:toxins?|antiser[au]\w*|virulen\w*|pathogen\w*|rabies|anthrax|botulin\w*|smallpox|plague|cultivat\w*|cultur\w*|inoculat\w*|ferment\w*|vaccin\w*|aerosol\w*|genetically|recombinant|vectors?|plasmids?|engineering|conjugation|transformation|transduction)\b', re.I)


def clean(text):
    return ' '.join(unicodedata.normalize('NFKC', text).split())


def allowed(subject, text):
    return subject != 'Microbiology' or not RESTRICTED.search(text)


def book_facts(paragraphs, subject, page):
    heading = ''
    for lines, chapter in paragraphs:
        if CHAPTER.match(lines[0]) or re.match(r'^PART [A-Z]\b', lines[0], re.I):
            heading = ''
            continue
        first = re.sub(r'^\d{1,3}\.\s*', '', lines[0])
        if re.fullmatch(r'[\w][\w /&()-]{2,63}:?', first) and (
            len(lines) == 1 or first.isupper()
            or re.match(r'^(?:it is|these are|they are)\b', lines[1], re.I)
        ) and not DEFINITION.match(first):
            heading = first.rstrip(':')
            lines = lines[1:]
        paragraph = clean(' '.join(lines))
        paragraph = re.sub(r'(?<=[a-z]{2}\.)(?=[A-Z][a-z])', ' ', paragraph)
        for sentence in SENTENCE_BREAK.split(paragraph):
            sentence = sentence.strip(' .:;')
            if heading:
                sentence = re.sub(r'^(?:it|these|they)(?= (?:is|are)\b)', lambda _: heading,
                                  sentence, flags=re.I)
                heading = ''
            match = DEFINITION.fullmatch(sentence)
            if not match or not allowed(subject, sentence):
                continue
            term, connector, description = match.groups()
            term = term.strip(' :')
            if not re.fullmatch(r'[A-Z][A-Za-z0-9 ()/&-]{2,64}', term) or len(term.split()) > 6:
                continue
            if NON_TERM.search(term) or re.search(r'biotechnolog|recombinant|gene editing', sentence, re.I):
                continue
            if len({part.lower() for part in term.split()}) != len(term.split()):
                continue
            if re.search(r'\b' + re.escape(term) + r'\b', description, re.I):
                continue
            if INCOMPLETE.search(description) or not re.search(r'[a-z]{2,}$|\d[)%]?$|[a-z]{2,}\)$', description, re.I):
                continue
            if term.isupper() and len(term) > 5:
                term = term.capitalize()
            yield dict(term=term, connector=connector, definition=description, chapter=chapter, page=page)


def chapter_label(match, part, kind, heading):
    numbers = ' & '.join(str(int(number)) for number in re.findall(r'\d+', match[1]))
    suffix = match[2].strip()
    if kind == 'Book' and not suffix and 3 <= len(heading) <= 72 and re.match(r'^[A-Z]', heading):
        suffix = heading.title()
    return part + 'Chapter ' + numbers + (' · ' + suffix if suffix and kind == 'Book' else '')


def index_document(name, subject, kind, pages):
    chapter = 'Unassigned'
    part = ''
    text_pages, questions, facts = [], [], []
    for number, raw in enumerate(pages, 1):
        lines = []
        paragraphs = []
        paragraph = []
        paragraph_chapter = chapter
        raw_lines = raw.splitlines()
        if name == 'Anatomy and Physiology.pdf' and number == 2:
            part = 'Part A · '
        if name == 'Microbiology.pdf':
            starts = [6, 11, 27, 41, 54, 67, 74, 81, 88, 101, 105, 122, 128]
            printed = number - (number >= 14)
            chapter = 'Chapter ' + str(sum(start <= printed for start in starts)) if printed >= 6 else 'Unassigned'
        for line_number, line in enumerate(raw_lines):
            value = clean(line.replace(BOLD_START, '').replace(BOLD_END, ''))
            if not value or HEADER.search(value) or re.fullmatch(r'(?:page )?\d+', value, re.I):
                if paragraph:
                    paragraphs.append((paragraph, paragraph_chapter))
                    paragraph = []
                continue
            if match := re.fullmatch(r'(PART [A-Z])(?: \(.*\))?', value, re.I):
                part = match[1].title() + ' · '
            match = CHAPTER.match(value)
            if match and int(re.search(r'\d+', match[1])[0]) and not (
                name == 'Microbiology.pdf' or (name == 'Anatomy and Physiology.pdf' and number == 1)
            ):
                if paragraph:
                    paragraphs.append((paragraph, paragraph_chapter))
                    paragraph = []
                heading = next((clean(item) for item in raw_lines[line_number + 1:] if item.strip()), '')
                if name == 'Anatomy and Physiology.pdf' and part == 'Part B · ' and match[1] == '5':
                    heading = 'Respiratory System'
                chapter = chapter_label(match, part, kind, heading)
                if kind == 'Book':
                    continue
            lines.append((line.strip('\r'), chapter))
            if not paragraph:
                paragraph_chapter = chapter
            paragraph.append(value)
        if paragraph:
            paragraphs.append((paragraph, paragraph_chapter))
        text = '\n'.join(line for line, _ in lines)
        if kind == 'Syllabus':
            text_pages.append({'page': number, 'text': text})
            continue
        if kind in ('MCQ bank', 'Past paper'):
            offset = 0
            locations = []
            for line, topic in lines:
                locations.append((offset, topic))
                offset += len(line) + 1
            plain = text.replace(BOLD_START, ' ').replace(BOLD_END, ' ')
            emphasized = set()
            if name in STYLED_BANKS:
                for match in re.finditer(BOLD_START + '([^' + BOLD_END + ']*)' + BOLD_END, text):
                    emphasized.update(range(match.start(1), match.end(1)))
            starts = list(QUESTION.finditer(plain))
            for index, start in enumerate(starts):
                end = starts[index + 1].start() if index + 1 < len(starts) else len(text)
                block = plain[start.end():end]
                block = re.split(r'\n\s*(?:chapter\b|part [A-Z]\b)', block, maxsplit=1, flags=re.I)[0]
                options = list(OPTION.finditer(block))
                labels = [(m[1] or m[2]).lower() for m in options]
                if sorted(labels) != list('abcd'):
                    continue
                stem = clean(block[:options[0].start()])
                answer = KEY.search(block)
                choices = [clean(KEY.split(block[m.end():options[i + 1].start() if i < 3 else len(block)])[0])
                           for i, m in enumerate(options)]
                if (len(stem) < 12 or re.search(r'\b\d{1,3}[.)]\s+[A-Z]|\b[a-d][)]\s', stem)
                    or len({choice.casefold() for choice in choices}) != 4 or not all(0 < len(c) < 230 for c in choices)):
                    continue
                topic = next((label for position, label in reversed(locations) if position <= start.start()), chapter)
                marked = []
                for i, option in enumerate(options):
                    limit = options[i + 1].start() if i < 3 else option.end() + len(block[option.end():].split('\n')[0])
                    letters = [start.end() + index for index in range(option.end(), limit) if block[index].isalnum()]
                    if letters and all(index in emphasized for index in letters):
                        marked.append(labels[i])
                answer_label = answer[1].lower() if answer else marked[0] if len(marked) == 1 else None
                correct = 'abcd'.index(answer_label) if answer_label else None
                choices = [choice for _, choice in sorted(zip(labels, choices))]
                if allowed(subject, ' '.join([stem, *choices])):
                    questions.append(dict(stem=stem, options=choices, answer=correct,
                                          chapter=topic, page=number))
        else:
            facts.extend(book_facts(paragraphs, subject, number))
    return dict(name=name, subject=subject, kind=kind, pages=len(pages), questions=questions, facts=facts, text=text_pages)
