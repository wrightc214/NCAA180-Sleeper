"use strict";

(() => {
  const get = id => document.getElementById(id);
  const digits = new Intl.NumberFormat("en", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const signed = new Intl.NumberFormat("en", {signDisplay: "exceptZero", minimumFractionDigits: 2, maximumFractionDigits: 2});
  const pct = new Intl.NumberFormat("en", {style: "percent", maximumFractionDigits: 2});
  const fixed = value => value == null ? "—" : digits.format(value);
  const change = value => value == null ? "—" : signed.format(value);
  const direction = value => value > 0 ? "cup-positive" : value < 0 ? "cup-negative" : "";

  function element(tag, content, className) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (content instanceof Node) el.append(content);
    else if (content != null) el.textContent = content;
    return el;
  }

  function optionList(select, values, selected) {
    select.replaceChildren(...values.map(value => new Option(value, value)));
    if (values.includes(selected)) select.value = selected;
  }

  function fillTable(id, rows, headers = []) {
    get(id).tBodies[0].replaceChildren(...rows.map(row => {
      const tr = element("tr");
      row.forEach(([value, css], index) => {
        const header = headers.includes(index);
        const td = element(header ? "th" : "td", value, css);
        if (header) td.scope = "row";
        tr.append(td);
      });
      return tr;
    }));
  }

  function team(name, logos) {
    const badge = element("span", null, "cup-team");
    if (logos[name]) {
      const img = element("img");
      img.src = logos[name];
      img.alt = "";
      badge.append(img);
    }
    badge.append(name);
    return badge;
  }

  function grade(letter) {
    if (!letter) return "—";
    const badge = element("span", letter, "cup-grade");
    badge.dataset.band = letter[0];
    return badge;
  }

  function cup(data) {
    const years = Object.keys(data.annual).reverse();
    const seasons = get("cup-season");
    const conferences = get("cup-detail-choice");
    const status = get("cup-status");
    optionList(seasons, years, new URLSearchParams(location.search).get("season"));

    function showDetails() {
      const row = data.annual[seasons.value].rows.find(entry => entry.conference === conferences.value);
      const detail = get("cup-detail");
      const items = [
        ...Object.entries(data.points).map(([key, label]) => [label, fixed(row.points[key])]),
        ["All-play win percentage", row.all_play == null ? "—" : pct.format(row.all_play)],
        ["All-play points", row.all_play == null ? "—" : change(row.ap_points), direction(row.ap_points)],
        ["Total Cup points", fixed(row.total), "cup-total"],
        ["Annual coefficient", fixed(row.coefficient), "cup-total"],
      ];
      detail.replaceChildren(...items.flatMap(([label, value, css]) => [
        element("dt", label, css), element("dd", value, css),
      ]));
    }

    function showSeason() {
      const season = data.annual[seasons.value];
      if (!season) return;
      const {rows, provisional, ap_weeks: weeks} = season;
      status.replaceChildren();
      if (provisional) status.append(element("span", "Provisional", "cup-provisional"));
      const year = Number(seasons.value);
      if (year <= data.rules.postseason_only_through) {
        status.append("Postseason results only.");
      } else if (year < data.rules.all_play.first_season) {
        status.append("All-play scoring is disabled for this season.");
      } else {
        status.append(weeks + " of " + data.rules.regular_weeks + " all-play weeks scored.");
      }
      if (season.unresolved) status.append(" Some postseason fixtures have unresolved team records.");
      fillTable("cup-current", rows.map(row => [
        [row.rank], [team(row.conference, data.logos)],
        [row.all_play == null ? "—" : change(row.ap_points), "n " + direction(row.ap_points)],
        [fixed(row.total), "n"], [fixed(row.coefficient), "n"],
      ]), [1]);
      const previous = conferences.value;
      optionList(conferences, rows.map(row => row.conference).sort(), previous || rows[0]?.conference);
      if (rows.length) showDetails();
    }

    const crowns = years.filter(year => !data.annual[year].provisional && data.annual[year].rows.length);
    get("cup-history").replaceChildren(...crowns.map(year => {
      const entry = element("li");
      const button = element("button", year);
      button.type = "button";
      button.setAttribute("aria-label", "Show " + year + " Cup standings");
      button.addEventListener("click", () => {
        seasons.value = year;
        showSeason();
        seasons.focus();
      });
      const winners = data.annual[year].rows.filter(row => row.rank === 1);
      // Each winner gets the engraved Cup trophy; trophy.js fills these once its config has loaded.
      const trophies = element("span", null, "cup-trophies");
      winners.forEach(row => { const slot = element("span", null, "cup-trophy"); slot.dataset.year = year; slot.dataset.conference = row.conference; trophies.append(slot); });
      const text = element("span", null, "cup-winner-text");
      text.append(button, ...winners.map(row => team(row.conference, data.logos)));
      entry.append(trophies, text);
      return entry;
    }));
    if (!crowns.length) get("cup-history").append(element("li", "No completed seasons."));
    if (window.NCAATrophy) NCAATrophy.load("../").then(() => {
      get("cup-history").querySelectorAll(".cup-trophy").forEach(slot => {
        try {
          slot.innerHTML = NCAATrophy.html({EventType: "ConferenceCup", Event: "Conference Cup", Season: slot.dataset.year,
            Team: slot.dataset.conference}, null, null, null, {width: 84, prefix: "../"});
        } catch (_) { slot.remove(); }
      });
    }).catch(() => {});
    if (!years.length) status.textContent = "No Cup seasons are available.";
    seasons.addEventListener("change", showSeason);
    conferences.addEventListener("change", showDetails);
    showSeason();
  }

  function prestige(data) {
    const years = Object.keys(data.prestige).reverse();
    const latest = years[0];
    const status = get("cup-status");
    if (!latest) {
      status.textContent = "Prestige will be available after the first completed postseason.";
      return;
    }
    status.append("Through the " + latest + " postseason. Change compares coefficients with the previous snapshot.");
    const pending = Object.keys(data.annual).filter(year => Number(year) > Number(latest));
    if (pending.length) status.append(" " + pending.join(", ") + " Cup results remain provisional.");
    const current = data.prestige[latest];
    fillTable("prestige-current", current.map(row => [
      [row.rank], [team(row.conference, data.logos)], [grade(row.grade), "n"],
      [row.previous_grade ?? "—", "n"], [fixed(row.coefficient), "n"], [change(row.change), "n " + direction(row.change)],
    ]), [1]);
    const select = get("prestige-choice");
    const names = [...new Set(Object.values(data.prestige).flatMap(rows => rows.map(row => row.conference)))].sort();
    optionList(select, names, current[0].conference);
    function showTrend() {
      fillTable("prestige-history", years.map(year => {
        const row = data.prestige[year].find(entry => entry.conference === select.value);
        return [[year], [fixed(row?.coefficient), "n"], [grade(row?.grade), "n"], [row?.rank ?? "—", "n"]];
      }), [0]);
    }
    select.addEventListener("change", showTrend);
    showTrend();
  }

  function explain(data, view) {
    const box = get("cup-rules");
    const rules = data.rules;
    if (view === "cup") {
      const ap = rules.all_play;
      const points = element("ul");
      for (const [name, label] of Object.entries(data.points)) {
        const item = element("li", label + " ");
        item.append(element("strong", rules.points[name]));
        points.append(item);
      }
      box.append(
        element("p", "Head-to-head win points count only across conferences. Achievement bonuses can also come from games within a conference."),
        points,
        element("p", "All-play compares standardized scores against every team outside the conference in Weeks 1–" +
          rules.regular_weeks + ". A tie counts as half a win. All-play points equal " + ap.scale + " × " + ap.multiplier +
          " × (win percentage − " + pct.format(ap.baseline) + ")."),
        element("p", "Total Cup points divided by " + rules.annual_divisor +
          " gives the annual coefficient. The highest final coefficient wins the Cup."),
      );
    } else {
      box.append(
        element("p", "Prestige averages each conference’s completed Cup coefficients since " + rules.first_season +
          ". Only the seasons it participated in count. A season’s weight halves every " + rules.half_life + " years."),
        element("p", "Letter grades use the " + rules.anchor_percentiles.map(pct.format).join(" and ") +
          " percentile anchors. The rankings and grades refresh after the postseason is complete."),
      );
    }
  }

  const root = document.querySelector("[data-cup-view]");
  const view = root.dataset.cupView;
  fetch("data/conference-cup.json")
    .then(response => {
      if (!response.ok) throw new Error("Conference data unavailable");
      return response.json();
    })
    .then(data => {
      (view === "cup" ? cup : prestige)(data);
      explain(data, view);
      document.body.dataset.ready = "1";
    })
    .catch(error => {
      console.error(error);
      const message = document.querySelector(".cup-error");
      message.textContent = "Conference results could not load. Reload to try again.";
      message.hidden = false;
    });
})();
