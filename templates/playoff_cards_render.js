/* Shared browser renderer for the two annual playoff card templates. */
(function (global) {
  "use strict";
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
  const img = (src, alt, cls="") => src ? `<img class="${cls}" src="${esc(src)}" alt="${esc(alt || "")}">` : "";
  const frame = `<div class="frame"></div>`;
  const header = (logo, status, city="") => `<header class="header">${img(logo,"","badge")}<div><div class="status">${esc(status)}</div>${city ? `<div class="city">${esc(city)}</div>` : ""}</div></header>`;
  const dotSlot = (side, cls="") => `<span class="slot ${cls}" style="opacity:${side && side.dim ? .36 : 1}">${side && side.logo ? img(side.logo,side.team || "Team logo") : '<i class="dot"></i>'}</span>`;
  const logoSlot = (side, dim=false) => side && side.logo ? `<span class="logo-slot" style="opacity:${dim || side.dim ? .36 : 1}">${img(side.logo,side.team || "Team logo")}</span>` : `<span class="mini-dot"></span>`;
  const fmtScore = value => value === "" || value == null ? "" : (Number.isFinite(Number(value)) ? Number(value).toFixed(Number(value)%1 ? 1 : 0) : String(value));
  function row(side) {
    if (!side) return `<div class="team empty"><span class="team-logo"><i class="dot"></i></span><div class="team-copy"><div class="team-heading"><span class="seed"></span><span class="name"></span></div><div class="meta"></div></div></div>`;
    const meta = `${side.handle ? "@"+side.handle : "@—"} · ${side.record || "—"}`;
    return `<div class="team${side.dim ? " loser" : ""}" style="--bg:${esc(side.background || "#1d1517")};--ink:${esc(side.text || "#f4efe4")}">
      <span class="team-logo">${img(side.logo,side.team,"team-logo-img")}</span>
      <span class="team-copy"><span class="team-heading"><span class="seed">${side.seed ? "#"+esc(side.seed) : ""}</span>
      <span class="name">${esc(side.team)}</span><span class="score">${side.points !== "" ? esc(fmtScore(side.points)) : ""}</span></span>
      <span class="meta">${esc(meta)}</span></span></div>`;
  }
  function wire(svg, d, cls="") { svg.insertAdjacentHTML("beforeend", `<path class="wire ${cls}" d="${d}"></path>`); }
  function fitNames(root) {
    root.querySelectorAll(".team .name").forEach(el => {
      let size = parseFloat(getComputedStyle(el).fontSize) || 30;
      const min = el.closest(".road-team-rows") ? 12 : 15;
      while (size > min && el.scrollWidth > el.clientWidth + 1) {
        size -= 1;
        el.style.fontSize = size + "px";
      }
    });
  }
  function matchupCard(game, i) {
    return `<section class="matchup" style="top:${285+i*250}px">${(game && game.sides || []).map(row).join("")}</section>`;
  }
  function sweet16Node(game, y) {
    const inputs = game && game.inputs || [];
    return `<div class="sweet16-node" style="top:${y-66}px"><div class="participants">${inputs.map(x=>logoSlot(x)).join("")}</div></div>`;
  }
  function renderQuadCard(data) {
    const q = data.active_quad;
    const first = (q.first || []).map(matchupCard).join("");
    const s16a = q.sweet16 && q.sweet16[0], s16b = q.sweet16 && q.sweet16[1];
    const root = document.getElementById("poster");
    root.innerHTML = `${frame}${header(q.badge,data.status)}<svg class="wires" viewBox="0 0 1080 1350" aria-hidden="true"></svg>${first}
      ${sweet16Node(s16a,497)}${sweet16Node(s16b,997)}<div class="bowl-target">${img(q.bowl_logo,q.bowl || "Quad bowl") || '<i class="dot"></i>'}</div>`;
    const svg = root.querySelector("svg");
    const centers = [372,622,872,1122];
    [[0,1,497],[2,3,997]].forEach(([a,b,y])=>{
      wire(svg,`M588 ${centers[a]} H630 V${y} H678`);
      wire(svg,`M588 ${centers[b]} H630 V${y} H678`);
    });
    wire(svg,"M770 497 H822 V747"); wire(svg,"M770 997 H822 V747");
    fitNames(root);
  }
  function quadNode(q, i, week) {
    const top = 275 + i*250;
    const quadLogo = q.bowl_logo || q.mark;
    if (week >= 15 && week < 16) {
      const teams = (q.final && q.final.sides || []).map(row).join("");
      return `<section class="quad-node" style="top:${top}px">${img(quadLogo,q.bowl || q.name+" Bowl","quad-mark")}
        <div class="qrows">${teams}</div></section>`;
    }
    const game = q.final || {};
    if (week < 15) {
      return `<section class="single" style="top:${top}px">${img(quadLogo,q.bowl || q.name+" Bowl","quad-mark")}
        <div class="single-label">${esc(q.name || q.bowl || "Quad")} Quad Final</div></section>`;
    }
    const sides = game.sides || [];
    return `<section class="single" style="top:${top}px">${img(quadLogo,q.bowl || q.name+" Bowl","quad-mark")}
      <div class="qrows">${sides.map(row).join("")}</div></section>`;
  }
  function semiNode(semi, i, week) {
    const y = i === 0 ? 386 : 886;
    const game = semi.game || {};
    const inputs = game.inputs || [];
    const hasTeams = inputs.some(Boolean);
    const participants = week >= 16 && hasTeams
      ? `<div class="road-team-rows">${inputs.map(row).join("")}</div>`
      : week <= 15 ? ""
      : `<div class="participants">${inputs.map((x,j)=>dotSlot(x,game.sides && game.sides[j] && game.sides[j].outcome === "Loss" ? "loser" : "")).join("")}</div>`;
    return `<section class="semi${week <= 15 ? " logo-only" : ""}" style="top:${y}px">${img(semi.logo,semi.bowl,"bowl")}
      ${participants}</section>`;
  }
  function renderRoadCard(data) {
    const root = document.getElementById("poster");
    const quadCards = data.quads.map((q,i)=>quadNode(q,i,data.week)).join("");
    const semiCards = data.semis.map((semi,i)=>semiNode(semi,i,data.week)).join("");
    const final = data.championship || {};
    const finalInputs = final.inputs || [];
    const finalists = data.week >= 16 && finalInputs.some(Boolean)
      ? `<div class="road-team-rows">${finalInputs.map(row).join("")}</div>`
      : data.week <= 15 ? ""
      : `<div class="finalists">${finalInputs.map(x=>dotSlot(x)).join("")}</div>`;
    const title = `<section class="title-node${data.week <= 15 ? " logo-only" : ""}" style="top:585px">${img(data.quad_logo,"National Championship logo","title-logo")}
       ${finalists}</section>`;
    root.innerHTML = `${frame}${header(data.quad_logo,data.status,data.city)}<svg class="wires" viewBox="0 0 1080 1350" aria-hidden="true"></svg>${quadCards}${semiCards}${title}`;
    const svg = root.querySelector("svg");
    const qy = [364,614,864,1114];
    wire(svg,`M525 ${qy[0]} H545 V488 H575`); wire(svg,`M525 ${qy[1]} H545 V488 H575`);
    wire(svg,`M525 ${qy[2]} H545 V928 H575`); wire(svg,`M525 ${qy[3]} H545 V928 H575`);
    wire(svg,"M827 489 H838 V700 H846"); wire(svg,"M827 989 H838 V700 H846");
    fitNames(root);
  }

  function fieldMark(obj, cls, label) {
    return `<div class="field-mark ${cls}">${img(obj && obj.logo,label,"field-round-logo")}<span>${esc(label)}</span></div>`;
  }
  function fieldTeam(side) {
    const meta = [side.handle ? "@" + side.handle : "@—", side.record || "—", side.conference || "—"].join(" · ");
    return `<div class="field-team" style="--bg:${esc(side.background || "#1d1517")};--ink:${esc(side.text || "#f4efe4")}" title="${esc(side.team)}">
      <span class="field-seed">${esc(side.seed)}</span>${img(side.logo,side.team || "Team logo","field-logo")}
      <span class="field-team-copy"><span class="field-team-name">${esc(side.team)}</span><span class="field-team-meta">${esc(meta)}</span></span></div>`;
  }
  function fieldQuad(q, x, y) {
    const games = (q.first || []).map(g => `<div class="field-game" data-game="${esc(g.id)}">${(g.sides || []).map(fieldTeam).join("")}</div>`).join("");
    return `<section class="field-quad" data-quad="${esc(q.name)}" style="left:${x}px;top:${y}px">${img(q.badge,q.name+" Quad","field-badge")}<div class="field-games">${games}</div></section>`;
  }
  function fieldQuadBowl(q, i, y) {
    const x = i === 0 ? 462 : 548;
    return `<div class="field-mark field-quad-bowl" data-bowl="${esc(q.bowl)}" style="left:${x}px;top:${y}px">${img(q.bowl_logo,q.bowl,"field-round-logo")}</div>`;
  }
  function fieldSemi(semi, i) {
    return fieldMark(semi, `field-semi field-semi-${i}`, semi.bowl);
  }
  function fieldBracket(svg, x, y, direction) {
    const edge = direction > 0 ? x + 390 : x;
    const r2 = edge + direction * 16;
    const finalX = edge + direction * 28;
    const out = edge + direction * 40;
    const centers = [y + 133, y + 237, y + 341, y + 445];
    const mids = [(centers[0] + centers[1]) / 2, (centers[2] + centers[3]) / 2];
    const output = (direction > 0 ? 462 : 618);
    [[0,1],[2,3]].forEach(([a,b], index) => {
      const mid = mids[index];
      wire(svg,`M${edge} ${centers[a]} H${r2} V${mid} H${finalX}`);
      wire(svg,`M${edge} ${centers[b]} H${r2} V${mid}`);
    });
    const finalY = (mids[0] + mids[1]) / 2;
    wire(svg,`M${finalX} ${mids[0]} H${out} V${finalY} H${output}`);
    wire(svg,`M${finalX} ${mids[1]} H${out} V${finalY}`);
  }
  function renderFieldCard(data) {
    const root = document.getElementById("poster");
    const quadByName = new Map(data.quads.map(q => [q.name, q]));
    const bands = data.semis.map((semi, i) => {
      const y = i === 0 ? 190 : 800;
      const pair = (semi.quads || []).map(name => quadByName.get(name)).filter(Boolean);
      const fallback = pair.length ? pair : (i === 0 ? data.quads.slice(0, 2) : data.quads.slice(2, 4));
      const left = fieldQuad(fallback[0], 32, y);
      const right = fieldQuad(fallback[1], 658, y);
      const names = fallback.map(q => q.name + " Quad").join(" + ");
      const titleTop = i === 0 ? 142 : 758;
      return `<div class="semi-band-title" style="top:${titleTop}px">${esc(names)} <span>→</span> ${esc(semi.bowl)}</div>${left}${right}
        ${fieldQuadBowl(fallback[0],0,y+254)}${fieldQuadBowl(fallback[1],1,y+254)}`;
    }).join("");
    const semis = data.semis.map(fieldSemi).join("");
    const title = fieldMark({logo:data.quad_logo},"field-championship","National Championship");
    root.innerHTML = `${frame}<header class="field-header">${img(data.quad_logo,"National Championship","field-nc-logo")}<div><div class="field-headline">PLAYOFF FIELD</div><div class="status">${esc(data.year)} · 32 Teams</div></div></header><svg class="wires field-wires" viewBox="0 0 1080 1350" aria-hidden="true"><defs><marker id="gold-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#c28c19"></path></marker></defs></svg>${bands}${semis}${title}`;
    const svg = root.querySelector("svg");
    fieldBracket(svg,32,190,1); fieldBracket(svg,658,190,-1);
    fieldBracket(svg,32,800,1); fieldBracket(svg,658,800,-1);
    // Quad winners feed their configured semifinal bowl; the semifinals feed the title game.
    wire(svg,"M497 514 V520 H540 V530","field-flow");
    wire(svg,"M583 514 V520 H540 V530","field-flow");
    wire(svg,"M497 1054 V950 H540 V880","field-flow");
    wire(svg,"M583 1054 V950 H540 V880","field-flow");
    wire(svg,"M540 610 V640","field-flow");
    wire(svg,"M540 790 V730","field-flow");
  }
  function renderTitleCard(data) {
    const root = document.getElementById("poster");
    const game = data.championship || {};
    const titleStatus = `${data.year} · National Championship · Week 17`;
    const sides = game.final ? (game.sides || []) : (game.inputs && game.inputs.some(Boolean) ? game.inputs : game.sides || []);
    const teams = sides.map((side,i) => side ? `<section class="title-team${side.dim ? " loser" : ""}" style="--bg:${esc(side.background || "#1d1517")};--ink:${esc(side.text || "#f4efe4")}" data-seed="${esc(side.seed)}">${img(side.logo,side.team,"title-team-logo")}<div class="title-copy"><div class="title-seed">SEED ${esc(side.seed)}</div><div class="title-name">${esc(side.team)}</div><div class="title-meta">${esc(side.handle ? "@"+side.handle : "@—")} · ${esc(side.record || "—")}</div></div><div class="title-score">${game.final ? esc(fmtScore(side.points)) : ""}</div></section>` : "").join("");
    root.innerHTML = `${frame}<svg class="wires" viewBox="0 0 1080 1350" aria-hidden="true"></svg><header class="title-header">${img(data.quad_logo,"National Championship","title-badge")}<div class="title-status"><div class="status">${esc(titleStatus)}</div><div class="city">${esc(data.city)}</div></div></header><div class="title-matchup">${teams}</div><div class="title-vs">VS</div>`;
  }
  global.renderQuadCard = renderQuadCard;
  global.renderRoadCard = renderRoadCard;
  global.renderFieldCard = renderFieldCard;
  global.renderTitleCard = renderTitleCard;
})(window);
