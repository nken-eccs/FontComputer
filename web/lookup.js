'use strict';

// The editor keeps the original TTF. The browser compares the same
// line in that font and in a copy with one word changed.
async function loadCopies(mode) {
  const source = document.querySelector('link[as=font]').href;
  const [buffer, fixture] = await Promise.all([
    fetch(source).then((r) => r.arrayBuffer()),
    fetch('web/lookup.json?ae622365').then((r) => r.json()),
  ]);
  if (window.crypto.subtle) {
    const hash = await crypto.subtle.digest('SHA-256', buffer);
    const hex = Array.from(new Uint8Array(hash), (n) => n.toString(16).padStart(2, '0')).join('');
    if (hex !== fixture.sha256) throw Error('The font and experiment do not match.');
  }

  const test = fixture[mode];
  const original = new DataView(buffer).getUint16(test.position);
  if (!test.values.includes(original)) throw Error('The font and experiment do not match.');

  // This 16-bit field is the only difference within a pair.
  const copies = await Promise.all(
    test.values.map(async (value) => {
      const copy = value === original ? buffer : buffer.slice(0);
      if (value !== original) new DataView(copy).setUint16(test.position, value);
      const face = await new FontFace('Experiment' + mode + value, copy).load();
      return { face, value, original: value === original };
    }),
  );
  return { copies, lookup: test.lookup };
}

const experiments = {
  lookup: {
    label: (number) => 'LookupList[' + number + ']',
    description: 'The inner computer follows this byte offset to find a rule. Switch the offset to change which rule it runs.',
    captions: ['The rule adds 1 to a glyph ID.', 'The rule adds 2 to the same glyph ID.'],
  },
  reader: {
    label: (number) => 'Lookup ' + number,
    description: 'The font reads its own list of matching glyphs, called Coverage. Move one word along that list and watch the inner window.',
    captions: ['The reader finds its own Coverage format (2).', 'The reader finds its own range count (1).'],
  },
};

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

async function showLookup(mode = 'lookup') {
  if (!$('lookup').open) openDialog('lookup');
  releaseCopies();
  const run = runNumber;
  const experiment = experiments[mode];
  const status = $('lookup-status');
  const canvas = $('lookup-preview');
  const options = $('lookup-options');
  for (const button of document.querySelectorAll('[data-experiment]')) {
    button.setAttribute('aria-pressed', String(button.dataset.experiment === mode));
  }
  $('lookup-description').textContent = experiment.description;
  $('lookup-label').textContent = '';
  options.setAttribute('aria-label', mode === 'lookup' ? 'Byte offset' : 'Word address');
  options.replaceChildren();
  canvas.hidden = true;
  status.textContent = 'Loading the font…';
  try {
    const { copies, lookup } = await loadCopies(mode);
    if (run !== runNumber) return;
    for (const { face } of copies) {
      document.fonts.add(face);
      temporaryFaces.push(face);
    }
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    const text = $('lookup-text').textContent;
    const em = typeset.em || 256;
    canvas.width = canvas.height = em * 3.5;

    function show(index) {
      ctx.font = em + 'px ' + copies[index].face.family + ', monospace';
      ctx.textRendering = 'optimizeLegibility';
      ctx.fontKerning = 'normal';
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (Math.abs(ctx.measureText(text).width - canvas.width) > canvas.width * 0.012)
        throw Error('Incompatible shaper');
      ctx.fillText(text, 0, (em * 1760) / 512);
      const label = copies[index].original ? 'Original font. ' : 'One word changed. ';
      status.textContent = label + experiment.captions[index];
      [...options.children].forEach((item, i) => {
        item.setAttribute('aria-pressed', String(i === index));
      });
    }

    // Identical advances can mask a failure to render the inner window.
    show(1);
    const pixels = () => ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    const second = pixels();
    show(0);
    if (!pixels().some((v, i) => v !== second[i])) throw Error('No visible change');

    $('lookup-label').textContent = experiment.label(lookup);
    copies.forEach(({ value }, i) => {
      const button = document.createElement('button');
      button.textContent = String(value);
      button.setAttribute('aria-pressed', String(copies[i].original));
      button.onclick = () => show(i);
      options.append(button);
    });
    show(copies.findIndex((item) => item.original));
    canvas.hidden = false;
  } catch (error) {
    if (run !== runNumber) return;
    releaseCopies();
    const messages = {
      'No visible change': 'The two fonts look identical in this browser.',
      'Incompatible shaper': 'This browser split the line into separate runs.',
      'The font and experiment do not match.': 'The font and experiment do not match. Please reload.',
      'SyntaxError': 'This browser could not load the modified fonts.',
    };
    status.textContent = messages[error.message] || messages[error.name] ||
      'Could not load the experiment. Please reload the page.';
  }
}
