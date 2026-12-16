/* line-chart.js -- shared SVG line chart (Team page convention, task 5.20.7), also used by the
 * Conference page (5.29.8). series: [{name, values (null = gap), cls: 's1'|'s2'|'s3'|'s4', dots?}].
 * Series differ by colour AND pattern (dash + marker shape), never colour alone.
 * Exposes window.NCAALineChart = {lineChart, wireCharts, marker}. CSS: team_pages.CHART_CSS.
 */
(function () {
  'use strict';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const fmt = v => (v == null || !Number.isFinite(+v)) ? '—' : Math.round(+v).toLocaleString('en-US');
  const footer = cells => '<tfoot><tr>'+cells.map(v=>'<td>'+v+'</td>').join('')+'</tr></tfoot>';
  let CHART_ID = 0;
  function marker(s,x,y,r=3) {
    const c = 'series-marker '+s.cls;
    if(s.cls==='s2') return `<rect class="${c}" x="${x-r}" y="${y-r}" width="${2*r}" height="${2*r}"/>`;
    if(s.cls==='s3') return `<polygon class="${c}" points="${x},${y-r} ${x-r},${y+r} ${x+r},${y+r}"/>`;
    if(s.cls==='s4') return `<polygon class="${c}" points="${x},${y-r} ${x-r},${y} ${x},${y+r} ${x+r},${y}"/>`;
    return `<circle class="${c}" cx="${x}" cy="${y}" r="${r}"/>`;
  }
  function lineChart({x, series, invert = false, yMin, yMax, fmtY = fmt, title, height = 220, note = '', totals = null, width = (window.innerWidth < 560 ? 360 : 520)}) {
    const id = 'tmc' + (++CHART_ID);
    const W = width, H = height, M = {l: 48, r: 58, t: 14, b: 26};
    const all = series.flatMap(s => s.values).filter(v => v != null && Number.isFinite(v));
    if (!all.length) return '';
    let lo = yMin ?? Math.min(...all), hi = yMax ?? Math.max(...all);
    if (lo === hi) { lo -= 1; hi += 1; }
    const pad = (hi - lo) * 0.06; if (yMin == null) lo -= pad; if (yMax == null) hi += pad;
    const X = i => M.l + (x.length === 1 ? (W - M.l - M.r) / 2 : i * (W - M.l - M.r) / (x.length - 1));
    const Y = v => invert ? M.t + (v - lo) / (hi - lo) * (H - M.t - M.b) : H - M.b - (v - lo) / (hi - lo) * (H - M.t - M.b);
    const ticks = 4, grid = [];
    for (let k = 0; k <= ticks; k++) {
      const v = lo + (hi - lo) * k / ticks;
      grid.push(`<line x1="${M.l}" x2="${W - M.r}" y1="${Y(v)}" y2="${Y(v)}" class="g"/><text x="${M.l - 6}" y="${Y(v) + 4}" class="yl">${esc(fmtY(v))}</text>`);
    }
    const every = Math.ceil(x.length / (W < 400 ? 5 : 10));
    const xl = x.map((l, i) => ((i % every === 0 && x.length - 1 - i >= every) || i === x.length - 1) ? `<text x="${X(i)}" y="${H - 6}" class="xl">${esc(l)}</text>` : '').join('');
    const placed = [];  // end labels: keep at least 13px apart
    const labelY = y => { let v = y; while (placed.some(p => Math.abs(p - v) < 13)) v += 13; placed.push(v); return v; };
    const paths = series.map(s => {
      let d = '', pen = false;
      s.values.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? 'L' : 'M'}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; });
      const dots = s.values.map((v, i) => v == null ? '' : marker(s,X(i),Y(v),s.dots ? 4.5 : 3)).join('');
      const li = s.values.map((v, i) => v == null ? -1 : i).filter(i => i >= 0).pop();
      const end = li >= 0 && !s.dots ? `<text x="${X(li) + 8}" y="${labelY(Y(s.values[li]) + 4)}" class="el">${esc(s.short || s.name)}</text>` : '';
      return (s.dots ? '' : `<path d="${d}" class="series-line ${s.cls}"/>`) + dots + end;
    }).join('');
    const legend = series.length > 1 ? `<div class="tm-legend">${series.map(s => `<span><svg viewBox="0 0 30 14" aria-hidden="true">${s.dots ? '' : `<path class="series-line ${s.cls}" d="M0 7H30"/>`}${marker(s,15,7,4)}</svg>${esc(s.name)}</span>`).join('')}</div>` : '';
    const rows = x.map((l, i) => `<tr><td>${esc(l)}</td>${series.map(s => `<td>${s.values[i] == null ? '—' : esc(fmtY(s.values[i]))}</td>`).join('')}</tr>`).join('');
    return `<figure class="tm-chart" id="${id}" data-x='${esc(JSON.stringify(x))}'>` +
      (title ? `<figcaption>${esc(title)}</figcaption>` : '') + legend +
      `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title || 'chart')}">${grid.join('')}${xl}${paths}` +
      `<line class="cross" y1="${M.t}" y2="${H - M.b}" x1="0" x2="0" visibility="hidden"/>` +
      `<rect class="hit" x="${M.l - 10}" y="0" width="${W - M.l - M.r + 20}" height="${H}" data-l="${M.l}" data-r="${M.r}" data-w="${W}" data-n="${x.length}"/></svg>` +
      `<div class="tm-tip" hidden></div>` +
      `<details class="tm-tbl"><summary>Table</summary><table><thead><tr><th></th>${series.map(s => `<th>${esc(s.name)}</th>`).join('')}</tr></thead><tbody>${rows}</tbody>${totals ? footer(['Total',...totals.map(v=>v==null?'—':esc(fmtY(v)))]) : ''}</table></details>` +
      (note ? `<p class="note">${note}</p>` : '') + `</figure>`;
  }
  // One delegated handler: hover/tap a chart -> crosshair + tooltip from its own table.
  function wireCharts(root) {
    root.querySelectorAll('.tm-chart').forEach(fig => {
      const hit = fig.querySelector('.hit'), svg = hit && hit.ownerSVGElement, tip = fig.querySelector('.tm-tip'), cross = fig.querySelector('.cross');
      if (!hit) return;
      const n = +hit.dataset.n, l = +hit.dataset.l, r = +hit.dataset.r, w = +hit.dataset.w;
      const heads = [...fig.querySelectorAll('.tm-tbl th')].slice(1).map(t => t.textContent);
      const rows = [...fig.querySelectorAll('.tm-tbl tbody tr')].map(tr => [...tr.children].map(td => td.textContent));
      const show = e => {
        const b = svg.getBoundingClientRect();
        const sx = (e.clientX - b.left) * w / b.width;
        const i = Math.max(0, Math.min(n - 1, Math.round(n === 1 ? 0 : (sx - l) / ((w - l - r) / (n - 1)))));
        const cx = l + (n === 1 ? (w - l - r) / 2 : i * (w - l - r) / (n - 1));
        cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.setAttribute('visibility', 'visible');
        tip.innerHTML = `<b>${esc(rows[i][0])}</b>` + heads.map((h, k) => `<span>${esc(h)}: ${esc(rows[i][k + 1])}</span>`).join('');
        tip.hidden = false;
        const px = cx / w * b.width;
        tip.style.left = Math.min(Math.max(px - tip.offsetWidth / 2, 0), b.width - tip.offsetWidth) + 'px';
      };
      hit.addEventListener('pointermove', show);
      hit.addEventListener('pointerdown', show);
      hit.addEventListener('pointerleave', () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); });
    });
  }

  window.NCAALineChart = {lineChart, wireCharts, marker};
})();
