'use strict';
// Use one native shaping run per line. Never reuse the editable run that
// Blink may split at a caret, a text insertion, or an IME clause boundary.
// The TTF produces all artwork, digits, operators, answers and curves.
class FontLines {
  constructor(host) {
    this.host = host;
    this.em = 256;
    this.rows = new Map();
    this.context = document.createElement('canvas').getContext('2d');
  }
  configure(ctx) {
    ctx.font = this.em + 'px FontComputer, monospace';
    ctx.fontKerning = 'normal';
    ctx.textRendering = 'optimizeLegibility';
    ctx.direction = 'ltr';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = '#141418';
  }
  width(text) {
    return this.context.measureText(text).width;
  }
  draw(ctx, text, left = 0) {
    this.configure(ctx);
    // Font metrics: 512 units per em, ascent 1760, descent 32.
    ctx.fillText(text, -left, (this.em * 1760) / 512);
  }
  // The backdrop alone has the same advance as a complete calculation.
  // Check the caption, intermediate rows and answer separately, using two different
  // expressions. A probe is never used as the output for an input line.
  test(em, sample) {
    this.em = em;
    this.configure(this.context);
    const side = em * 3.5;
    const fits = (text) => Math.abs(this.width(text) - side) < side * 0.012;
    if (!fits('BOOT') || !fits('BOOT12*34=') || !fits(sample)) return false;
    const c = document.createElement('canvas');
    c.width = c.height = side;
    const ctx = c.getContext('2d', { willReadFrequently: true });
    const scale = em / 128;
    const patch = (x, y, w, h) => ctx.getImageData(x * scale, y * scale, w * scale, h * scale).data;
    const images = (text) => {
      ctx.clearRect(0, 0, side, side);
      this.draw(ctx, text);
      return [patch(106, 83, 125, 23), patch(224, 121, 140, 59), patch(215, 205, 145, 41)];
    };
    const a = images('BOOT(37+13)*20-1='),
      b = images('BOOT(37+14)*20-1=');
    return a.every((data, k) => {
      let changed = 0;
      for (let i = 0; i < data.length; i += 4) if (Math.abs(data[i] - b[k][i]) > 64) changed++;
      return changed > 10;
    });
  }
  async load(sample) {
    const fonts = await document.fonts.load('256px FontComputer', 'BOOT');
    if (!fonts.length) throw Error('Font not found');
    for (const em of [256, 128, 384]) {
      if (this.test(em, sample)) return;
    }
    // Some shapers split at spaces. Use the font's compact spelling
    // for the example documents on those systems.
    if (this.test(256, sample.replaceAll(' ', ''))) {
      this.compact = true;
      return 'compact';
    }
    // Retain native DOM shaping where canvas text shaping is unavailable.
    const probe = document.createElement('span');
    probe.className = 'font-run';
    probe.style.cssText = 'position:fixed;left:-50000px;top:0;font-size:256px';
    document.body.append(probe);
    try {
      for (const text of ['BOOT', 'BOOT12*34=', sample]) {
        probe.textContent = text;
        if (Math.abs(probe.getBoundingClientRect().width - 896) > 10)
          throw Error('Incompatible shaper');
      }
      this.dom = true;
    } finally {
      probe.remove();
    }
  }
  reset() {
    this.rows.clear();
    this.host.replaceChildren();
    this.host.hidden = true;
  }
  set(text, px, top, pad, center) {
    // Full-width ASCII often appears while an IME is composing. The
    // normalization is display-only. Copy, save and Show Text use the source.
    this.lines = text
      .replace(/[！-～]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0))
      .replace(/　/g, ' ')
      .split('\n')
      .map((line) => {
        // Some browsers need the full selector and compact PLOT spelling.
        // Both forms are part of the TTF. Preserve the user's source text.
        if (!line.startsWith('BOOT')) return line;
        const full = line.replace(';@F:', ';@FontComputer:');
        const compact = full.replaceAll('BOOTPLOT ', 'BOOTPLOT');
        if (this.compact) return compact;
        // A second space can split a line even when one plot worked.
        // Retry the compact spelling only if it restores a single desktop.
        if (full !== compact && full.includes(':BOOTPLOT')) {
          const fits = (value) => Math.abs(this.width(value) / this.em - 3.5) < 0.04;
          if (!fits(full) && fits(compact)) return compact;
        }
        return full;
      });
    this.px = px;
    this.top = top;
    this.pad = pad;
    this.center = center;
    this.host.hidden = false;
    const first = this.lines[0];
    return first ? (this.width(first) * px) / this.em : 0;
  }
  paint(editor) {
    if (this.host.hidden) return;
    const w = editor.clientWidth,
      h = editor.clientHeight;
    const lineHeight = this.px * 3.5;
    const y = this.top - editor.scrollTop;
    const first = Math.max(0, Math.floor(-y / lineHeight));
    const end = Math.min(this.lines.length, Math.ceil((h - y) / lineHeight));
    for (const [i, row] of this.rows) {
      if (i < first || i >= end || row.text !== this.lines[i]) {
        row.node.remove();
        this.rows.delete(i);
      }
    }
    const scale = this.px / this.em;
    for (let i = first; i < end; i++) {
      const text = this.lines[i];
      if (!text) continue;
      let row = this.rows.get(i);
      const width = row?.width ?? this.width(text);
      const left = this.center ? Math.max(this.pad, (w - width * scale) / 2) : this.pad;
      const x = left - editor.scrollLeft;
      // Only allocate a viewport-sized slice for very long plain text.
      const offset = this.dom ? 0 : Math.max(0, Math.floor(-x / scale) - 2);
      const bitmapWidth = Math.max(
        1,
        Math.min(8192, Math.ceil(Math.min(width - offset, w / scale) + 4)),
      );
      if (!row || row.offset !== offset || row.bitmapWidth !== bitmapWidth) {
        const node = document.createElement(this.dom ? 'span' : 'canvas');
        node.className = 'font-run';
        if (this.dom) {
          node.style.fontSize = this.em + 'px';
          node.textContent = text;
        } else {
          node.width = bitmapWidth;
          node.height = this.em * 3.5;
          this.draw(node.getContext('2d'), text, offset);
        }
        if (row) row.node.replaceWith(node);
        else this.host.append(node);
        row = { node, text, width, offset, bitmapWidth };
        this.rows.set(i, row);
      }
      // The B, O and T outlines use a light cabinet color. Increase
      // contrast for the short text visible against white paper.
      row.node.style.filter = text.length < 4 ? 'brightness(.23)' : '';
      row.node.style.transform =
        'translate(' +
        (x + offset * scale) +
        'px,' +
        (y + i * lineHeight) +
        'px) scale(' +
        scale +
        ')';
    }
  }
}
