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
    const meta = [`${side.handle ? "@"+side.handle : "@—"}`, side.record || "—", side.conference || ""]
      .filter(Boolean).join(" · ");
    return `<div class="team${side.dim ? " loser" : ""}" style="--bg:${esc(side.background || "#1d1517")};--ink:${esc(side.text || "#f4efe4")}">
      <span class="team-logo">${img(side.logo,side.team,"team-logo-img")}</span>
      <span class="team-copy"><span class="team-heading"><span class="seed">${side.seed ? "#"+esc(side.seed) : ""}</span>
      <span class="name">${esc(side.team)}</span><span class="score">${side.points !== "" ? esc(fmtScore(side.points)) : ""}</span></span>
      <span class="meta">${esc(meta)}</span></span></div>`;
  }
  function fieldRow(side) {
    if (!side) return `<div class="field-team-line"><span class="field-seed"></span><div class="team field-team-plaque"><span class="team-logo"><i class="dot"></i></span><span class="team-copy"><span class="name"></span><span class="meta"></span></span></div></div>`;
    const meta = [`${side.handle ? "@"+side.handle : "@—"}`, side.record || "—", side.conference || ""]
      .filter(Boolean).join(" · ");
    return `<div class="field-team-line"><span class="field-seed">#${esc(side.seed)}</span>
      <div class="team field-team-plaque${side.dim ? " loser" : ""}" style="--bg:${esc(side.background || "#1d1517")};--ink:${esc(side.text || "#f4efe4")}">
        <span class="team-logo">${img(side.logo,side.team,"team-logo-img")}</span>
        <span class="team-copy"><span class="name">${esc(side.team)}</span><span class="meta">${esc(meta)}</span></span>
      </div></div>`;
  }
  function wire(svg, d) { svg.insertAdjacentHTML("beforeend", `<path class="wire" d="${d}"></path>`); }
  function fitNames(root) {
    root.querySelectorAll(".team .name").forEach(el => {
      let size = parseFloat(getComputedStyle(el).fontSize) || 30;
      const min = 15;
      while (size > min && el.scrollWidth > el.clientWidth + 1) {
        size -= 1;
        el.style.fontSize = size + "px";
      }
    });
  }
  function fitFieldMetadata(root) {
    root.querySelectorAll(".field-team-plaque .meta").forEach(el => {
      let size = parseFloat(getComputedStyle(el).fontSize) || 13.5;
      while (size > 11.5 && el.scrollWidth > el.clientWidth + 1) {
        size = Math.max(11.5, size - .25);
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
      return `<section class="quad-node" style="top:${top}px">${img(quadLogo,q.bowl || q.name+" Bowl","quad-mark")}<div class="qrows">${teams}</div></section>`;
    }
    const game = q.final || {};
    const winner = game.winner;
    const parts = week >= 16 ? (game.inputs || []).map(x=>logoSlot(x)).join("") : "";
    return `<section class="single" style="top:${top}px">${img(quadLogo,q.bowl || q.name+" Bowl","quad-mark")}<div class="participants">${parts}</div>${dotSlot(winner)}</section>`;
  }
  function semiNode(semi, i) {
    const y = i === 0 ? 386 : 886;
    const game = semi.game || {};
    const inputs = game.inputs || [];
    return `<section class="semi" style="top:${y}px">${img(semi.logo,semi.bowl,"bowl")}
      <div class="participants">${inputs.map((x,j)=>dotSlot(x,game.sides && game.sides[j] && game.sides[j].outcome === "Loss" ? "loser" : "")).join("")}</div></section>`;
  }
  function renderRoadCard(data) {
    const root = document.getElementById("poster");
    const quadCards = data.quads.map((q,i)=>quadNode(q,i,data.week)).join("");
    const semiCards = data.semis.map(semiNode).join("");
    const final = data.championship || {};
    const finalInputs = final.inputs || [];
    const title = `<section class="title-node" style="top:585px">${img(data.quad_logo,"National Championship logo","title-logo")}
       <div class="finalists">${finalInputs.map(x=>dotSlot(x)).join("")}</div></section>`;
    root.innerHTML = `${frame}${header(data.quad_logo,data.status,data.city)}<svg class="wires" viewBox="0 0 1080 1350" aria-hidden="true"></svg>${quadCards}${semiCards}${title}`;
    const svg = root.querySelector("svg");
    const qy = [364,614,864,1114];
    wire(svg,`M525 ${qy[0]} H545 V488 H575`); wire(svg,`M525 ${qy[1]} H545 V488 H575`);
    wire(svg,`M525 ${qy[2]} H545 V928 H575`); wire(svg,`M525 ${qy[3]} H545 V928 H575`);
    wire(svg,"M827 489 H838 V700 H846"); wire(svg,"M827 989 H838 V700 H846");
    fitNames(root);
  }
  function renderFieldCard(data) {
    const root = document.getElementById("poster");
    const positions = [
      {left:32, top:158}, {left:658, top:158},
      {left:32, top:755}, {left:658, top:755}
    ];
    const quads = data.quads.map((q, i) => {
      const p = positions[i];
      const games = (q.first || []).map((game, j) =>
        `<section class="field-matchup" style="top:${j*105}px">${(game.sides || []).map(fieldRow).join("")}</section>`
      ).join("");
      return `<section class="field-quad" data-quad="${esc(q.name)}" style="left:${p.left}px;top:${p.top}px">
        ${img(q.badge || q.mark, q.name + " Quad", "field-quad-mark")}<div class="field-games">${games}</div></section>`;
    }).join("");
    const semis = (data.semis || []).map((semi, i) => {
      const top = i === 0 ? 387 : 985;
      const pair = (semi.quads || []).map(name => name.replace(/ Bowl$/i, "")).join(" + ");
      return `<section class="field-semi" data-quads="${esc(pair)}" style="top:${top}px">
        ${img(semi.logo, semi.bowl, "field-bowl-logo")}</section>`;
    }).join("");
    root.innerHTML = `${frame}<header class="field-header">
      ${img(data.quad_logo, "NCAA 180 National Championship", "field-brand")}
      <div><div class="field-title">PLAYOFF FIELD</div><div class="field-subtitle">${esc(data.year)} · 32 Teams</div></div>
      </header><svg class="field-wires" viewBox="0 0 1080 1350" aria-hidden="true">
        <defs><marker id="field-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#c28c19"></path></marker></defs>
        <path class="field-wire" d="M422 459 H463" marker-end="url(#field-arrow)"></path>
        <path class="field-wire" d="M658 459 H617" marker-end="url(#field-arrow)"></path>
        <path class="field-wire" d="M422 1057 H463" marker-end="url(#field-arrow)"></path>
        <path class="field-wire" d="M658 1057 H617" marker-end="url(#field-arrow)"></path>
        <path class="field-wire" d="M540 532 V655" marker-end="url(#field-arrow)"></path>
        <path class="field-wire" d="M540 985 V861" marker-end="url(#field-arrow)"></path>
      </svg>${quads}${semis}
      <section class="field-championship">${img(data.quad_logo, "National Championship", "field-championship-logo")}</section>`;
    fitNames(root);
    fitFieldMetadata(root);
  }
  global.renderQuadCard = renderQuadCard;
  global.renderRoadCard = renderRoadCard;
  global.renderFieldCard = renderFieldCard;
})(window);
