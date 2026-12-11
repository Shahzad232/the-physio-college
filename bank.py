import re
import unicodedata

SUBJECTS = ('Anatomy & Physiology', 'Biochemistry', 'Microbiology', 'Pharmaceutics', 'Pharmacognosy')
CHAPTER = re.compile(r'^chapter\s*(?:no\.?\s*|#\s*)?(\d+(?:\s*&\s*\d+)?)\b[.:\s-]*(.*)$', re.I)
QUESTION = re.compile(r'(?m)^\s*(?:Q\s*)?\d{1,3}[.)]\s*(?=\S)', re.I)
OPTION = re.compile(r'(?:^|\n|\t| {2,})\s*(?:\(([a-d])\)|([a-d])[.):])', re.I)
BOLD_START, BOLD_END = '\ufff9', '\ufffa'
STYLED_BANKS = {'Biochemistry mcq.pdf', 'Microbiology mcq.pdf',
                'Anatomy,  physiology mcq .pdf', 'PHARMACOGNOSY MCQs.pdf', 'PHARMACEUTICS MCQS.pdf'}
KEY = re.compile(r'\b(?:correct\s+answer|answer|ans)\s*[:.-]\s*\(?([a-d])\b', re.I)
DEFINITION = re.compile(r'^(.{3,65}?)\s+(?:is defined as|is|are|refers to|means|deals with)\s+(.{22,250})$', re.I)
RESTRICTED = re.compile(r'\b(?:toxins?|antiser[au]\w*|virulen\w*|pathogen\w*|rabies|anthrax|botulin\w*|smallpox|plague|cultivat\w*|cultur\w*|inoculat\w*|ferment\w*|vaccin\w*|aerosol\w*|genetically|recombinant|vectors?|plasmids?|engineering|conjugation|transformation|transduction)\b', re.I)


def clean(text):
    return ' '.join(unicodedata.normalize('NFKC', text).split())


def allowed(subject, text):
    return subject != 'Microbiology' or not RESTRICTED.search(text)


def chapter_label(match, part, kind, lines, index):
    numbers = ' & '.join(str(int(number)) for number in re.findall(r'\d+', match[1]))
    suffix = match[2].strip()
    if kind == 'Book' and not suffix and index + 1 < len(lines):
        heading = clean(lines[index + 1])
        if 3 <= len(heading) <= 72 and re.match(r'^[A-Z]', heading):
            suffix = heading.title()
    return part + 'Chapter ' + numbers + (' · ' + suffix if suffix and kind == 'Book' else '')


def index_document(name, subject, kind, pages):
    chapter = 'Unassigned'
    part = ''
    text_pages, questions, facts = [], [], []
    for number, raw in enumerate(pages, 1):
        lines = []
        raw_lines = raw.splitlines()
        if name == 'Anatomy and Physiology.pdf' and number == 2:
            part = 'Part A · '
        if name == 'Microbiology.pdf':
            starts = [6, 11, 27, 41, 54, 67, 74, 81, 88, 101, 105, 122, 128]
            printed = number - (number >= 14)
            chapter = 'Chapter ' + str(sum(start <= printed for start in starts)) if printed >= 6 else 'Unassigned'
        for line_number, line in enumerate(raw_lines):
            value = clean(line.replace(BOLD_START, '').replace(BOLD_END, ''))
            if not value or re.fullmatch(r'(?:page )?\d+', value, re.I):
                continue
            if match := re.fullmatch(r'(PART [A-Z])(?: \(.*\))?', value, re.I):
                part = match[1].title() + ' · '
            match = CHAPTER.match(value)
            if match and int(re.search(r'\d+', match[1])[0]) and not (
                name == 'Microbiology.pdf' or (name == 'Anatomy and Physiology.pdf' and number == 1)
            ):
                next_headings = [item for item in raw_lines[line_number + 1:] if item.strip()]
                chapter = chapter_label(match, part, kind, [line, *next_headings], 0)
            if not re.search(r'pharmacy council, lahore|block no\s*\.?(?:\s*7)|arranged by mam', value, re.I):
                lines.append((line.strip('\r'), chapter))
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
            for sentence in re.split(r'(?<=[.!?])\s+', clean(text)):
                sentence = sentence.strip(' .')
                match = DEFINITION.fullmatch(sentence)
                if not match or not allowed(subject, sentence) or re.search(r'biotechnolog|recombinant|gene editing', sentence, re.I):
                    continue
                term, definition = match.groups()
                if not re.fullmatch(r'[A-Z][A-Za-z0-9 ()/-]{2,64}', term) or len(term.split()) > 7:
                    continue
                if re.match(r'^(?:The|These|This|It|There|They|Such|A|An|In|Some|Each)\b', term, re.I):
                    continue
                if term.casefold() in definition.casefold() or 'table of contents' in definition.lower():
                    continue
                facts.append(dict(term=term, definition=definition, chapter=chapter, page=number))
    return dict(name=name, subject=subject, kind=kind, pages=len(pages), questions=questions, facts=facts, text=text_pages)
