'use strict';

const $ = id => document.getElementById(id);
const editor = $('editor');
const face = $('font');
const samples = {
  boot:   ['Boot', 'BOOT', 'Add <code>6*7=</code> after <code>BOOT</code>.'],
  calc:   ['Calculator', 'BOOT(37+13)*20-1=', 'Change <code>13</code> to <code>14</code> and follow the steps.'],
  plot:   ['Plotter', 'BOOTPLOT SIN(X*X)', 'Replace <code>SIN</code> with <code>COS</code>.'],
  nested: ['Two desktops', 'BOOTPLOT SIN(X*X);@FontComputer:BOOT(37+13)*20-1=', 'Change <code>13</code> to <code>14</code> in the inner calculator.'],
  curves: ['Two curves', 'BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(3X)', 'Change <code>3X</code> to <code>5X</code> in the inner plot.'],
  new:    ['Untitled', '', 'Type <code>BOOT</code>, then add <code>3+4=</code> or <code>PLOT SIN(X)</code>.'],
};
const typefaces = {
  mono: 'var(--mono)',
  serif: 'Georgia, serif',
  sans: 'Arial, sans-serif',
};
const states = {
  original: 'Both calculators show 42. The two screens share a single multiplication table.',
  call: 'The outer calculator still works. The inner editor now shows the letters because the boot rule no longer calls itself.',
  product: 'Both calculators now show 48. One product entry changed in this copy of the font. The input still says 6*7.',
};
const url = new URL(location.href);
const requested = url.searchParams.get('doc');
let current = Object.hasOwn(samples, requested) ? requested : 'nested';
let normal = 'mono';
let localId = 0;
let ready = false;
let timer;
let failed = '';
let variants = new Map();
let previous = null;

function toast(message) {
  $('toast').textContent = message;
  clearTimeout(timer);
  timer = setTimeout(() => { $('toast').textContent = ''; }, 2500);
}

function render() {
  const fc = face.value === 'fc';
  $('toggle').querySelector('span').textContent = fc ? 'Show text' : 'Show font';
  $('toggle').title = fc ? 'Switch to a regular typeface' : 'Switch to FontComputer';
  for (const id of ['notice', 'output', 'literal', 'empty', 'choose-original']) $(id).hidden = true;
  const text = editor.value;
  if (!fc) {
    $('literal').style.fontFamily = typefaces[face.value];
    $('literal').textContent = text || 'Type below';
    $('literal').hidden = false;
  } else if (!ready) {
    $('notice').textContent = failed || 'Loading FontComputer…';
    $('notice').hidden = false;
    $('choose-original').hidden = !failed;
  } else if (!text) {
    $('empty').hidden = false;
  } else {
    // Chrome can segment a space into separate runs. If that happens,
    // PLOTSIN and PLOT SIN are equivalent spellings in the font itself.
    // Expose any spelling change directly in the editor.
    const fits = FontComputer.draw($('output'), text);
    if (!fits && text.startsWith('BOOT') && /BOOTPLOT \S/.test(text)) {
      const compact = text.replaceAll('BOOTPLOT ', 'BOOTPLOT');
      if (compact !== text && FontComputer.draw($('output'), compact)) {
        editor.value = compact;
        toast('Using compact PLOT spelling for this browser.');
      } else {
        FontComputer.draw($('output'), text);
      }
    }
    $('output').hidden = false;
  }
  $('filename').textContent = samples[current][0] + '.txt' +
    (samples[current][1] === editor.value ? '' : ' *');
  fit();
}

function fit() {
  editor.style.height = 'auto';
  editor.style.height = Math.min(116, editor.scrollHeight) + 'px';
}

function openSample(key, focus = false) {
  current = key;
  face.value = 'fc';
  previous = 'fc';
  editor.value = samples[key][1];
  $('hint').innerHTML = samples[key][2];
  for (const button of document.querySelectorAll('[data-doc]')) {
    button.setAttribute('aria-current', String(button.dataset.doc === key));
  }
  render();
  if (focus) {
    editor.focus({ preventScroll: true });
    editor.setSelectionRange(editor.value.length, editor.value.length);
  }
}

function selectFont(value) {
  if (value !== 'fc') normal = value;
  face.value = value;
  previous = value;
  render();
  editor.focus({ preventScroll: true });
}

async function showExperiment(state) {
  if (!ready || !FontComputer.hasBytes()) return;
  const buttons = $('variants').querySelectorAll('button');
  for (const button of buttons) button.disabled = true;
  try {
    if (!variants.has(state)) variants.set(state, await FontComputer.variant(state));
    const { face, description } = variants.get(state);
    const canvas = $('test');
    const line = $('proof-line').textContent;
    if (!FontComputer.draw(canvas, line, face)) throw Error('Split run');
    // Some browsers accept the font but skip the substitution. Never
    // describe an edited result unless the rendered pixels also changed.
    const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
    if (state === 'original') variants.get(state).pixels = pixels;
    else if (!pixels.some((v, i) => v !== variants.get('original').pixels[i])) {
      throw Error('Unchanged image');
    }
    $('test-error').textContent = '';
    $('word').textContent = description;
    $('finding').textContent = states[state];
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.state === state));
    canvas.hidden = false;
  } catch {
    $('test').hidden = true;
    for (const button of buttons) button.setAttribute('aria-pressed', 'false');
    $('test-error').textContent = 'This browser could not display the experiment.';
    $('finding').textContent = $('word').textContent = '';
  } finally {
    for (const button of buttons) button.disabled = false;
  }
}

async function start(buffer) {
  $('variants').hidden = true;
  $('local').hidden = true;
  try {
    await FontComputer.load(buffer);
    ready = true;
    failed = '';
    if (FontComputer.hasBytes()) {
      variants.clear();
      $('variants').hidden = false;
      showExperiment('original');
    }
  } catch (e) {
    failed = e.message === 'Incompatible text shaper'
      ? 'Your browser could not shape the font. Try the video or open the font in a text editor.'
      : 'Choose the included FontComputer.ttf, or download and unzip the font.';
  }
  if (!ready || !FontComputer.hasBytes()) {
    $('local').hidden = false;
    $('test-error').textContent = 'Open the original font file to try this experiment.';
  }
  render();
}

for (const button of document.querySelectorAll('[data-doc]')) {
  button.addEventListener('click', () => openSample(button.dataset.doc));
}
for (const button of document.querySelectorAll('[data-state]')) {
  button.addEventListener('click', () => showExperiment(button.dataset.state));
}
editor.addEventListener('input', () => {
  if (/[\n\r]/.test(editor.value)) editor.value = editor.value.replace(/[\n\r]/g, '');
  render();
});
editor.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.isComposing) e.preventDefault();
});
$('paper').addEventListener('click', e => {
  if (!e.target.closest('button')) editor.focus({ preventScroll: true });
});
$('new').onclick = () => openSample('new', true);
$('reset').onclick = () => openSample(current, true);
$('toggle').onclick = () => selectFont(face.value === 'fc' ? normal : 'fc');
$('copy-text').onclick = async () => {
  try {
    await navigator.clipboard.writeText(editor.value);
  } catch {
    editor.select();
    if (!document.execCommand('copy')) return toast('Copy the selected line.');
  }
  toast('Copied the text.');
};
face.onchange = () => {
  if (face.value !== 'custom') return selectFont(face.value);
  face.value = previous || 'fc';
  $('fontfile').click();
};
$('fontfile').onchange = async e => {
  const f = e.target.files[0];
  if (!f) return;
  e.target.value = '';
  try {
    const key = 'LocalFont' + (++localId);
    const custom = await new FontFace(key, await f.arrayBuffer()).load();
    document.fonts.add(custom);
    typefaces[key] = key + ', serif';
    face.add(new Option(f.name, key), face.options.length - 1);
    selectFont(key);
  } catch {
    toast('Choose a TTF, OTF, WOFF, or WOFF2 file.');
  }
};
$('local').onclick = $('choose-original').onclick = () => $('original').click();
$('original').onchange = async e => {
  const f = e.target.files[0];
  if (!f) return;
  e.target.value = '';
  start(await f.arrayBuffer());
};

const movie = $('movie');
const video = movie.querySelector('video');
$('watch').onclick = event => {
  if (!movie.showModal) return;
  event.preventDefault();
  movie.showModal();
  if (video.ended) video.currentTime = 0;
  video.play().catch(() => {});
};
movie.querySelector('button').onclick = () => movie.close();
movie.addEventListener('close', () => video.pause());
movie.addEventListener('click', event => {
  if (event.target === movie) movie.close();
});
window.addEventListener('resize', fit);
openSample(current);
start(window.embeddedFont);
if (['dispatch', 'reader', 'lookup'].includes(requested)) {
  $('inside').scrollIntoView();
}
