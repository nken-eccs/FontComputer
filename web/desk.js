'use strict';
const $ = (id) => document.getElementById(id);
const editor = $('editor'),
  paper = $('paper'),
  face = $('font'),
  size = $('size');
const typeset = new FontLines($('typeset'));
const menus = [...document.querySelectorAll('details')];
const buttons = [...document.querySelectorAll('[data-doc]')];
const video = document.querySelector('video');
const original = {
  nested: 'BOOTPLOT SIN(X);@FontComputer:BOOT3+4=',
  curves: 'BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(3X)',
  calc: 'BOOT(37+13)*20-1=',
  plot: 'BOOTPLOT SIN(X*X)',
  boot: 'BOOT',
};
const fonts = {
  fc: 'FontComputer, monospace',
  mono: '"SFMono-Regular", Consolas, "Liberation Mono", monospace',
  sans: 'Arial, "Hiragino Kaku Gothic ProN", sans-serif',
  serif: 'Georgia, "Times New Roman", serif',
};
const docs = new Map();
let doc,
  current,
  serial = 0,
  localId = 0,
  timer,
  usable = false;
let font = 'fc',
  normal = 'mono',
  actualSize = 18;
const make = (name, text) => ({
  name,
  text,
  past: [],
  future: [],
  start: text.length,
  end: text.length,
});

function notify(text) {
  clearTimeout(timer);
  $('message').textContent = text;
  timer = setTimeout(() => {
    $('message').textContent = '';
  }, 2900);
}

function remember() {
  if (!doc) return;
  doc.text = editor.value;
  doc.start = editor.selectionStart;
  doc.end = editor.selectionEnd;
}

function snapshot() {
  return { text: doc.text, start: doc.start, end: doc.end };
}

function setDoc(key, initial, changeFont = true) {
  remember();
  if (initial !== undefined) {
    docs.set(key, initial);
    const button = document.createElement('button'),
      label = document.createElement('span');
    label.textContent = initial.name;
    button.append(label);
    button.title = initial.name;
    button.onclick = () => {
      closeMenus();
      setDoc(key, undefined, false);
    };
    $('recent').prepend(button);
  }
  if (!docs.has(key)) {
    const name = buttons.find((b) => b.dataset.doc === key).textContent.trim();
    docs.set(key, make(name, original[key]));
  }
  current = key;
  doc = docs.get(key);
  $('filename').textContent = doc.name;
  $('window').hidden = false;
  $('restore').hidden = true;
  buttons.forEach((b) => b.setAttribute('aria-current', String(key === b.dataset.doc)));
  editor.value = doc.text;
  editor.setSelectionRange(doc.start, doc.end);
  if (changeFont) setFont(usable ? 'fc' : 'mono');
  else layout();
  editor.scrollLeft = editor.scrollTop = 0;
  update();
}

function update() {
  const lines = doc.text.split('\n').length;
  const characters = Array.from(doc.text).length;
  $('count').textContent =
    lines +
    (lines === 1 ? ' line' : ' lines') +
    '   ' +
    characters +
    (characters === 1 ? ' character' : ' characters');
  $('hint').hidden = !!doc.text || font !== 'fc' || document.activeElement === editor;
  document.querySelector('[data-act=undo]').disabled = !doc.past.length;
  document.querySelector('[data-act=redo]').disabled = !doc.future.length;
  $('filename').textContent =
    doc.name + (current in original && doc.text !== original[current] ? ' *' : '');
}

function edit() {
  if (doc.text !== editor.value) {
    doc.past.push(snapshot());
    if (doc.past.length > 200) doc.past.shift();
    doc.future.length = 0;
  }
  remember();
  update();
  layout();
}

function change(from, to) {
  if (!from.length) return;
  to.push(snapshot());
  const state = from.pop();
  Object.assign(doc, state);
  editor.value = state.text;
  editor.setSelectionRange(state.start, state.end);
  update();
  layout();
  focusEditor();
}

function focusEditor() {
  editor.focus({ preventScroll: true });
}

function layout() {
  if (!doc || $('window').hidden) return;
  const w = paper.clientWidth,
    h = paper.clientHeight;
  const special = font === 'fc',
    auto = size.value === 'auto';
  const lineCount = doc.text.split('\n').length;
  const length = Math.max(...doc.text.split('\n').map((t) => Array.from(t).length), 1);
  const pad = Math.max(10, Math.min(24, w * 0.035));
  let px = Number(size.value);
  if (auto) {
    if (special) px = Math.max(28, Math.floor(Math.min((w - pad * 2) / 3.5, (h - 2 * pad) / 3.5)));
    else px = Math.max(16, Math.min(24, Math.floor((w - pad * 2 - 8) / (length * 0.61))));
  }
  actualSize = px;
  const soft = !special && auto;
  if (editor.wrap !== (soft ? 'soft' : 'off')) editor.wrap = soft ? 'soft' : 'off';
  editor.style.whiteSpace = soft ? 'pre-wrap' : 'pre';
  editor.style.overflowWrap = soft ? 'anywhere' : 'normal';
  // The editable layer handles the native caret, selection, paste and IME.
  // Only the non-editable layer shapes the actual FontComputer text.
  editor.style.fontSize = (special ? 16 : px) + 'px';
  const lines = soft
    ? doc.text
        .split('\n')
        .reduce(
          (l, t) => l + Math.max(1, Math.ceil(((t.length + 1) * px * 0.61) / (w - 2 * pad))),
          0,
        )
    : lineCount;
  const ch = (special ? 3.5 : 1.5) * px;
  const top = Math.max(0, Math.floor((h - ch * lines) / 2));
  let center = auto || w >= px * (special ? 3.5 : length * 0.62) + pad * 2;
  editor.style.letterSpacing = '';
  editor.style.lineHeight = special ? ch + 'px' : '';
  if (special) {
    const width = typeset.set(editor.value, px, top, Math.round(pad), center);
    if (lineCount === 1 && width > 0) {
      // Spread caret positions over the combined cluster.
      editor.style.letterSpacing = 'calc(' + width / length + 'px - 1ch)';
      if (width + pad * 2 > w) center = false;
    }
  } else typeset.reset();
  editor.style.textAlign = center ? 'center' : 'left';
  editor.style.padding = top + 'px ' + Math.round(pad) + 'px 0';
  typeset.paint(editor);
  size.title = auto ? 'Auto (' + actualSize + ' px)' : actualSize + ' px';
}

function setFont(f) {
  if (f === 'fc' && !usable) {
    f = 'mono';
    notify('FontComputer could not load.');
  }
  if (f !== 'fc') normal = f;
  font = f;
  face.value = f;
  editor.style.fontFamily = f === 'fc' ? 'monospace' : fonts[f];
  editor.classList.toggle('computer', f === 'fc');
  const toggle = $('toggle');
  toggle.querySelector('span').textContent = f === 'fc' ? 'Show Text' : 'Show Font';
  toggle.setAttribute('aria-pressed', String(f !== 'fc'));
  toggle.title = f === 'fc' ? 'Edit the source text' : 'Switch to FontComputer';
  size.value = 'auto';
  layout();
  update();
  editor.scrollLeft = 0;
  editor.scrollTop = 0;
}

function closeMenus() {
  menus.forEach((m) => (m.open = false));
}
menus.forEach((m) =>
  m.addEventListener('toggle', () => {
    if (m.open) menus.filter((other) => other !== m).forEach((other) => (other.open = false));
  }),
);

document.addEventListener('pointerdown', (e) => {
  if (!e.target.closest('details')) closeMenus();
});

function openDialog(id) {
  document.querySelectorAll('dialog[open]').forEach((d) => d.close());
  $(id).showModal();
}
video.addEventListener('error', () => {
  if ($('movie').open) notify('Download the video to play it.');
});
$('movie').addEventListener('close', () => video.pause());
for (const dialog of document.querySelectorAll('dialog')) {
  dialog.addEventListener('click', (e) => {
    if (e.target !== dialog) return;
    const b = dialog.getBoundingClientRect();
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom)
      dialog.close();
  });
}

const actions = {
  lookup: showLookup,
  reader: () => showLookup('reader'),
  new() {
    if ($('help').open) $('help').close();
    serial++;
    setDoc('untitled' + serial, make('Untitled' + (serial > 1 ? '-' + serial : '') + '.txt', ''));
    focusEditor();
    notify('Type BOOT to start');
  },
  restore() {
    setDoc(current, undefined, false);
  },
  close() {
    if ($('desktop').classList.contains('maximized')) actions.zoom();
    $('window').hidden = true;
    $('restore').hidden = false;
  },
  zoom() {
    const z = $('desktop').classList.toggle('maximized');
    const btn = document.querySelector('.zoom');
    btn.title = z ? 'Restore window' : 'Maximize window';
    btn.setAttribute('aria-label', btn.title);
    layout();
  },
  open() {
    $('textfile').click();
  },
  save() {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([editor.value], { type: 'text/plain;charset=utf-8' }));
    a.download = doc.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 3000);
  },
  defaults() {
    const key = current in original ? current : 'nested';
    setDoc(key);
    editor.value = original[key];
    edit();
    editor.scrollLeft = 0;
  },
  movie() {
    const calc = current === 'calc';
    const clip = calc ? 'Calculator.mp4' : 'FontComputer.mp4';
    const path = 'media/' + clip;
    if (video.getAttribute('src') !== path) {
      video.poster = calc ? 'media/Calculator.png' : 'media/cover.png';
      video.src = path;
      $('movie-title').textContent = clip;
      $('movie').querySelector('a[download]').href = path;
      $('movie').querySelector('.dialogbar span').textContent = calc ? '00:27' : '00:46';
    }
    openDialog('movie');
    if (video.ended) video.currentTime = 0;
    video.play().catch(() => {});
  },
  help() {
    openDialog('help');
  },
  dismiss() {
    document.querySelector('dialog[open]')?.close();
  },
  toggle() {
    setFont(font === 'fc' ? normal : 'fc');
    focusEditor();
  },
  font() {
    $('fontfile').click();
  },
  select() {
    actions.restore();
    focusEditor();
    editor.select();
  },
  clear() {
    editor.value = '';
    edit();
    actions.restore();
    focusEditor();
  },
  undo() {
    actions.restore();
    change(doc.past, doc.future);
  },
  redo() {
    actions.restore();
    change(doc.future, doc.past);
  },
  async copy() {
    try {
      await navigator.clipboard.writeText(editor.value);
      notify('Text copied');
    } catch {
      actions.select();
      if (document.execCommand('copy')) notify('Text copied');
      else notify('Copy the selected text.');
    }
  },
};

document.addEventListener('click', (e) => {
  const item = e.target.closest('[data-act]');
  const file = e.target.closest('[data-doc]');
  if (item || file || e.target.closest('a')) closeMenus();
  if (item) actions[item.dataset.act]();
  if (file) {
    if ($('help').open) $('help').close();
    setDoc(file.dataset.doc);
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeMenus();
  if (e.isComposing || document.querySelector('dialog[open]') || !(e.ctrlKey || e.metaKey)) return;
  const k = e.key.toLowerCase();
  if (k === 's' || k === 'z' || k === 'y') {
    e.preventDefault();
    closeMenus();
    actions[k === 's' ? 'save' : k === 'y' || e.shiftKey ? 'redo' : 'undo']();
  }
});
document.querySelector('#window .titlebar').addEventListener('dblclick', (e) => {
  if (!e.target.closest('button')) actions.zoom();
});
$('textfile').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  if (f.size > 8192) {
    alert('Choose a text file with up to 2,048 characters.');
    return;
  }
  try {
    const text = (await f.text()).replace(/\r\n?/g, '\n');
    if (text.length > 2048) {
      alert('Choose a text file with up to 2,048 characters.');
      return;
    }
    setDoc('open' + ++serial, make(f.name, text));
    setFont('mono');
  } catch {
    alert('Could not open the text file.');
  }
});
face.onchange = () => {
  if (face.value === 'custom') {
    face.value = font;
    actions.font();
    return;
  }
  setFont(face.value);
  focusEditor();
};
size.onchange = () => {
  layout();
  editor.scrollLeft = editor.scrollTop = 0;
  focusEditor();
};
$('fontfile').onchange = async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  try {
    const key = 'LocalFace' + ++localId;
    const custom = await new FontFace(key, await f.arrayBuffer()).load();
    document.fonts.add(custom);
    fonts[key] = key + ', sans-serif';
    face.add(new Option(f.name, key), face.options.length - 1);
    actions.restore();
    setFont(key);
  } catch {
    alert('Could not load the font. Choose a TTF, OTF, WOFF or WOFF2 file.');
  }
};

editor.addEventListener('input', edit);
editor.addEventListener('compositionend', () => {
  if (editor.value !== doc.text) edit();
});
editor.addEventListener('scroll', () => typeset.paint(editor), { passive: true });
editor.addEventListener('click', () => {
  // Clicking a computer-shaped cluster places the caret after it so
  // the next keystroke continues the command. Show Text edits it in place.
  if (
    font === 'fc' &&
    editor.selectionStart === editor.selectionEnd &&
    !editor.value.includes('\n')
  ) {
    const end = editor.value.length;
    editor.setSelectionRange(end, end);
  }
});
editor.addEventListener('select', () => {
  if (doc && editor.value === doc.text) remember();
});
editor.addEventListener('focus', update);
editor.addEventListener('blur', update);

const clock = () => {
  const now = new Date();
  $('time').textContent = now.toTimeString().slice(0, 5);
};
clock();
setInterval(clock, 15000);
new ResizeObserver(layout).observe(paper);
// Direct links open the same documents as the desktop icons and Help.

const requested = new URLSearchParams(location.search).get('doc');
setDoc(Object.hasOwn(original, requested) ? requested : 'nested');

async function start() {
  try {
    const mode = await typeset.load(original.nested);
    if (mode === 'compact') {
      for (const key of ['nested', 'curves', 'plot']) {
        const saved = docs.get(key);
        if (saved && saved.text === original[key]) {
          saved.text = original[key].replaceAll(' ', '');
          saved.start = saved.end = saved.text.length;
          if (doc === saved) {
            editor.value = saved.text;
            editor.setSelectionRange(saved.start, saved.end);
          }
        }
        original[key] = original[key].replaceAll(' ', '');
      }
      document
        .querySelectorAll('article code, #lookup-text')
        .forEach((c) => (c.textContent = c.textContent.replace('PLOT ', 'PLOT')));
    }
    usable = true;
    setFont('fc');
  } catch {
    $('font').options[0].disabled = true;
    $('toggle').hidden = true;
    $('message').textContent = 'Font unavailable';
    $('loading').hidden = true;
    $('hint').hidden = true;
    $('hint').textContent = 'FontComputer';
    const warning = document.createElement('p');
    warning.className = 'unsupported';
    warning.textContent =
      'This browser could not display FontComputer. Watch the demo or download the font and try it in a text editor.';
    paper.append(warning);
  }
  editor.classList.add('ready');
  $('loading').hidden = true;
  if (requested === 'lookup' || requested === 'reader') showLookup(requested);
}
start();
