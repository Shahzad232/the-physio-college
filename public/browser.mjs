const core = fetch('./question-bank.json').then(response => {
  if (!response.ok) throw new Error('Could not load the question bank.');
  return response.json();
});
const originals = new Map();
const paperFiles = new Set();
const blank = /[_＿]{2,}|(?:\.\s*){3,}|…|[-–—]{3,}/;
const chapterPattern = /^chapter\s*(?:no\.?\s*|#\s*)?(\d+(?:\s*&\s*\d+)?)[.:\s-]*(.*)$/i;
const normalize = value => String(value).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const tokens = value => normalize(value).split(' ').map(word =>
  word.length > 3 && /s$/.test(word) && !/(ss|us|is)$/.test(word) ? word.slice(0, -1) : word).join(' ');
const matches = (topic, ...fields) => !topic || fields.some(field => (' ' + tokens(field || '') + ' ').includes(' ' + topic + ' '));
const shuffle = entries => {
  const shuffled = [...entries];
  for (let i = shuffled.length - 1; i > 0; i--) {
    const other = Math.floor(Math.random() * (i + 1));
    [shuffled[i], shuffled[other]] = [shuffled[other], shuffled[i]];
  }
  return shuffled;
};
const db = new Promise((resolve, reject) => {
  const request = indexedDB.open('physio-college-library', 1);
  request.onupgradeneeded = () => request.result.createObjectStore('pdfs', {keyPath: 'id'});
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});
async function storage(mode, action) {
  const database = await db;
  return new Promise((resolve, reject) => {
    const transaction = database.transaction('pdfs', mode);
    const request = action(transaction.objectStore('pdfs'));
    transaction.oncomplete = () => resolve(request.result);
    transaction.onabort = transaction.onerror = () => reject(transaction.error || request.error);
  });
}
async function library() {
  const records = await storage('readonly', store => store.getAll());
  for (const record of records) {
    if (!originals.has(record.id)) originals.set(record.id, URL.createObjectURL(record.pdf));
  }
  return [...await core, ...records];
}
function summary(doc) {
  const {id, name, subject, kind, pages, questions, facts} = doc;
  return {id, name, subject, kind, pages, count: questions.length + facts.length,
    chapters: [...new Set([...questions, ...facts].map(item => item.chapter))]};
}

function buildQuiz(library, request) {
  const count = Math.max(1, Math.min(100, Number(request.count) || 10));
  const topicLabel = request.topic?.trim() || '';
  const topic = tokens(chapterPattern.exec(topicLabel)?.[2] || topicLabel);
  const chapterTitle = tokens(request.chapter?.split(' · ').at(-1) || '');
  const matchingSubjects = new Set(library.filter(doc =>
    [...doc.facts, ...doc.questions].some(q => q.chapter === request.chapter)).map(doc => doc.subject));
  const imported = [], books = [];
  for (const doc of library) {
    if (request.subject && request.subject !== doc.subject || request.source && request.source !== doc.id) continue;
    const source = {id: doc.id, name: doc.name, kind: doc.kind, subject: doc.subject};
    function inScope(q, ...fields) {
      if (request.chapter && request.chapter !== q.chapter) {
        if (request.mode !== 'Mixed' || request.source || doc.kind === 'Book'
          || !request.chapter.includes(' · ') || !matchingSubjects.has(doc.subject)
          || !matches(chapterTitle, q.chapter, ...fields)) return false;
      }
      return matches(topic, q.chapter, ...fields);
    }
    if (['Mixed', 'Existing'].includes(request.mode) || request.mode === 'Past paper' && doc.kind === 'Past paper') {
      imported.push(...doc.questions.filter(q => inScope(q, q.stem, q.options[q.answer])).map(q => ({...q, source})));
    }
    if (!['Mixed', 'Book'].includes(request.mode)) continue;
    const terms = new Map(doc.facts.map(fact => [tokens(fact.term), fact.term]));
    for (const fact of doc.facts) {
      if (!inScope(fact, fact.term, fact.definition)) continue;
      const alternatives = [...terms].filter(([term]) => term !== tokens(fact.term) && !matches(term, fact.definition));
      if (alternatives.length < 3) continue;
      const options = shuffle([fact.term, ...shuffle(alternatives).slice(0, 3).map(([, term]) => term)]);
      const phrase = (fact.connector || 'is') + ' ' + fact.definition;
      books.push({stem: 'Which term matches this description? “' + fact.definition + '”',
        fill_stem: '__________ ' + phrase + '.', options, answer: options.indexOf(fact.term),
        explanation: fact.term + ' ' + phrase + '.', chapter: fact.chapter, page: fact.page, source});
    }
  }
  const first = shuffle(books), second = shuffle(imported);
  const unique = new Map();
  for (let i = 0; i < Math.max(first.length, second.length); i++) {
    for (const q of [first[i], second[i]]) {
      if (!q) continue;
      const key = normalize(q.stem);
      if (!unique.has(key) || unique.get(key).answer === null && q.answer !== null) unique.set(key, q);
    }
  }
  const candidates = [...unique.values()];
  if (!request.paper) return candidates.filter(q => !blank.test(q.stem)).slice(0, count);

  const mcqs = candidates.filter(q => !q.fill_stem && !blank.test(q.stem));
  const blanks = candidates.filter(q => !q.fill_stem && q.answer !== null && blank.test(q.stem));
  const either = candidates.filter(q => q.fill_stem && !blank.test(q.stem));
  const blankTarget = count > 1 ? Math.max(1, Math.floor(count * 0.3)) : 0;
  const mcqTarget = count - blankTarget;
  const selectedMCQs = mcqs.splice(0, mcqTarget);
  const selectedBlanks = blanks.splice(0, blankTarget);
  if (!selectedMCQs.length && either.length) selectedMCQs.push(either.shift());
  selectedBlanks.push(...either.splice(0, Math.max(0, blankTarget - selectedBlanks.length)));
  selectedMCQs.push(...either.splice(0, Math.max(0, mcqTarget - selectedMCQs.length)));
  const remaining = count - selectedMCQs.length - selectedBlanks.length;
  const extras = [...mcqs, ...either].slice(0, remaining);
  return [...selectedMCQs, ...extras].map(q => ({...q, kind: 'mcq'})).concat(
    [...selectedBlanks, ...blanks.slice(0, remaining - extras.length)].map(q => ({
      ...q, kind: 'blank', stem: (q.fill_stem || q.stem).replace(new RegExp(blank.source, 'g'),
        found => '__________' + (found.endsWith(' ') ? ' ' : '')),
      solution: q.options[q.answer]
    })));
}
const sensitive = /\b(?:toxins?|antiser[au]\w*|virulen\w*|pathogen\w*|rabies|anthrax|botulin\w*|smallpox|plague|cultivat\w*|cultur\w*|inoculat\w*|ferment\w*|vaccin\w*|aerosol\w*|genetically|recombinant|vectors?|plasmids?|engineering|conjugation|transformation|transduction)\b/i;
const allowed = (subject, text) => subject !== 'Microbiology' || !sensitive.test(text);
const clean = value => value.trim().replace(/\s+/g, ' ');

async function upload(options) {
  const file = options.body;
  const subject = decodeURIComponent(options.headers['X-Subject']);
  const kind = options.headers['X-Kind'];
  if (!file?.size || file.size > 32 * 1024 * 1024) throw new Error('Choose a PDF up to 32 MB.');
  const pdfjs = await import('./vendor/pdf.mjs');
  pdfjs.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdf.worker.mjs', import.meta.url).href;
  const data = await file.arrayBuffer();
  const id = crypto.randomUUID();
  const document = await pdfjs.getDocument({data, isEvalSupported: false,
    standardFontDataUrl: new URL('./vendor/standard_fonts/', import.meta.url).href}).promise;
  const item = {id, name: file.name, subject, kind, pages: document.numPages, text: [], facts: [], questions: [], pdf: file};
  let chapter = 'Unassigned';
  let ocr;
  try {
    if (document.numPages > 450) throw new Error('Choose a PDF with up to 450 pages.');
    for (let page = 1; page <= document.numPages; page++) {
      const current = await document.getPage(page);
      let text = (await current.getTextContent()).items.map(entry => (entry.str || '') + (entry.hasEOL ? '\n' : ' ')).join('');
      if (!text.trim()) {
        if (!ocr) {
          const {createWorker} = await import('./vendor/tesseract.mjs');
          ocr = await createWorker('eng', 1, {
            workerPath: new URL('./vendor/worker.min.js', import.meta.url).href,
            corePath: new URL('./vendor/ocr-core', import.meta.url).href,
            langPath: new URL('./vendor/ocr-data', import.meta.url).href,
            workerBlobURL: false
          });
        }
        const canvas = window.document.createElement('canvas');
        const viewport = current.getViewport({scale: 2});
        canvas.width = Math.ceil(viewport.width);
        canvas.height = Math.ceil(viewport.height);
        await current.render({canvasContext: canvas.getContext('2d'), viewport}).promise;
        text = (await ocr.recognize(canvas)).data.text;
      }
      if (!text.trim()) continue;
      item.text.push({page, text});
      const blocks = text.split(/(?=^\s*(?:chapter\b|(?:Q\s*)?\d{1,3}[.)]\s))/im);
      for (const block of blocks) {
        const first = block.trim().split('\n')[0];
        const heading = chapterPattern.exec(first);
        if (heading) chapter = 'Chapter ' + heading[1].replace(/\b0+(\d)/g, '$1');
        if (kind === 'Book') {
          for (const sentence of clean(block).split(/(?<=[.!?])\s+(?=[A-Z])/)) {
            const match = /^([A-Z][A-Za-z0-9 ()/&-]{2,53})\s+(is defined as|refers to|means|is|are)\s+(.{18,240})$/.exec(sentence.replace(/[.!?]$/, ''));
            if (match && !/\b(?:it|this|those|they|which|that|these|you|each|if)\b/i.test(match[1]) && allowed(subject, sentence)) {
              item.facts.push({term: match[1], connector: match[2], definition: match[3], chapter, page});
            }
          }
        } else if (kind !== 'Syllabus' && /^\s*(?:Q\s*)?\d{1,3}[.)]\s/i.test(block)) {
          const body = block.replace(/^\s*(?:Q\s*)?\d{1,3}[.)]\s*/i, '');
          const key = /\b(?:correct\s+answer|answer|ans)\s*[:.-]\s*\(?([a-d])\b/i.exec(body);
          const withoutKey = key ? body.slice(0, key.index) : body;
          const parts = [...withoutKey.matchAll(/(?:^|\s)(?:\(([a-d])\)|([a-d])[.):])(?=\s|[A-Z])/gi)];
          if (parts.map(match => (match[1] || match[2]).toLowerCase()).join('') !== 'abcd') continue;
          const stem = clean(withoutKey.slice(0, parts[0].index));
          const choices = parts.map((match, i) => clean(withoutKey.slice(match.index + match[0].length, parts[i + 1]?.index)));
          if (stem.length < 12 || stem.length > 1200 || choices.some(choice => !choice || choice.length > 500)
            || new Set(choices.map(normalize)).size !== 4 || !allowed(subject, [stem, ...choices].join(' '))) continue;
          item.questions.push({stem, options: choices, answer: key ? 'abcd'.indexOf(key[1].toLowerCase()) : null, chapter, page});
        }
      }
    }
  } finally {
    await Promise.all([document.destroy(), ocr?.terminate()]);
  }
  if (!item.text.length) throw new Error('No readable text could be extracted from this PDF.');
  if (kind !== 'Syllabus') item.text = [];
  await storage('readwrite', store => store.put(item));
  originals.set(id, URL.createObjectURL(file));
  return summary(item);
}

let pdfFonts;
async function paper(payload) {
  if (!payload.title?.trim()) throw new Error('Enter a paper title.');
  if (payload.questions.length < 1 || payload.questions.length > 100) throw new Error('Include 1–100 questions.');
  if (!pdfFonts) pdfFonts = Promise.all(['DejaVuSans', 'DejaVuSans-Bold'].map(async name => {
    const response = await fetch('./vendor/' + name + '.ttf');
    if (!response.ok) throw new Error('Could not load the print font.');
    const bytes = new Uint8Array(await response.arrayBuffer());
    let binary = '';
    for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
    return [name + '.ttf', btoa(binary)];
  })).catch(error => {pdfFonts = null; throw error;});
  const pdf = new window.jspdf.jsPDF({unit:'pt', format:'a4'});
  for (const [name, data] of await pdfFonts) {
    pdf.addFileToVFS(name, data);
    pdf.addFont(name, 'PrintSans', name.includes('Bold') ? 'bold' : 'normal');
  }
  const width = pdf.internal.pageSize.getWidth(), height = pdf.internal.pageSize.getHeight();
  const margin = 42;
  const end = height - 45;
  let y = margin;
  function format(text, font = 'normal', size = 10, indent = 0) {
    pdf.setFont('PrintSans', font).setFontSize(size);
    return {lines:pdf.splitTextToSize(clean(text), width - 2 * margin - indent), font, size, indent};
  }
  function write(block, align = 'left') {
    pdf.setFont('PrintSans', block.font).setFontSize(block.size);
    for (const line of block.lines) {
      if (y + block.size > end) {pdf.addPage(); y = margin;}
      y += block.size + 4;
      pdf.text(line, align === 'center' ? width / 2 : margin + block.indent, y, {align});
    }
  }
  write(format('The Physio College', 'bold', 12), 'center');
  write(format(payload.title, 'bold', 18), 'center');
  const details = [payload.subject || '', 'Total marks: ' + payload.questions.length,
    payload.minutes ? 'Time allowed: ' + payload.minutes + ' min' : ''].filter(Boolean);
  write(format(details.join('   |   ')), 'center');
  y += 7;
  write(format('Name: _______________________   Roll No.: __________   Date: __________'));
  write(format('Each question carries one mark.'));
  let number = 0, section = 0;
  for (const [kind, label, instruction] of [
    ['mcq', 'Multiple-choice questions', 'Circle one answer for each question.'],
    ['blank', 'Fill in the blanks', 'Choose the correct option and write it in the blank.']
  ]) {
    const group = payload.questions.filter(q => q.kind === kind);
    if (!group.length) continue;
    const heading = format('Section ' + 'AB'[section++] + ' — ' + label, 'bold', 13);
    for (let i = 0; i < group.length; i++) {
      const q = group[i];
      number++;
      if (!q.stem?.trim()) throw new Error('Enter question ' + number + '.');
      if (kind === 'blank' && !blank.test(q.stem)) throw new Error('Question ' + number + ' needs underscores for its blank.');
      if (q.options.length !== 4 || q.options.some(option => !option.trim())
        || new Set(q.options.map(normalize)).size !== 4) throw new Error('Question ' + number + ' needs four different options.');
      const rows = [format(number + '. ' + q.stem, 'bold'),
        ...q.options.map((option, j) => format('ABCD'[j] + '. ' + option, 'normal', 10, 19))];
      const prefix = i === 0 ? [heading, format(instruction)] : [];
      if (y + [...prefix, ...rows].reduce((n, row) => n + row.lines.length * (row.size + 4), 12) > end && y > margin) {
        pdf.addPage(); y = margin;
      }
      y += 8;
      for (const row of [...prefix, ...rows]) write(row);
    }
  }
  for (let i = 1; i <= pdf.getNumberOfPages(); i++) {
    pdf.setPage(i).setFont('PrintSans','normal').setFontSize(8);
    pdf.line(margin, height - 32, width - margin, height - 32);
    pdf.text('The Physio College', margin, height - 20);
    pdf.text('Page ' + i, width - margin, height - 20, {align:'right'});
  }
  const filename = (normalize(payload.title).replace(/[^a-z0-9 ]/g, '').trim().replace(/ +/g, '-').slice(0,75) || 'exam-paper') + '.pdf';
  const url = URL.createObjectURL(pdf.output('blob'));
  paperFiles.add(url);
  if (paperFiles.size > 12) {
    const oldest = paperFiles.values().next().value;
    URL.revokeObjectURL(oldest);
    paperFiles.delete(oldest);
  }
  return {url, openUrl: url, filename};
}

window.studioLocal = {
  source(id) {return originals.get(id);},
  async request(path, options) {
    if (path === '/api/library') return (await library()).map(summary);
    if (path === '/api/quiz') return buildQuiz(await library(), JSON.parse(options.body));
    if (path === '/api/upload') return upload(options);
    if (path.startsWith('/api/syllabus/')) return (await library()).find(doc => doc.id === path.split('/').at(-1))?.text || [];
    if (path === '/api/paper/prepare') return paper(JSON.parse(options.body));
    throw new Error('This action is unavailable.');
  }
};

await import('./app.js');
