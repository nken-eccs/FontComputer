'use strict';

// Each entry in web/lookup.json is measured by tests/web.py against this TTF.
// Only temporary copies change. The editor continues using the original font.
const experiments = {
  dispatch: {
    heading: 'What starts the second computer?',
    description: 'A rule in the font calls itself to start the inner computer. Its decoder supplies a key. Follow the highlighted row to see where the font reads that key.',
    text: 'BOOT3+4=;@FontComputer:BOOT3+4=',
    buttons: ['Original', 'Move', 'Edit', 'Restore'],
    captions: [
      'Both calculators show 7. Choose Move to put a copy of the decoder at a new address.',
      'The font now reads the copy. Both answers stay the same. Choose Edit to change one word there.',
      'The new key leaves BOOT3+4= as letters. Choose Restore to point back to the original rule.',
      'The edited copy still holds 5261. Restoring just the pointer brings back the inner computer.',
    ],
  },
  reader: {
    heading: 'Can a rule read itself?',
    description: 'A list called Coverage tells the font which glyphs this rule accepts. The same bytes also serve as the glyphs it returns. Switch addresses to read two neighboring words.',
    text: 'BOOTPLOT SIN(X);@FontComputer:BOOT3+4=',
    label: 'Word address',
    captions: [
      'The rule reads its own format number, 2. The letters remain visible.',
      'The rule reads its own range count, 1. The letters become a computer.',
    ],
  },
  lookup: {
    heading: 'Where does the font find a rule?',
    description: 'The font follows a byte offset to find the rule it needs. Change that offset to send the inner computer to a different rule.',
    text: 'BOOTPLOT SIN(X);@FontComputer:BOOT3+4=',
    label: 'Byte offset',
    captions: [
      'The original rule adds 1 to a glyph ID. The inner computer starts.',
      'The other rule adds 2. The same letters now stay on the screen.',
    ],
  },
};

function checkFont(matches) {
  if (!matches) throw Error('Stale font');
}

// Match tests/dispatch.py, including both sfnt checksum fields.
// All sums are modulo 2^32. The last table is padded to a word boundary.
function updateChecksums(bytes) {
  const view = new DataView(bytes);
  function record(tag) {
    for (let i = 0; i < view.getUint16(4); i++) {
      const start = 12 + 16 * i;
      if (view.getUint32(start) === tag) return start;
    }
    throw Error('Stale font');
  }
  function sum(start, length) {
    let total = 0;
    for (let i = start; i < start + length; i += 4) {
      total = (total + view.getUint32(i)) >>> 0;
    }
    return total;
  }
  const gsub = record(0x47535542);
  const adjustment = view.getUint32(record(0x68656164) + 8) + 8;
  view.setUint32(gsub + 4, sum(view.getUint32(gsub + 8), view.getUint32(gsub + 12)));
  view.setUint32(adjustment, 0);
  view.setUint32(adjustment, 0xb1b0afba - sum(0, bytes.byteLength));
}

function dispatchStates(font, test) {
  const { positions, offsets, length, field, entry, values } = test;
  const [start, target] = positions;
  const source = new DataView(font);
  checkFont(source.getUint16(entry) === offsets[0]);
  checkFont(source.getUint16(start + field) === values[0]);
  checkFont(!new Uint8Array(font, target, length).some(Boolean));

  return experiments.dispatch.buttons.map((label, i) => {
    const bytes = i ? font.slice(0) : font;
    const view = new DataView(bytes);
    if (i > 0) {
      new Uint8Array(bytes).copyWithin(target, start, start + length);
      view.setUint16(entry, offsets[1]);
      if (i >= 2) view.setUint16(target + field, values[1]);
      if (i === 3) view.setUint16(entry, offsets[0]);
      updateChecksums(bytes);
    }
    // Read the values for the diagram back from the bytes sent to FontFace.
    const active = offsets.indexOf(view.getUint16(entry));
    const keys = positions.map((position) => view.getUint16(position + field));
    return { bytes, label, active, keys, original: i === 0 };
  });
}

function wordStates(font, test) {
  const field = new DataView(font).getUint16(test.position);
  checkFont(test.values.includes(field));
  return test.values.map((value) => {
    const original = value === field;
    const bytes = original ? font : font.slice(0);
    if (!original) new DataView(bytes).setUint16(test.position, value);
    return { bytes, label: String(value), original };
  });
}

async function loadCopies(mode) {
  const url = document.querySelector('link[as=font]').href;
  const [font, fixture] = await Promise.all([
    fetch(url).then((r) => r.arrayBuffer()),
    fetch('web/lookup.json?73539777').then((r) => r.json()),
  ]);
  if (window.crypto.subtle) {
    const hash = await crypto.subtle.digest('SHA-256', font);
    const hex = Array.from(new Uint8Array(hash), (n) => n.toString(16).padStart(2, '0')).join('');
    checkFont(hex === fixture.sha256);
  }
  const test = fixture[mode];
  const states = mode === 'dispatch' ? dispatchStates(font, test) : wordStates(font, test);
  return { states, test };
}

let runNumber = 0;
let temporaryFaces = [];

function releaseCopies() {
  runNumber++;
  for (const face of temporaryFaces) document.fonts.delete(face);
  temporaryFaces = [];
}

document.getElementById('lookup').addEventListener('close', releaseCopies);
for (const button of document.querySelectorAll('[data-experiment]')) {
  button.onclick = () => showLookup(button.dataset.experiment);
}

function showPaths(state, test) {
  $('lookup-label').textContent = 'Lookup ' + test.lookup;
  document.querySelectorAll('#paths .route').forEach((row, i) => {
    row.classList.toggle('active', i === state.active);
    row.setAttribute('aria-current', String(i === state.active));
    row.children[1].textContent = state.keys[i] ? '+' + test.offsets[i] : '—';
    row.children[2].textContent = state.keys[i] || '—';
  });
  $('paths').hidden = false;
}

async function showLookup(mode) {
  if (!$('lookup').open) openDialog('lookup');
  releaseCopies();
  const run = runNumber;
  const experiment = experiments[mode];
  const dispatch = mode === 'dispatch';
  const status = $('lookup-status');
  const canvas = $('lookup-preview');
  const options = $('lookup-options');
  const loading = $('proof-loading');
  const text = typeset.compact ? experiment.text.replace('PLOT ', 'PLOT') : experiment.text;

  for (const button of document.querySelectorAll('[data-experiment]')) {
    button.setAttribute('aria-pressed', String(button.dataset.experiment === mode));
  }
  $('lookup-heading').textContent = experiment.heading;
  $('lookup-text').textContent = text;
  $('lookup-description').textContent = experiment.description;
  $('paths').hidden = canvas.hidden = true;
  options.replaceChildren();
  $('field-label').hidden = true;
  status.textContent = '';
  loading.textContent = 'Loading the font…';
  loading.hidden = false;
  try {
    const { states, test } = await loadCopies(mode);
    if (run !== runNumber) return;
    for (const [index, state] of states.entries()) {
      const face = await new FontFace('Experiment' + run + 'State' + index, state.bytes).load();
      if (run !== runNumber) return;
      document.fonts.add(face);
      temporaryFaces.push(face);
      state.face = face;
      delete state.bytes;
    }
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    const em = typeset.em || 256;
    canvas.width = canvas.height = em * 3.5;

    // Shape the identical source in the selected font. Every glyph on
    // both screens, including the literal text, comes from this one call.
    function draw(index) {
      ctx.font = em + 'px ' + states[index].face.family + ', monospace';
      ctx.textRendering = 'optimizeLegibility';
      ctx.fontKerning = 'normal';
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (Math.abs(ctx.measureText(text).width - canvas.width) > canvas.width * 0.012)
        throw Error('Incompatible shaper');
      ctx.fillText(text, 0, (em * 1760) / 512);
    }

    function select(index) {
      draw(index);
      if (dispatch) showPaths(states[index], test);
      status.textContent = experiment.captions[index];
      [...options.children].forEach((item, i) => {
        item.setAttribute('aria-pressed', String(i === index));
      });
    }

    // Same advances alone do not establish that the inner window rendered.
    const pixels = () => ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    draw(0);
    const baseline = pixels();
    for (let i = 1; i < states.length; i++) {
      draw(i);
      const changed = pixels().some((v, j) => v !== baseline[j]);
      if (changed !== (!dispatch || i === 2)) throw Error('Unexpected rendering');
    }
    options.setAttribute('aria-label', experiment.label || 'Decoder experiment');
    if (!dispatch) {
      const label = $('field-label');
      label.textContent = 'Lookup ' + test.lookup + ' uses this ' + experiment.label.toLowerCase();
      label.hidden = false;
    }
    states.forEach(({ label }, i) => {
      const button = document.createElement('button');
      button.textContent = label;
      button.onclick = () => select(i);
      options.append(button);
    });
    select(states.findIndex((state) => state.original));
    canvas.hidden = false;
    loading.hidden = true;
  } catch (error) {
    if (run !== runNumber) return;
    releaseCopies();
    const messages = {
      'Unexpected rendering': 'This browser could not reproduce the change in the inner window.',
      'Incompatible shaper': 'This browser split the line into separate runs.',
      'Stale font': 'The font and experiment do not match. Please reload.',
      'SyntaxError': 'This browser could not load the modified fonts.',
    };
    loading.textContent = messages[error.message] || messages[error.name] ||
      'Could not load the experiment. Please reload the page.';
  }
}
