const $ = id => document.getElementById(id);
const subjects = ['Anatomy & Physiology', 'Biochemistry', 'Microbiology', 'Pharmaceutics', 'Pharmacognosy'];
let documents = [], questions = [], responses = [], position = 0;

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
  $('build-quiz').disabled = !hasQuestions;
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
  const link = element('a', name);
  link.href = '/pdf/' + id + (page ? '#page=' + page : '');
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
  for (const [name, id] of [['studio', 'studio'], ['library', 'library-view']]) {
    $(id).hidden = name !== view;
    const tab = $(name + '-tab');
    if (name === view) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
}
$('studio-tab').onclick = () => show('studio');
$('library-tab').onclick = () => show('library');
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
  const form = event.currentTarget;
  const button = form.querySelector('button[type=submit]');
  const request = Object.fromEntries(new FormData(form));
  request.topic = request.topic.trim() || $('syllabus-topic').value.trim();
  button.disabled = true;
  $('form-status').textContent = 'Building your practice set…';
  try {
    questions = await api('/api/quiz', {method: 'POST', body: JSON.stringify(request),
      headers: {'Content-Type': 'application/json'}});
    position = 0;
    responses = [];
    $('form-status').textContent = questions.length < Number(request.count) && questions.length
      ? 'Found ' + questions.length + ' matching questions.' : '';
    showQuestion();
  } catch (error) {
    $('form-status').textContent = error.message;
  } finally {
    button.disabled = Boolean($('source-status').textContent);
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
