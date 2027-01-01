'use strict';

// Text shapers work on glyph runs. A caret or a partial update inside
// an editable DOM node can split the run, so let the textarea own the
// caret and pass each complete line to the browser's native text API.
const FontComputer = (() => {
  const url = 'FontComputer.ttf.gz?d5c2844e';
  const family = 'FontComputer';
  const heights = [256, 128, 384];
  let em = heights[0];
  let bytes;

  function check(condition) {
    if (!condition) throw new Error('Unexpected font data');
  }

  // Read the current font's directory instead of storing a duplicate
  // program. Positions are big-endian byte offsets in a copy of the TTF.
  function experiment(source, state) {
    const buffer = source.slice(0);
    const data = new DataView(buffer);
    const word = i => data.getUint16(i);
    const long = i => data.getUint32(i);
    const record = tag => {
      for (let i = 0; i < word(4); ++i) {
        const offset = 12 + i * 16;
        if (long(offset) === tag) return offset;
      }
      throw new Error('Missing font table');
    };
    const gsub = record(0x47535542);
    const base = long(gsub + 8);
    const list = base + word(base + 8);

    function body(index, kind) {
      const header = list + word(list + 2 + 2 * index);
      const wrapper = header + word(header + 6);
      check(word(header) === 7 && word(wrapper) === 1 && word(wrapper + 2) === kind);
      return wrapper + long(wrapper + 4);
    }

    const boot = body(20, 5);
    check(word(boot) === 3 && word(boot + 2) === 5 && word(boot + 4) === 3);
    const call = boot + 6 + 2 * word(boot + 2) + 4 * 2 + 2;
    const multiply = body(668, 1);
    const coverage = multiply + word(multiply + 2);
    const first = word(coverage + 4);
    check(word(multiply) === 2 && word(coverage) === 2 && first === 38000);
    const product = glyph => multiply + 6 + 2 * (glyph - first);
    const entry = product(56763);
    check(word(call) === 20 && word(entry) === 10062 && word(product(56863)) === 10068);

    let description;
    if (state === 'call') {
      data.setUint16(call, 365);
      description = 'Lookup 20 · GSUB byte ' + (call - base) + ' · target 20 → ' + word(call);
    } else if (state === 'product') {
      data.setUint16(entry, word(product(56863)));
      description = 'Lookup 668 · GSUB byte ' + (entry - base) + ' · glyph 10062 → ' + word(entry);
    } else {
      throw new Error('Unknown experiment');
    }

    // The GSUB record and the sfnt-wide adjustment must agree with the
    // changed bytes. Arithmetic here concerns only file checksums.
    function checksum(start, length) {
      let total = 0;
      for (let i = start; i < start + length; i += 4) total = (total + long(i)) >>> 0;
      return total;
    }
    const adjustment = long(record(0x68656164) + 8) + 8;
    data.setUint32(gsub + 4, checksum(base, long(gsub + 12)));
    data.setUint32(adjustment, 0);
    data.setUint32(adjustment, 0xb1b0afba - checksum(0, buffer.byteLength));
    return { buffer, description };
  }

  function configure(ctx, face) {
    ctx.font = em + 'px ' + face + ', monospace';
    ctx.fontKerning = 'normal';
    ctx.textRendering = 'optimizeLegibility';
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = '#191913';
  }

  function draw(canvas, text, face = family) {
    const ctx = canvas.getContext('2d');
    configure(ctx, face);
    const width = Math.ceil(ctx.measureText(text).width);
    const side = em * 3.5;
    // Clamp the backing store when a long line is ordinary, unshaped text.
    canvas.width = Math.max(1, Math.min(8192, width));
    canvas.height = side;
    configure(ctx, face);
    ctx.fillText(text, 0, em * 1760 / 512);
    canvas.style.width = Math.min(100, 100 * width / side) + '%';
    canvas.style.filter = text.length < 4 ? 'brightness(.24)' : '';
    canvas.setAttribute('aria-label', text + ' in ' + face);
    return Math.abs(width - side) <= side * 0.012;
  }

  // A background alone is insufficient. Check that a change to the input
  // changes actual pixels in the calculator's result before enabling it.
  function supported() {
    const probe = document.createElement('canvas');
    const ctx = probe.getContext('2d', { willReadFrequently: true });
    const result = () => {
      const scale = em / 128;
      return ctx.getImageData(215 * scale, 205 * scale, 145 * scale, 41 * scale).data;
    };
    if (!draw(probe, 'BOOT') || !draw(probe, 'BOOT(37+13)*20-1=')) return false;
    const before = result();
    if (!draw(probe, 'BOOT(37+14)*20-1=')) return false;
    const after = result();
    let changes = 0;
    for (let i = 0; i < before.length; i += 4) {
      if (Math.abs(before[i] - after[i]) > 64) changes++;
    }
    return changes > 10;
  }

  async function decode(source) {
    if (new DataView(source).getUint16(0) === 0x1f8b) {
      const stream = new Blob([source]).stream().pipeThrough(new DecompressionStream('gzip'));
      source = await new Response(stream).arrayBuffer();
    }
    check(source.byteLength === 13363112);
    if (typeof crypto !== 'undefined' && crypto.subtle) {
      const hash = await crypto.subtle.digest('SHA-256', source);
      const hex = Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, '0')).join('');
      check(hex === 'd5c2844e26c6175eb42e629d0cab22c47d2f938882dd8f2d931900a53a3f310e');
    }
    return source;
  }

  async function load(buffer) {
    let source = buffer;
    if (!source && location.protocol === 'file:') {
      source = 'url("FontComputer.ttf")';
    } else if (!source) {
      const response = await fetch(url);
      if (!response.ok) throw new Error('Font download failed');
      source = await response.arrayBuffer();
    }
    if (source instanceof ArrayBuffer) {
      source = await decode(source);
      bytes = source;
      const link = document.querySelector('a.download');
      link.href = URL.createObjectURL(new Blob([bytes], { type: 'font/ttf' }));
      link.download = 'FontComputer.ttf';
    }
    const face = await new FontFace(family, source).load();
    document.fonts.add(face);

    for (const size of heights) {
      em = size;
      if (supported()) return;
    }
    document.fonts.delete(face);
    throw new Error('Incompatible text shaper');
  }

  async function variant(state) {
    if (state === 'original') {
      return { face: family, description: 'Original font · Lookup 20 calls lookup 20.' };
    }
    const { buffer, description } = experiment(bytes, state);
    const face = await new FontFace('FC' + state, buffer).load();
    document.fonts.add(face);
    return { face: face.family, description };
  }

  return { load, draw, variant, experiment, decode, hasBytes: () => !!bytes };
})();

// Node runs the same byte operations in tests/web.py without a DOM.
if (typeof module !== "undefined" && module.exports) module.exports = FontComputer;
