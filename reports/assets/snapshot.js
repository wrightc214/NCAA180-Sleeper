/* snapshot.js -- "Save image" for any part of any page (CW, 2026-11-07: every collapsible section
 * gets an image button; part of the site design from here on).
 *
 *   NCAASnap.save({html, name, footer, title, stamp, whatif, width, scale})   -> PNG via share sheet (phones) or download
 *     scale:  pixel ratio of the image (default 2; the bracket's full-size image offers 1.5 for iPhone canvas limits)
 *     stamp:  {state: 'live'|'pregame'|'final'|'projection', time: Date, note}  -> label on top of the image
 *     whatif: ['Wyoming beats Boise State', ...]                                 -> WHAT-IF banner
 *   Labeling rule (CW, 2026-11-07, site-wide): anything reacting to a live situation carries a
 *   timestamp and an "Unofficial" declaration; what-if images carry a clear WHAT-IF banner.
 *   NCAASnap.button(label)                       -> a small save-image <button> for a section header
 *
 * The HTML is drawn in a hidden 400px-wide frame (save({width}) widens it for wide tables) that carries the page's styles and <html>/<body>
 * classes, so every image uses the phone layout whatever the device. html2canvas 1.4.1 (MIT, vendored
 * in assets/vendor) draws it at 2x. Colors written as color()/oklch()/lab()/color-mix() -- what Safari
 * reports in dark mode -- are converted to rgba first (html2canvas can't read them).
 */
(() => {
  const here = new URL('.', document.currentScript ? document.currentScript.src : location.href);
  const LIB = new URL('vendor/html2canvas-1.4.1.min.js', here).href;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

  function plainColors(w, root) {
    const cv = w.document.createElement('canvas'); cv.width = cv.height = 1;
    const cx = cv.getContext('2d', {willReadFrequently: true});
    const rgb = v => {
      cx.clearRect(0, 0, 1, 1); cx.fillStyle = '#000'; cx.fillStyle = v; cx.fillRect(0, 0, 1, 1);
      const d = cx.getImageData(0, 0, 1, 1).data; return `rgba(${d[0]},${d[1]},${d[2]},${+(d[3] / 255).toFixed(3)})`;
    };
    const FN = /(?:color|oklch|oklab|lab|lch|color-mix)\((?:[^()]|\([^()]*\))*\)/g, BAD = /(?:color|oklch|oklab|lab|lch|color-mix)\(/;
    const props = ['color', 'background-color', 'border-top-color', 'border-right-color', 'border-bottom-color', 'border-left-color',
      'outline-color', 'text-decoration-color', 'column-rule-color', 'caret-color', 'fill', 'stroke', 'background-image', 'box-shadow', 'text-shadow'];
    for (const el of [root, ...root.querySelectorAll('*')]) {
      const cs = w.getComputedStyle(el);
      for (const p of props) { const v = cs.getPropertyValue(p); if (v && BAD.test(v)) el.style.setProperty(p, v.replace(FN, rgb), 'important'); }
    }
  }

  const ET = t => t.toLocaleString('en-US', {timeZone: 'America/New_York', weekday: 'short', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit'}) + ' ET';
  function labels(stamp, whatif) {
    let out = '';
    if (whatif && whatif.length)
      out += `<div class="snap-lab wi"><b>WHAT-IF</b> · not real results · ${esc(whatif.join(' · '))}</div>`;
    if (stamp) {
      const when = stamp.time ? ` · as of ${esc(ET(stamp.time))}` : '';
      const head = {live: 'LIVE · UNOFFICIAL', pregame: 'PREGAME PROJECTION · UNOFFICIAL',
        final: 'FINAL · UNOFFICIAL until stat corrections', projection: 'PROJECTION · UNOFFICIAL'}[stamp.state] || 'UNOFFICIAL';
      out += `<div class="snap-lab ${esc(stamp.state || '')}"><b>${head}</b>${when}${stamp.note ? ` · ${esc(stamp.note)}` : ''}</div>`;
    }
    return out;
  }

  // html2canvas walks the DOM, including the contents of a native disclosure
  // that the browser did not lay out. Snapshot only the disclosure as seen.
  function prepareDetails(w, root) {
    for (const details of root.querySelectorAll('details')) {
      const summary = details.querySelector(':scope > summary');
      if (!details.open) {
        for (const child of [...details.childNodes]) if (child !== summary) child.remove();
      }
      if (summary && w.getComputedStyle(summary).display === 'list-item') {
        // Drawing a native summary as a list item can produce numbered markers.
        const marker = w.document.createElement('span');
        marker.setAttribute('aria-hidden', 'true');
        marker.textContent = details.open ? '▾ ' : '▸ ';
        summary.style.display = 'block';
        summary.prepend(marker);
      }
    }
  }

  async function renderParts(html, footer, top = '', width = 400, scale = 2, split = true) {
    const css = [...document.querySelectorAll('style,link[rel="stylesheet"]')].map(n => n.outerHTML).join('');
    const de = document.documentElement;
    const doc = `<!doctype html><html class="${esc(de.className)}"${de.dataset.theme ? ` data-theme="${esc(de.dataset.theme)}"` : ''}><head>` +
      `<meta charset="utf-8"><meta name="viewport" content="width=${width}"><base href="${esc(location.href)}">${css}` +
      `<script src="${esc(LIB)}"><\/script><style>body{margin:0;background:var(--bg,#fff)}.snapwrap{padding:12px 12px 6px;max-width:none}` +
      `.snap-foot{margin:10px 0 0;font:600 11px var(--sans,sans-serif);color:var(--mute,#667);text-align:center}` +
      `.snap-btn,.fold-bar{display:none!important}` +
      `.snap-lab{margin:0 0 8px;padding:6px 9px;border-radius:6px;font:600 11px var(--sans,sans-serif);letter-spacing:.02em;` +
      `background:#fff4d6;color:#5c4400;border:1px solid #e0b84a}.snap-lab b{font-weight:800}` +
      `.snap-lab.live b{color:#b42318}.snap-lab.wi{background:#4a1d96;color:#fff;border-color:#4a1d96;font-size:12px}</style></head>` +
      `<body class="${esc(document.body.className)}"><div class="wrap snapwrap" id="snap">${top}${html}` +
      `<p class="snap-foot">${esc(footer)}</p></div></body></html>`;
    const f = document.createElement('iframe');
    f.setAttribute('aria-hidden', 'true'); f.tabIndex = -1;
    f.style.cssText = `position:fixed;left:-10000px;top:0;width:${width}px;height:4000px;border:0;visibility:hidden`;
    document.body.append(f);
    try {
      await new Promise((ok, bad) => { f.onload = ok; f.onerror = bad; f.srcdoc = doc; });
      const w = f.contentWindow;
      for (let i = 0; i < 50 && !w.html2canvas; i++) await new Promise(r => setTimeout(r, 100));
      if (!w.html2canvas) throw new Error('image library did not load');
      await w.document.fonts.ready;
      for (const im of w.document.images) if (im.loading === 'lazy') im.loading = 'eager';  // offscreen frame: lazy never loads
      await Promise.all([...w.document.images].map(im => im.complete ? 0 : new Promise(r => { im.onload = im.onerror = r; })));
      const el = w.document.getElementById('snap');
      prepareDetails(w, el);
      plainColors(w, w.document.documentElement);
      // dimmed team rows (bracket + game cards): html2canvas can't draw CSS filter (assets/bracket.js)
      if (window.NCAABracket?.forImage) await window.NCAABracket.forImage(el);
      // Tall captures go out in parts, cut between games/rows (5.40): phones cap canvas size and
      // memory, and an over-size canvas fails (often silently) instead of saving.
      const H = Math.ceil(el.scrollHeight), W = Math.ceil(el.scrollWidth) || width;
      f.style.height = `${H + 200}px`;
      const top0 = el.getBoundingClientRect().top + w.scrollY;
      const bg = w.getComputedStyle(w.document.body).backgroundColor, blobs = [];
      for (const [y0, y1] of split ? slices(el, H, Math.max(400, Math.floor(MAX_AREA / (W * scale * scale)))) : [[0, H]]) {
        const canvas = await w.html2canvas(el, {scale, windowWidth: width, windowHeight: H + 200, useCORS: true, logging: false,
          backgroundColor: bg, y: top0 + y0, height: y1 - y0, width: W});
        const blob = await new Promise(r => canvas.toBlob(r, 'image/png'));
        canvas.width = canvas.height = 0;  // free the canvas memory before the next part (iOS)
        blobs.push(blob);
      }
      return blobs;
    } finally { f.remove(); }
  }

  // One image, never split (playoff_cards.py and other callers that want a single PNG).
  const render = (html, footer, top, width, scale) => renderParts(html, footer, top, width, scale, false).then(b => b[0]);

  // Canvas budget per image (px) for save({split: true}) (long page sections). iPhone Safari's hard
  // cap is ~16.7M px; half leaves headroom for the section's images. Posters sized to the cap on
  // purpose (bracket exports) don't pass split and stay one image.
  const MAX_AREA = 8e6, TIMEOUT_MS = 30000;
  // [start, end] offsets (CSS px) no taller than maxH, cut at the top of a game/row/heading where possible.
  function slices(el, H, maxH) {
    if (H <= maxH) return [[0, H]];
    const base = el.getBoundingClientRect().top;
    const cuts = [...new Set([...el.querySelectorAll('.gm, h3, .row, .bk-g, .bk-card, tr, .card, .conference, .feat-card, .mm')]
      .map(n => Math.floor(n.getBoundingClientRect().top - base)).filter(y => y > 0 && y < H))].sort((a, b) => a - b);
    const out = [];
    let y0 = 0;
    while (H - y0 > maxH) {
      const fit = cuts.filter(c => c > y0 + maxH * 0.4 && c <= y0 + maxH);
      const y1 = fit.length ? fit[fit.length - 1] : y0 + maxH;
      out.push([y0, y1]); y0 = y1;
    }
    out.push([y0, H]);
    return out;
  }

  async function save({html, name, footer, title, stamp, whatif, width, scale, split = false}) {
    let timer;
    const blobs = await Promise.race([
      renderParts(html, footer ?? `${location.host}${location.pathname.replace(/[^/]*$/, '')}`, labels(stamp, whatif), width || 400, scale || 2, split),
      new Promise((_, bad) => { timer = setTimeout(() => bad(new Error(`timed out after ${TIMEOUT_MS / 1000} s; this section may be too large for this device`)), TIMEOUT_MS); }),
    ]).finally(() => clearTimeout(timer));
    if (!blobs.length || blobs.some(b => !b || !b.size)) throw new Error('Image is too large; narrow the view or save a smaller section');
    const base = `${name || 'ncaa180'}`.replace(/[^\w .-]+/g, '').replace(/\s+/g, '-');
    const files = blobs.map((b, i) => new File([b], blobs.length > 1 ? `${base}-${i + 1}of${blobs.length}.png` : `${base}.png`, {type: 'image/png'}));
    if (typeof navigator.share === 'function' && navigator.canShare?.({files}) &&
        typeof HTMLDialogElement !== 'undefined' && HTMLDialogElement.prototype.showModal) {
      return new Promise((resolve, reject) => {
        const dialog = document.createElement('dialog');
        dialog.setAttribute('aria-label', 'Image ready');
        dialog.style.cssText = 'max-width:90vw;padding:20px;border:1px solid var(--line,#888);border-radius:12px;background:var(--panel,#fff);color:var(--ink,#111)';
        const msg = document.createElement('p'); msg.textContent = files.length > 1 ? `${files.length} images ready (saved in parts). Tap Share image to continue.` : 'Image ready. Tap Share image to continue.';
        const share = document.createElement('button'); share.type = 'button'; share.textContent = 'Share image';
        const download = document.createElement('button'); download.type = 'button'; download.textContent = 'Download PNG';
        const cancel = document.createElement('button'); cancel.type = 'button'; cancel.textContent = 'Cancel';
        const cleanup = () => { if (dialog.open) dialog.close(); dialog.remove(); };
        const finish = () => { cleanup(); resolve(); };
        const fail = err => { cleanup(); reject(err); };
        share.addEventListener('click', async () => {
          share.disabled = true;
          try {
            await navigator.share({files, title: title || name});
            finish();
          } catch (err) {
            share.disabled = false;
            if (err?.name !== 'AbortError') {
              msg.textContent = 'Sharing failed. Try again or download the PNG.';
              console.error(err);
            }
          }
        });
        download.addEventListener('click', () => {
          try { files.forEach(downloadFile); finish(); }
          catch (err) { fail(err); }
        });
        cancel.addEventListener('click', finish);
        dialog.addEventListener('click', e => e.stopPropagation());
        dialog.addEventListener('cancel', e => { e.preventDefault(); finish(); });
        dialog.append(msg, share, download, cancel);
        document.body.append(dialog);
        try { dialog.showModal(); }
        catch (err) { fail(err); }
      });
    }
    files.forEach(downloadFile);
  }

  function downloadFile(file) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(file); a.download = file.name; document.body.append(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  function button(label) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'snap-btn'; b.title = 'Save image'; b.setAttribute('aria-label', `Save image: ${label}`);
    b.innerHTML = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M12 3a1 1 0 0 1 1 1v9.6l3.3-3.3a1 1 0 1 1 1.4 1.4l-5 5a1 1 0 0 1-1.4 0l-5-5a1 1 0 1 1 1.4-1.4l3.3 3.3V4a1 1 0 0 1 1-1zM5 19h14a1 1 0 1 1 0 2H5a1 1 0 1 1 0-2z"/></svg>';
    return b;
  }

  window.NCAASnap = {save, render, button, plainColors, labels};
})();
