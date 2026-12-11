const $ = id => document.getElementById(id);
const subjects = ['Anatomy & Physiology', 'Biochemistry', 'Microbiology', 'Pharmaceutics', 'Pharmacognosy'];
let documents = [], questions = [], responses = [], position = 0;
let building = false;
let paperQuestions = [];
let downloading = false;
let paperRevision = 0;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function selectOptions(select, choices) {
  const previous = select.value;
  select.replaceChildren(...choices.map(([value, label]) => new Option(label, value)));
  if (choices.some(([value]) => value === previous)) select.value = previous;
}

async function api(path, options) {
  if (window.studioLocal) return window.studioLocal.request(path, options);
  const response = await fetch(path, options);
  if (response.status === 401) throw new Error('Open the private preview from your signed-in Codex chat.');
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('The workspace did not respond. Try again in a moment.');
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Something went wrong.');
  return result;
}

function syncFilters() {
  const subject = $('subject').value;
  const mode = $('mode').value;
  const sources = documents.filter(doc => doc.count > 0 && (!subject || doc.subject === subject) && doc.kind !== 'Syllabus'
    && (mode !== 'Book' || doc.kind === 'Book')
    && (mode !== 'Existing' || doc.kind !== 'Book')
    && (mode !== 'Past paper' || doc.kind === 'Past paper'));
  selectOptions($('source'), [['', 'All matching documents'], ...sources.map(doc => [doc.id, doc.name])]);
  const hasQuestions = sources.length > 0;
  $('build-quiz').disabled = $('build-paper').disabled = building || !hasQuestions;
  $('source-status').textContent = hasQuestions ? '' : mode === 'Past paper'
    ? 'Add a PDF as a Past paper in the Source Library to use this mode.'
    : 'Import a matching book or question bank in the Source Library.';
  const chapters = [...new Set(sources.filter(doc => !$('source').value || doc.id === $('source').value)
    .flatMap(doc => doc.chapters))].sort((a, b) => a.localeCompare(b, undefined, {numeric: true}));
  selectOptions($('chapter'), [['', 'All chapters'], ...chapters.map(chapter => [chapter, chapter])]);
  const syllabuses = documents.filter(doc => doc.kind === 'Syllabus' && (!subject || doc.subject === subject));
  const oldSyllabus = $('syllabus').value;
  $('syllabus-field').hidden = !syllabuses.length;
  selectOptions($('syllabus'), [['', 'Choose a syllabus'], ...syllabuses.map(doc => [doc.id, doc.name])]);
  if (oldSyllabus !== $('syllabus').value) $('syllabus').dispatchEvent(new Event('change'));
  $('form-status').textContent = '';
}

function sourceLink(id, name, page) {
  const url = window.studioLocal ? window.studioLocal.source(id) : '/pdf/' + id;
  if (!url) return element('span', name);
  const link = element('a', name);
  link.href = url + (page ? '#page=' + page : '');
  link.target = '_blank';
  link.rel = 'noopener';
  return link;
}

async function loadLibrary() {
  documents = await api('/api/library');
  documents.sort((a, b) => a.subject.localeCompare(b.subject) || a.kind.localeCompare(b.kind) || a.name.localeCompare(b.name));
  syncFilters();
  $('source-count').textContent = documents.length + ' PDFs';
  $('library-list').replaceChildren(...documents.map(doc => {
    const item = element('div', undefined, 'file');
    item.append(sourceLink(doc.id, doc.name), element('p',
      [doc.subject, doc.kind, doc.pages + ' pages',
        ...(doc.kind === 'Syllabus' ? [] : [doc.count + (doc.kind === 'Book' ? ' candidate definitions' : ' imported MCQs')])
      ].join(' · '), 'source'));
    return item;
  }));
}

function show(view) {
  for (const [name, id] of [['studio', 'studio'], ['library', 'library-view'], ['paper', 'paper-view']]) {
    $(id).hidden = name !== view;
    const tab = $(name + '-tab');
    if (name === view) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
}
$('studio-tab').onclick = () => show('studio');
$('library-tab').onclick = () => show('library');
$('paper-tab').onclick = () => show('paper');
$('paper-back').onclick = () => show('studio');
selectOptions($('subject'), [['', 'All subjects'], ...subjects.map(value => [value, value])]);
selectOptions($('upload-subject'), subjects.map(value => [value, value]));
['subject', 'mode', 'source'].forEach(id => $(id).addEventListener('change', syncFilters));

$('syllabus').addEventListener('change', async () => {
  const id = $('syllabus').value;
  $('syllabus-topic').value = '';
  $('syllabus-topic').hidden = true;
  $('syllabus-topics').replaceChildren();
  if (!id) return;
  try {
    const pages = await api('/api/syllabus/' + id);
    if ($('syllabus').value !== id) return;
    const topics = [...new Set(pages.flatMap(page => page.text.split(/[;•\n]|\s+\d+[.)]\s+/))
      .map(text => text.trim().replace(/^\d{1,3}[.)]\s+|^[-–•]\s*/, ''))
      .filter(text => text.length >= 3 && text.length <= 130))];
    $('syllabus-topics').replaceChildren(...topics.map(topic => new Option(topic)));
    $('syllabus-topic').hidden = false;
  } catch (error) {
    $('form-status').textContent = error.message;
  }
});

$('upload-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const input = new FormData(form);
  const button = form.querySelector('button[type=submit]');
  const pdf = input.get('pdf');
  if (pdf.size > 32 * 1024 * 1024) {
    $('upload-status').textContent = 'Choose a PDF up to 32 MB.';
    return;
  }
  button.disabled = true;
  $('upload-status').textContent = 'Reading PDF. Scanned pages take longer.';
  try {
    const result = await api('/api/upload', {method: 'POST', body: pdf, headers: {
      'X-Filename': encodeURIComponent(pdf.name),
      'X-Subject': encodeURIComponent(input.get('subject')),
      'X-Kind': input.get('kind')
    }});
    form.elements.pdf.value = '';
    await loadLibrary();
    $('upload-status').textContent = 'Imported ' + result.name + '.';
    if (result.kind !== 'Syllabus' && result.count === 0) {
      $('upload-status').textContent += ' No complete questions or definitions could be extracted.';
    }
  } catch (error) {
    $('upload-status').textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

$('quiz-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (building) return;
  const makePaper = event.submitter?.id === 'build-paper';
  const request = Object.fromEntries(new FormData(event.currentTarget));
  request.topic = request.topic.trim() || $('syllabus-topic').value.trim();
  if (makePaper) request.paper = true;
  building = true;
  $('build-quiz').disabled = $('build-paper').disabled = true;
  $('form-status').textContent = makePaper ? 'Building your exam paper…' : 'Building your practice set…';
  try {
    const result = await api('/api/quiz', {method: 'POST', body: JSON.stringify(request),
      headers: {'Content-Type': 'application/json'}});
    if (makePaper) {
      $('form-status').textContent = result.length ? '' : 'No matching questions. Try a broader chapter or topic.';
      if (result.length) startPaper(result, request.subject, Number(request.count));
      return;
    }
    questions = result;
    position = 0;
    responses = [];
    $('form-status').textContent = questions.length < Number(request.count) && questions.length
      ? 'Found ' + questions.length + ' matching questions.' : '';
    showQuestion();
  } catch (error) {
    $('form-status').textContent = error.message;
  } finally {
    building = false;
    $('build-quiz').disabled = $('build-paper').disabled = Boolean($('source-status').textContent);
  }
});

function updatePaperCount() {
  const selected = paperQuestions.filter(q => q.include);
  const blanks = selected.filter(q => q.kind === 'blank').length;
  const count = selected.length;
  $('paper-count').textContent = `${count - blanks} MCQs · ${blanks} fill-in-the-blanks · ${count} marks`;
  $('download-paper').disabled = $('download-paper-bottom').disabled = downloading || !count;
}

function startPaper(set, subject, requested) {
  paperQuestions = set.map(question => ({...question, options: [...question.options], include: true}));
  $('paper-form').reset();
  $('paper-title').value = 'MCQ Test';
  $('paper-subject').value = subject;
  $('paper-found').textContent = set.length < requested ? 'Found ' + set.length + ' of ' + requested + ' requested' : '';
  invalidatePaperPDF();
  let index = 0;
  const sections = [];
  for (const [kind, title] of [['mcq', 'Multiple-choice questions'], ['blank', 'Fill in the blanks']]) {
    const group = paperQuestions.filter(question => question.kind === kind);
    if (!group.length) continue;
    const section = element('section', undefined, 'paper-section');
    const list = element('ol', undefined, 'paper-list');
    list.append(...group.map(question => paperQuestion(question, index++)));
    section.append(element('h3', title), list);
    sections.push(section);
  }
  $('paper-sections').replaceChildren(...sections);
  $('paper-tab').hidden = false;
  updatePaperCount();
  show('paper');
  window.scrollTo(0, 0);
  $('paper-heading').focus({preventScroll: true});
}

function paperQuestion(question, index) {
  const item = element('li', undefined, 'paper-question');
  const top = element('div', undefined, 'paper-question-head');
  const included = element('label', undefined, 'paper-include');
  const checkbox = element('input');
  checkbox.type = 'checkbox';
  checkbox.checked = true;
  checkbox.setAttribute('aria-label', 'Include question ' + (index + 1) + ' in student PDF');
  checkbox.onchange = () => {
    question.include = checkbox.checked;
    item.classList.toggle('excluded', !checkbox.checked);
    $('paper-status').textContent = '';
    updatePaperCount();
  };
  included.append(checkbox, document.createTextNode('Include'));
  top.append(element('span', 'Question ' + (index + 1)), included);
  const stem = element('h3', question.stem);
  const options = element('ol', undefined, 'paper-options');
  options.type = 'A';
  const choices = question.options.map(text => element('li', text));
  options.append(...choices);
  const source = element('p', undefined, 'source');
  source.append(sourceLink(question.source.id, question.source.name, question.page),
    document.createTextNode(' · PDF page ' + question.page));
  const keyText = question.kind === 'blank' ? 'Expected answer: ' + question.solution
    : question.answer === null ? 'No verified source key' : 'Source key: ' + 'ABCD'[question.answer];
  const key = element('p', keyText, 'source');
  const editor = element('details', undefined, 'paper-editor');
  editor.append(element('summary', 'Edit question'));

  function addEdit(label, value, maxlength, onChange) {
    const field = element('label', label);
    const input = element('textarea');
    input.value = value;
    input.maxLength = maxlength;
    input.rows = 2;
    input.oninput = () => {
      onChange(input.value);
      $('paper-status').textContent = '';
    };
    field.append(input);
    editor.append(field);
  }
  addEdit('Question text', question.stem, 1200, value => {question.stem = stem.textContent = value;});
  if (question.kind === 'blank') editor.append(element('p', 'Use underscores where students should write.', 'note'));
  question.options.forEach((option, i) => addEdit('Option ' + 'ABCD'[i], option, 500, value => {
    question.options[i] = choices[i].textContent = value;
  }));
  item.append(top, stem, options, source, key, editor);
  return item;
}

function showPaperFiles(file) {
  for (const group of document.querySelectorAll('.paper-files')) {
    group.hidden = !file;
    group.previousElementSibling.hidden = Boolean(file);
    if (file) {
      const download = group.querySelector('[data-paper-download]');
      download.href = file.url;
      download.download = file.filename;
      group.querySelector('[data-paper-open]').href = file.openUrl || file.url + '?view=1';
    }
  }
}

function invalidatePaperPDF() {
  paperRevision++;
  showPaperFiles(null);
  $('paper-status').textContent = '';
}

$('paper-form').addEventListener('input', invalidatePaperPDF);
$('paper-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (downloading) return;
  const fromBottom = event.submitter === $('download-paper-bottom');
  const fields = new FormData(event.currentTarget);
  const selected = paperQuestions.filter(q => q.include)
    .map(({kind, stem, options}) => ({kind, stem, options}));
  if (!selected.length) return;
  const revision = paperRevision;
  const submitter = event.submitter || $('download-paper');
  downloading = true;
  updatePaperCount();
  $('paper-status').textContent = 'Preparing printable PDF…';
  try {
    const file = await api('/api/paper/prepare', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({title: fields.get('title'), subject: fields.get('subject'),
        minutes: fields.get('minutes') ? Number(fields.get('minutes')) : null, questions: selected})});
    if (revision !== paperRevision) return;
    showPaperFiles(file);
    $('paper-status').textContent = 'The PDF is ready to download or open for printing.';
    submitter.nextElementSibling.querySelector('[data-paper-download]').focus();
  } catch (error) {
    if (revision !== paperRevision) return;
    $('paper-status').textContent = error.message;
    if (fromBottom) $('paper-status').focus();
  } finally {
    downloading = false;
    updatePaperCount();
  }
});

function action(label, onClick, disabled = false) {
  const button = element('button', label, 'secondary');
  button.disabled = disabled;
  button.onclick = onClick;
  return button;
}

function showQuestion() {
  render();
  const title = $('practice-title');
  title.focus({preventScroll: true});
  const bounds = title.getBoundingClientRect();
  if (bounds.top < 0 || bounds.bottom > window.innerHeight || window.matchMedia('(max-width: 740px)').matches) {
    title.scrollIntoView({block: 'start'});
  }
}

function render() {
  const body = $('practice-body');
  const question = questions[position];
  $('progress').textContent = questions.length ? Math.min(position + 1, questions.length) + ' / ' + questions.length : '';
  $('practice-title').textContent = !questions.length ? 'No matching questions' : question ? 'Your questions' : 'Practice results';
  const card = element('div', undefined, 'question');
  body.replaceChildren(card);
  if (!questions.length) {
    card.append(element('p', 'Try a broader chapter or keyword, or add a matching PDF to the Source Library.'));
    return;
  }
  if (!question) {
    const graded = questions.filter(q => q.answer !== null).length;
    const correct = questions.filter((q, index) => q.answer !== null && q.answer === responses[index]).length;
    const attempted = responses.filter(answer => answer !== undefined).length;
    card.append(element('h3', graded ? correct + ' of ' + graded + ' graded questions correct' : 'Practice set complete'),
      element('p', attempted + ' answered · ' + (questions.length - graded) + ' without a verified answer key'),
      action('Review questions', () => {position = 0; showQuestion();}));
    return;
  }
  const selected = responses[position];
  card.append(element('p', question.source.subject + ' · ' + question.chapter, 'eyebrow'), element('h3', question.stem));
  const choices = element('div', undefined, 'choices');
  question.options.forEach((option, index) => {
    const button = element('button', undefined, 'choice');
    button.append(element('b', 'ABCD'[index]), element('span', option));
    button.setAttribute('aria-pressed', selected === index);
    if (selected !== undefined && question.answer !== null) {
      if (question.answer === index) button.classList.add('correct');
      else if (selected === index) button.classList.add('incorrect');
    }
    button.onclick = () => {
      if (responses[position] !== undefined) return;
      responses[position] = index;
      render();
      $('practice-feedback').focus();
    };
    choices.append(button);
  });
  card.append(choices);
  if (selected !== undefined) {
    const feedback = question.answer === null ? 'Ungraded · No verified answer key in the imported text.'
      : (selected === question.answer ? 'Correct. ' : 'Correct answer: ' + question.options[question.answer] + '. ')
        + (question.explanation || '');
    const message = element('p', feedback, 'feedback');
    message.id = 'practice-feedback';
    message.tabIndex = -1;
    if (question.answer_source) {
      const {id, name, page} = question.answer_source;
      message.append(document.createTextNode(' Answer key · '), sourceLink(id, name, page));
    }
    card.append(message);
  }
  const source = element('p', question.source.kind + ' · ', 'source');
  source.append(sourceLink(question.source.id, question.source.name, question.page),
    document.createTextNode(' · PDF page ' + question.page));
  card.append(source);
  const actions = element('div', undefined, 'actions');
  actions.append(action('Previous', () => {position--; showQuestion();}, position === 0),
    action(position === questions.length - 1 ? 'See results' : 'Next question →', () => {position++; showQuestion();}));
  card.append(actions);
}

loadLibrary().catch(error => {$('form-status').textContent = error.message;});
