'use strict';

// The editor always uses the original file. This experiment loads two
// private copies and asks the browser to typeset the very same string.
async function loadCopies() {
  const source = document.querySelector('link[as=font]').href;
  const [buffer, fixture] = await Promise.all([
    fetch(source).then((r) => r.arrayBuffer()),
    fetch('web/lookup.json?f5599ee2').then((r) => r.json()),
  ]);
  if (window.crypto.subtle) {
    const hash = await crypto.subtle.digest('SHA-256', buffer);
    const hex = Array.from(new Uint8Array(hash), (n) => n.toString(16).padStart(2, '0')).join('');
    if (hex !== fixture.sha256) throw Error('The font and experiment do not match.');
  }

  // tests/web.py exports the common setup from tests/split.py. The
  // additional entry is used only by the inner computer.
  const base = new DataView(buffer);
  for (const [position, ...words] of fixture.patches) {
    words.forEach((word, i) => base.setUint16(position + 2 * i, word));
  }

  // This Offset16 is the only difference between the two copies.
  const copies = await Promise.all(
    fixture.offsets.map(async (offset) => {
      const copy = buffer.slice(0);
      new DataView(copy).setUint16(fixture.position, offset);
      const face = await new FontFace('Lookup' + offset, copy).load();
      return { face, offset };
    }),
  );
  for (const { face } of copies) document.fonts.add(face);
  return copies;
}

let copiesPromise;

async function showLookup() {
  openDialog('lookup');
  const status = $('lookup-status');
  const canvas = $('lookup-preview');
  const options = $('lookup-options');
  if (options.childElementCount) return;
  status.textContent = 'Loading the two copies…';
  try {
    copiesPromise ??= loadCopies();
    const copies = await copiesPromise;
    if (options.childElementCount) return;
    const ctx = canvas.getContext('2d');
    const text = $('lookup-text').textContent;
    const em = typeset.em || 256;
    canvas.width = canvas.height = em * 3.5;

    function show(copy) {
      ctx.font = em + 'px ' + copy.face.family + ', monospace';
      ctx.textRendering = 'optimizeLegibility';
      ctx.fontKerning = 'normal';
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (Math.abs(ctx.measureText(text).width - canvas.width) > canvas.width * 0.012)
        throw Error('Incompatible shaper');
      ctx.fillText(text, 0, (em * 1760) / 512);
      for (const item of options.children) {
        item.setAttribute('aria-pressed', String(item.value === String(copy.offset)));
      }
    }
    // Check that the browser can shape each line before enabling the switch.
    for (const copy of copies) show(copy);
    for (const copy of copies) {
      const button = document.createElement('button');
      button.textContent = button.value = String(copy.offset);
      button.onclick = () => show(copy);
      options.append(button);
    }
    show(copies[0]);
    canvas.hidden = false;
    status.textContent = 'Switch the offset and watch the smaller screen.';
  } catch {
    copiesPromise = null;
    canvas.hidden = true;
    status.textContent = 'Could not load the experiment. Try reloading or see the test on GitHub.';
  }
}
