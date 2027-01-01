/* One static page; URL selects league/week/game. No credentials or Discord calls. */
(async function() {
  'use strict';
  const route=new URLSearchParams(location.search);
  if(!route.has('game')&&!route.has('post')&&!route.has('roster')&&route.get('view')!=='game')return;
  document.getElementById('overview-back').hidden=false;
  document.body.classList.add('game-view');
  // Embed mode (My team board on the Games overview, 2026-11-14): no page chrome, links open in the
  // top window, and the page reports its height so the parent sizes the iframe.
  const embed=route.get('embed')==='1'&&window.parent!==window;
  if(embed){document.body.classList.add('embed');const bs=document.createElement('base');bs.target='_top';document.head.append(bs);
    const post=()=>parent.postMessage({type:'ncaa180-h',h:document.documentElement.scrollHeight},'*');
    new ResizeObserver(post).observe(document.body);addEventListener('load',post);}

  const C=window.ScoreboardCore, $=id=>document.getElementById(id);
  const escape=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const money=x=>Number(x).toFixed(2), pct=x=>x===0?'0%':x===100?'100%':x<1?'<1%':x>99?'>99%':`${Math.round(x)}%`;
  let gotw={},cfg,index,baseline,metadata,leagueId,week,season,rosters=[],chosen=[],timer,lastGood=null,failures=0,busy=false,live=false,crunch=false;
  let metadataAt=0,metadataWarning='',abort,resumeNeeded=false,leagueInfo=null;
  const params=new URLSearchParams(location.search);
  async function get(url, signal) {
    const controller=new AbortController();
    const cancel=()=>controller.abort();
    if(signal) signal.addEventListener('abort',cancel,{once:true});
    const timeout=setTimeout(()=>controller.abort(),20000);
    try {
      let r=await fetch(url,{signal:controller.signal,cache:'no-cache'});
      // Sleeper's CDN can keep serving a cached 404/5xx for a valid league (Dec 17): retry once past the cache.
      if(!r.ok&&(r.status===404||r.status>=500)&&url.startsWith(cfg?.api?.sleeper||'https://api.sleeper.app'))r=await fetch(`${url}${url.includes('?')?'&':'?'}_=${Date.now()}`,{signal:controller.signal,cache:'no-store'});
      if(!r.ok) {const e=new Error(`Data request failed (HTTP ${r.status})`);e.retry=Number(r.headers.get('Retry-After'))*1000;e.status=r.status;throw e;}
      return await r.json();
    } finally { clearTimeout(timeout);if(signal)signal.removeEventListener('abort',cancel); }
  }
  function setOptions(el, options, value) {
    el.replaceChildren(...options.map(([v,label])=>{const o=document.createElement('option');o.value=v;o.textContent=label;return o;}));
    if(value!==undefined) el.value=String(value);
  }
  // Game badges in the center column (CW, 2026-11-04). One list so bowl / playoff / rivalry badges
  // plug in here when the postseason game views are built. Each: {src, alt}.
  function badges(){
    const out=[],names=chosen.map(r=>String(team(r.roster_id,r.leagueId).name).toLowerCase()).sort().join('|');
    const p=gotw?.[String(week)],pick=Array.isArray(p)?p:p?.teams;
    if(Array.isArray(pick)&&pick.map(x=>String(x).toLowerCase()).sort().join('|')===names)
      out.push({src:week>=(cfg.schedule?.ccg_week||12)?'../assets/logos/badges/GOTW%20Postseason.png':'../assets/logos/badges/GOTW.png',alt:'Game of the Week'});
    if(postGame){const g=postGame,logo=n=>({src:encodeURI(`../assets/logos/${(cfg.postseason?.playoff?.bowl_rotation||[]).flat().concat(['National Championship']).includes(n)?'Playoffs':'Bowls'}/${n}.png`),alt:n});
      const approved=cfg.postseason?.bowls?.approved_logos||[];
      if(g.round==='Playoff'&&String(g.playoff_round)===String(cfg.postseason?.playoff?.rounds?.length||5))out.unshift(logo('National Championship'));
      else if(g.bowl&&approved.includes(g.bowl))out.unshift(logo(g.bowl));
      else if(g.round==='NIT')out.unshift({src:'../assets/logos/NIT.png',alt:'NIT'});
      else if(g.round==='Guillotine')out.unshift({src:'../assets/logos/Guillotine/Final.png',alt:'The Guillotine'});}
    return out;
  }
  function team(rid,lid=leagueId) {return index.leagues[lid]?.teams[String(rid)] || {name:`Roster ${rid}`,background:'#fff',text:'#14213a',primary:'#14213a',secondary:'#888'};}
  function pairs(rs) {
    // CCG week: the frozen baseline carries the real game; Sleeper's pairings are placeholders.
    if(baseline.pairs){const by=new Map(rs.map(r=>[String(r.roster_id),r]));return baseline.pairs.filter(p=>String(p.LeagueID)===String(leagueId)).map(p=>[p.game,p.rosters.map(x=>by.get(String(x)))]).filter(([,g])=>g.every(Boolean));}
    const groups=new Map();
    for(const r of rs) {if(r.matchup_id===null||r.matchup_id===undefined)continue;const k=String(r.matchup_id);groups.set(k,[...(groups.get(k)||[]),r]);}
    return [...groups].filter(([,g])=>g.length===2);
  }
  function gameMap(data) {
    if(Number(data.week?.number)!==week || Number(data.season?.year)!==season) throw new Error('Game-clock feed returned a different season/week. Keeping the last good display.');
    if(!Array.isArray(data.events) || !data.events.length) throw new Error('Game-clock feed has no schedule for this week.');
    const map={};
    for(const ev of data.events) {
      const st=ev.status || {}, type=st.type || {};
      const game={id:ev.id,state:type.state,period:Number(st.period||0),clock:st.displayClock||'',kickoff:ev.date,
        label:type.shortDetail||type.detail||'',completed:!!type.completed};
      if(type.state==='post' && !type.completed) game.state='unknown';
      if(type.state==='in' && !/^\d+:\d\d$/.test(game.clock)) throw new Error('Live game clock is missing; keeping the last good display.');
      // Per team (task 5.45.1): opponent, both scores and home/away for the player game line.
      const aliases={WSH:'WAS',LA:'LAR',JAC:'JAX'},abbr=x=>{const ab=x?.team?.abbreviation;return aliases[ab]||ab;};
      for(const comp of ev.competitions||[]) {const cs=comp.competitors||[];for(const side of cs) {
        const opp=cs.length===2?cs.find(x=>x!==side):null;
        map[abbr(side)]={...game,opp:opp?abbr(opp)||'':'',home:side.homeAway==='home',score:side.score??'',oppScore:opp?.score??''};
      }}
    }
    return map;
  }
  function title(games,models) {
    const starters=models.flatMap(x=>x.starters),active=starters.filter(p=>p.phase==='in');
    live=active.length>0;
    const unique=[...new Map(active.map(p=>[p.game.id,p.game])).values()];
    crunch=unique.some(g=>isNight(g)&&g.period>=4);
    if(active.length) return `<span class="pill"><i class="dot"></i>LIVE</span><div>${unique.length===1&&models.length<=2?escape(clockLabel(unique[0])):`${active.length} player${active.length===1?'':'s'} playing`}</div>`;  // NIT groups: no single NFL clock (CW, Dec 7)
    const next=starters.filter(p=>p.phase==='pre').map(p=>p.game).sort((a,b)=>Date.parse(a.kickoff)-Date.parse(b.kickoff))[0];
    if(next) return `NEXT KICKOFF<div>${escape(new Date(next.kickoff).toLocaleString('en-US',{timeZone:'America/New_York',weekday:'short',hour:'numeric',minute:'2-digit'}))} ET</div>`;
    if(starters.some(p=>p.phase==='unknown')) return 'STATUS UNAVAILABLE';
    return '<span class="pill">FINAL</span>';
  }
  function isNight(g) {
    const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',weekday:'short',hour:'numeric',hourCycle:'h23'}).formatToParts(new Date(g.kickoff));
    const d=parts.find(p=>p.type==='weekday').value,h=Number(parts.find(p=>p.type==='hour').value);
    return (d==='Sun'&&h>=19)||(d==='Mon'&&h>=17);
  }
  function clockLabel(g) {return `${g.period>4?'OT':`Q${g.period}`} ${g.clock}`;}
  // The matchup, bench and NIT groups share this player card. Save image clones the rendered board.
  // Score position (task 5.45): once the matchup is live or final (dash=true), a player who hasn't played (pre), has
  // no game (bye) or is out with no points shows a muted "—"; his projection is under it. The pregame view
  // (dash=false, "projected points") keeps the projection in the score position.
  const unplayed=p=>p.phase==='pre'||p.phase==='bye'||(p.phase==='out'&&!p.actual);
  // Injury tag (Sleeper injury_status in players.json `status`): letter shown, full word in title + for screen readers.
  // Shown before and during his game; hidden once his game is final and for past weeks (status blanked there).
  const INJ={questionable:['Q','q','Questionable'],doubtful:['D','d','Doubtful'],out:['O','o','Out'],inactive:['O','o','Inactive'],
    ir:['IR','o','Injured reserve'],'injured reserve':['IR','o','Injured reserve'],pup:['PUP','o','Physically unable to perform'],
    'physically unable to perform':['PUP','o','Physically unable to perform'],sus:['SUS','o','Suspended'],suspended:['SUS','o','Suspended']};
  function injTag(p){const x=INJ[String(p.status||'').toLowerCase()];if(!x||p.game?.state==='post'||p.phase==='post')return '';
    return `<span class="inj inj-${x[1]}" title="${x[2]}"><span aria-hidden="true">${x[0]}</span><span class="vh">${x[2]}</span></span>`;}
  const pad2=c=>String(c||'').replace(/^(\d):/,'0$1:');
  function gameLine(p){
    const g=p.game;if(p.phase==='bye')return 'Bye';if(p.phase==='unknown')return 'No game data';if(!g||!g.state||g.state==='bye')return '';
    const vs=g.opp?`${g.home?'vs':'@'} ${escape(g.opp)}`:'',sc=g.score!==''&&g.oppScore!==''&&g.score!=null?`${escape(g.score)}–${escape(g.oppScore)}`:'';
    if(g.state==='pre'){const t=new Date(g.kickoff);const when=isNaN(t)?'':t.toLocaleString('en-US',{timeZone:'America/New_York',weekday:'short',hour:'numeric',minute:'2-digit'}).replace(',','');return [when,vs].filter(Boolean).join(' ');}
    if(g.state==='in'){const clk=/half/i.test(g.label||'')?'Half':`${g.period>4?'OT':`Q${g.period}`} ${escape(pad2(g.clock))}`;
      return `<i class="gdot" aria-hidden="true"></i>${clk}${sc||vs?' · ':''}${[sc,vs].filter(Boolean).join(' ')}`;}
    if(g.state==='post')return `Final${sc||vs?' · ':''}${[sc,vs].filter(Boolean).join(' ')}`;
    return '';
  }
  const tint=(diff,pos)=>{const k=Math.min(1,Math.abs(diff)/(cfg.position_sd[pos]||7));return Math.abs(diff)>2?` style="color:color-mix(in srgb,${diff>0?'var(--good)':'var(--bad)'} ${35+65*k}%,var(--ink))"`:'';};
  function cell(p,right=false,color=true,dash=false) {
    if(!p) return `<div class="card empty${right?' r':''}"></div>`;
    const isLive=p.phase==='in',pre=p.phase==='pre',blank=dash&&unplayed(p);
    const name=p.position==='DEF'?`${p.team||p.id} DEF`:p.name.replace(/^(\S)\S+\s/,'$1. ');
    const score=blank?`<div class="ps nd" title="${pre?'Not played yet':'No game'}"><span aria-hidden="true">—</span><span class="vh">${pre?'not played yet':'no game'}</span></div>`
      :`<div class="ps${isLive?' on':''}"${color&&p.phase==='post'?tint(p.actual-p.baseline,p.position):''}>${p.phase==='unknown'?'—':pre&&!dash?p.baseline.toFixed(1):money(p.actual)}</div>`;
    // Under the score: live projection while he plays (tinted by how he's tracking vs his pregame projection);
    // otherwise the pregame projection. Nothing in the pregame view, where the score position already shows it.
    const proj=isLive?`<div class="pj" title="Live projection"${color?tint(p.projected-p.baseline,p.position):''}><span class="vh">live projection </span>${p.projected.toFixed(1)}</div>`
      :pre&&!dash?'<div class="pj"></div>':`<div class="pj" title="Projection"><span class="vh">projection </span>${p.baseline.toFixed(1)}</div>`;
    return `<div class="card${right?' r':''}${isLive?' card-live':''}" title="${escape(p.name)}"><div class="card-head">
      <div class="card-player"><b class="cn">${escape(name)}</b><div class="cp"><span>${escape(p.position)}${p.team?` · ${escape(p.team)}`:''}</span>${injTag(p)}</div></div>
      <div class="card-score">${score}${proj}</div>
    </div><div class="cg">${gameLine(p)}</div></div>`;
  }
  function paired(a,b,slots,color=true,dash=false) {return `<div class="prs">${slots.map((s,i)=>`<div class="pr">${cell(a[i],false,color,dash)}<div class="sb s-${escape(s)}">${escape(s)}</div>${cell(b[i],true,color,dash)}</div>`).join('')}</div>`;}
  // Team page link (task 5.20): shown only while the team page's nav state allows it (team-link.js).
  function teamLink(h,r) {return window.NCAATeamLink?window.NCAATeamLink.wrap(h,r.leagueId,r.roster_id):h;}
  function header(r,model,right,final=false,pregame=false) {
    const t=team(r.roster_id,r.leagueId),odds=postGame?null:baseline.odds.find(o=>o.LeagueID===leagueId && [o.RosterID,o.OpponentRosterID].includes(String(r.roster_id)));
    const ps=postGame?postSide(r):null;
    const mine=odds&&odds.RosterID===String(r.roster_id),record=ps?ps.Rec:odds?(mine?odds.Rec:odds.OppRec):'',rank=ps?(postGame.round==='Playoff'&&ps.Seed?`(${ps.Seed})`:''):odds?(mine?odds.Rank:odds.OppRank):'';
    const changed=Math.abs(model.actual-model.official)>.011;
    return `<div class="tm${right?' r':''}">${t.logo?(t.logo_dark?`<img class="logo tl-hd" src="${escape(t.logo)}" alt="" onerror="this.hidden=true"><img class="logo tl-d" src="${escape(t.logo_dark)}" alt="" onerror="this.hidden=true">`:`<img class="logo" src="${escape(t.logo)}" alt="" onerror="this.hidden=true">`):''}<div><span class="pt" style="background:${escape(t.background)};color:${escape(t.text)}">${rank?`${String(rank).startsWith('(')?'':'#'}${escape(rank)} `:''}${teamLink(escape(t.name),r)}</span><small>${escape(r.ownerName||'Unassigned')} ${record?`· ${escape(record)}`:''}</small></div><div class="sc"><div class="big">${money(model.actual)}${changed?'†':''}</div>${final?`<small>proj ${model.pregame.toFixed(1)}</small>`:`<small>${pregame?'proj':'live proj'} ${model.projected.toFixed(1)} · ${Math.round(model.minutes)} min left</small>`}${Math.abs(model.adjustment)>.01?`<small>Includes ${model.adjustment>0?'+':''}${money(model.adjustment)} team adjustment</small>`:''}${changed?`<small>† Sleeper shows ${money(model.official)}</small>`:''}</div></div>`;
  }
  function oddsBar(a,b,p,pre=false,label='LIVE WIN CHANCE · ESTIMATE') {
    const ca=team(a.roster_id,a.leagueId),cb=team(b.roster_id,b.leagueId);
    // Similar primaries: switch the right side to its official Secondary.
    const rgb=h=>String(h||'').replace('#','').match(/../g)?.map(x=>parseInt(x,16))||[0,0,0];
    const ar=rgb(ca.primary),br=rgb(cb.primary),distance=Math.sqrt(ar.reduce((s,x,i)=>s+(x-br[i])**2,0));
    // Similar primaries: use a Secondary that is neither near-white nor close to the other side's color.
    const far=(x,y)=>{const p=rgb(x),q=rgb(y);return Math.sqrt(p.reduce((s,v,i)=>s+(v-q[i])**2,0))>=120;};
    let colorA=ca.primary,colorB=cb.primary;
    if(distance<120){
      if(far(cb.secondary,'#ffffff')&&far(cb.secondary,ca.primary))colorB=cb.secondary;
      else if(far(ca.secondary,'#ffffff')&&far(ca.secondary,cb.primary))colorA=ca.secondary;
    }
    const right=p<1||p>99?pct(100-p):`${100-Math.round(p)}%`;
    return `<div class="olab"><span>${escape(ca.name)} ${escape(pct(p))}</span><span>${label}</span><span>${escape(cb.name)} ${escape(right)}</span></div><div class="bar${pre?' pre':''}" role="img" aria-label="${escape(label)}: ${escape(ca.name)} ${escape(pct(p))}"><span style="width:${p}%;background:${escape(colorA)}"></span><span style="flex:1;background:${escape(colorB)}"></span></div>`;
  }
  // ---- Postseason weeks 13+ (CW, 2026-11-04) ----
  let postGame=null;const leagueCache=new Map();
  const ccgW=()=>cfg.schedule.ccg_week,wkName=w=>ScoreboardCore.weekLabel(cfg,w);
  const isPost=()=>baseline?.event==='postseason';
  const PR=r=>(cfg.postseason?.playoff?.rounds||[])[Number(r)-1]||'Playoff';
  function gLabel(g){if(g.round==='Guillotine')return `The Guillotine · ${g.stage||'Tiebreaker'}`;if(g.round==='Playoff')return [PR(g.playoff_round),g.bowl].filter(Boolean).join(' · ');
    if(g.round==='Bowl')return g.bowl||'Bowl';return `${g.stage||'NIT'}${g.sides.length>2?` · Group ${String(g.id).split('-').pop()}`:''}`;}
  const postSide=r=>postGame?.sides.find(x=>String(x.RosterID)===String(r.roster_id)&&String(x.LeagueID)===String(r.leagueId));
  function postList(){const sel=$('league').value;return (baseline.games||[]).filter(g=>!sel||sel==='all'||g.sides.some(x=>String(x.LeagueID)===sel));}
  // NIT group: phone = ranked list, tap a team for its lineup; desktop = side-by-side lineup columns (CW).
  function renderGroup(models,playerSets,warns,games) {
    const center=title(games,models),isFinal=center.includes('FINAL');
    const started=models.some(m=>m.starters.some(p=>['in','post'].includes(p.phase)||p.actual!==0));
    snapState=isFinal?'final':started?'live':'pregame';
    const missing=models.some(m=>m.starters.some(p=>p.phase==='unknown'));
    const pre=chosen.map(r=>Number(postSide(r)?.WinPct??0));
    const ch=isFinal||!started?pre:missing?null:C.chanceTop(models);
    const top=Math.max(...models.map(m=>m.actual));
    const order=models.map((_,i)=>i).sort((i,j)=>started?models[j].actual-models[i].actual:pre[j]-pre[i]);
    const out=i=>isFinal?models[i].actual<top:started&&ch&&ch[i]<0.1;
    const lineup=i=>models[i].starters.map(p=>`<div class="gp">${cell(p,false,true,started)}</div>`).join('');
    const th=i=>{const r=chosen[i],t=team(r.roster_id,r.leagueId),x=postSide(r)||{};
      return `<span class="pt" style="background:${escape(t.background)};color:${escape(t.text)}">${teamLink(escape(t.name),r)}</span><small>${escape(r.ownerName||'')}${x.Rec?` · ${escape(x.Rec)}`:''}</small>`;};
    const lbl=isFinal?'Advances':started?'Live win group %':'Pregame win group %';  // chance to win the group (lucky dogs also advance)
    let html=`<div class="eyebrow">${escape(gLabel(postGame))} · ${season} · ${escape(wkName(week))}</div>`;
    html+=`<div class="gtop"><div class="mid">${badges().map(b=>`<img class="gbadge" src="${b.src}" alt="${escape(b.alt)}" title="${escape(b.alt)}">`).join('')}<div class="mid-status">${center}</div></div>`;
    html+=`<div class="glist"><div class="gh"><span>Team</span><span>Score</span><span>Proj</span><span>${lbl}</span></div>`+order.map(i=>{const m=models[i];
      return `<details class="gr${out(i)?' out':''}"><summary><span class="gt">${th(i)}</span><span class="gs">${m.played||started?money(m.actual):'–'}</span><span class="gj">${(isFinal||!started?m.pregame:m.projected).toFixed(1)}</span><span class="gc">${isFinal?(out(i)?'—':'✓'):ch?escape(pct(ch[i])):'—'}</span></summary><div class="gl">${lineup(i)}</div></details>`;}).join('')+'</div></div>';
    html+=`<div class="gcols" style="grid-template-columns:repeat(${chosen.length},minmax(0,1fr))">`+order.map(i=>`<div class="gcol${out(i)?' out':''}"><div class="gch">${th(i)}<b>${models[i].played||started?money(models[i].actual):'–'}</b></div>${lineup(i)}</div>`).join('')+'</div>';
    $('board').innerHTML=html;
    return [...new Set([...warns,...(metadataWarning?[metadataWarning]:[])])];
  }
  async function loadPost(signal) {
    if(![...$('league').options].some(o=>o.value===''))$('league').prepend(new Option('All conferences',''));
    if(params.get('post')&&!postList().some(g=>g.id===params.get('post')))$('league').value='';
    const list=postList();
    const want=$('game').value||params.get('post')||list.find(g=>g.sides.some(x=>String(x.LeagueID)===leagueId&&String(x.RosterID)===params.get('roster')))?.id||list[0]?.id;
    postGame=list.find(g=>g.id===want)||list[0];
    if(!postGame)throw new Error('No postseason games for this selection.');
    const base=cfg.api.sleeper,lids=[...new Set(postGame.sides.map(x=>String(x.LeagueID)))];
    const got=await Promise.all(lids.map(async lid=>{
      const info=leagueCache.get(lid)||await Promise.all([`${base}/league/${lid}`,`${base}/league/${lid}/users`,`${base}/league/${lid}/rosters`].map(u=>get(u,signal)));
      if(!Object.keys(info[0].scoring_settings||{}).length)throw new Error('League scoring settings are missing.');
      leagueCache.set(lid,info);return [lid,await get(`${base}/league/${lid}/matchups/${week}`,signal),info];}));
    const by=new Map(got.map(([lid,rs,info])=>[lid,{rs,info}]));
    chosen=postGame.sides.map(x=>{const {rs,info:[league,users,owners]}=by.get(String(x.LeagueID));const r=rs.find(r=>String(r.roster_id)===String(x.RosterID));
      if(!r)throw new Error('A team in this game is missing from Sleeper; last good display retained.');
      return {...r,leagueId:String(x.LeagueID),scoring:league.scoring_settings,ownerName:users.find(u=>u.user_id===owners.find(o=>o.roster_id===r.roster_id)?.owner_id)?.display_name||'Orphan'};});
    const nm=g=>g.sides.map(x=>team(x.RosterID,x.LeagueID).name).join(' vs ');
    setOptions($('game'),list.map(g=>[g.id,`${gLabel(g)}: ${nm(g)}`]),postGame.id);
  }
  function render(stats,games) {
    const {models,playerSets,warns}=buildModels(stats,games);
    if(chosen.length>2){seriesReady=Promise.resolve();return renderGroup(models,playerSets,warns,games);}
    return renderPair(models,playerSets,warns,games);
  }
  function buildModels(stats,games) {
    const config={...cfg,standard_scoring:baseline.scoring},models=[],playerSets=[];
    const past=week<index.week;
    const warns=[];
    for(const roster of chosen) {
      const players={},noStats=new Set();
      for(const id of new Set([...(roster.players||[]),...(roster.starters||[])].map(String))) {
        if(id==='0')continue;
        let p=metadata[id];
        if(p && !p.team && baseline.player_info?.[id]?.team) p={...p,team:baseline.player_info[id].team};
        if(past && baseline.player_info?.[id]) p={...p,...baseline.player_info[id],status:''};
        let game=p?.team?games[p.team]||{state:'bye'}:null;
        // A player with real final points but no NFL team is still final, not an empty slot.
        if(!game && past && stats[id]) game={state:'post'};
        const raw=stats[id];
        if(game && game.state!=='pre' && game.state!=='bye' && !raw && Math.abs(C.num(roster.players_points?.[id]))>.01) {noStats.add(id);warns.push(`Stat line not yet available for ${p?.name||id}; showing Sleeper points without the standard-rule correction.`);}
        players[id]=C.playerModel(id,p,raw,baseline.projections[id],game,roster.players_points?.[id],{...config,official_scoring:roster.scoring},past);
        if(players[id].missingMetadata) warns.push(`Missing player metadata: ${id}`);
      }
      const model=C.teamModel(roster,players);
      if(model.starters.some(p=>p.phase==='unknown')) warns.push('Some player game statuses are unavailable; estimates may be incomplete.');
      // Cross-check complete raw scoring against Sleeper's current rules before showing it.
      const officialRules=roster.scoring;
      const checked=model.starters.filter(p=>!noStats.has(String(p.id)));
      const rawOfficial=C.round(checked.reduce((sum,p)=>sum+C.score(stats[p.id],officialRules),0));
      if(Math.abs(rawOfficial-C.round(checked.reduce((sum,p)=>sum+p.official,0)+model.adjustment))>.12) warns.push(`Raw stats and Sleeper differ for ${team(roster.roster_id,roster.leagueId).name}; showing Sleeper points plus the standard-rule correction. Please report persistent discrepancies.`);
      models.push(model);playerSets.push(players);
    }
    return {models,playerSets,warns};
  }
  let seriesReady=Promise.resolve();
  async function showSeries(el, matchup, date) {
    try {
      const links=window.NCAATeamLink, history=window.NCAA180History;
      const data=await get('../data/teams/index.json');
      const sides=matchup.map(r=>links.currentTeam(data,{leagueId:r.leagueId||leagueId,roster:r.roster_id}));
      if(sides.some(x=>!x))return;
      const teams=await Promise.all(sides.map(({league,roster})=>get('../data/teams/'+data.teams[league][roster].file)));
      if(!el.isConnected||teams.some(t=>!t.key||!t.h2h))return;
      const [first,other]=teams;
      const match=first.h2h.find(x=>x.key===other.key);
      if(match&&!match.meetings)return; // team data from before the meeting index was built
      const result=history.seriesLine(history.meetings(first,other.key),{...date,names:matchup.map(r=>team(r.roster_id,r.leagueId).name)});
      const href=links.href(sides[0].league,sides[0].roster)+'&'+new URLSearchParams({vs:other.key})+'#tm-h2h';
      el.innerHTML=`${escape(result)} · <a href="${escape(href)}" aria-label="All-time history vs ${escape(other.name)}">History ›</a>`;
      el.hidden=false;
    } catch (_) {
      // A missing team file does not interrupt the game or its export.
    }
  }
  function renderPair(models,playerSets,warns,games) {
    const [a,b]=models,center=title(games,models),isFinal=center.includes('FINAL'),pregame=models.every(m=>m.starters.every(p=>['pre','bye','out'].includes(p.phase)));
    snapState=isFinal?'final':pregame?'pregame':'live';
    // Postseason games can be opened with "All conferences" (leagueId ''): use each team's own league.
    const slotsOf=r=>(index.leagues[r.leagueId]||index.leagues[leagueId]||{}).slots||[];
    const slots=slotsOf(chosen[0]);
    const benches=chosen.map((r,i)=>C.benchPlayers(r,playerSets[i],models[i].starters,slotsOf(r),cfg,pregame));
    let html=`<div class="eyebrow">${postGame?`${escape(gLabel(postGame))} · ${season} · ${escape(wkName(week))}`:`${escape(index.leagues[leagueId].label||index.leagues[leagueId].name)} · ${season} · ${baseline.pairs?'Conference Championship':`Week ${week}`}`}</div><div class="top">${header(chosen[0],a,false,isFinal,pregame)}<div class="mid">${badges().map(b=>`<img class="gbadge" src="${b.src}" alt="${escape(b.alt)}" title="${escape(b.alt)}">`).join('')}<div class="mid-status">${center}</div></div>${header(chosen[1],b,true,isFinal,pregame)}</div><div class="odds">`;
    const missing=models.some(m=>m.starters.some(p=>p.phase==='unknown'));
    if(isFinal) {
      const m=C.round(Math.abs(a.actual-b.actual)),w=a.actual>b.actual?chosen[0]:chosen[1];
      html+=`<div class="fin">${m<0.005?'Final · tie':`Final · ${escape(team(w.roster_id,w.leagueId).name)} by ${money(m)}`}</div>`;
    } else if((a.actual!==0||b.actual!==0)&&!missing){
      // Proven (config live_bounds, CW 2026-11-23): 100% / 0% only when the trailer can't catch up.
      const pv=C.decided(a,b,cfg.live_bounds),est=Math.min(99.999,Math.max(0.001,C.probability(a,b)));
      html+=oddsBar(...chosen,pv==='a'?100:pv==='b'?0:est,false,pv?'LIVE · DECIDED (CAN\'T BE CAUGHT)':'LIVE WIN CHANCE · ESTIMATE');
    }
    if(postGame){const x=postSide(chosen[0]);if(x)html+=oddsBar(...chosen,Number(x.WinPct),true,'PREGAME · TUESDAY');}
    const saved=postGame?null:baseline.odds.find(o=>o.LeagueID===leagueId && [o.RosterID,o.OpponentRosterID].includes(String(chosen[0].roster_id)));
    if(saved) html+=oddsBar(...chosen,saved.RosterID===String(chosen[0].roster_id)?Number(saved.WinPct):100-Number(saved.WinPct),true,'PREGAME · TUESDAY');
    html+=`</div><p class="series-line" hidden></p><div class="board"><div class="board-in"><h2>Starters${pregame?' · projected points':''}</h2>${paired(a.starters,b.starters,slots,true,!pregame)}${benchHtml(benches,pregame)}</div></div>`;
    $('board').innerHTML=html;
    seriesReady=showSeries($('board').querySelector('.series-line'), chosen, {
      year:season, week, event:baseline.pairs?'CCG':undefined, id:postGame?.id, final:isFinal
    });
    return [...new Set([...warns,...(metadataWarning?[metadataWarning]:[])])];
  }
  // Bench (CW, 2026-11-14): folded by default (remembered on this device). Open = the notable bench;
  // "Show all bench" adds every other player with points. 0 pts / bye / out stay a count.
  const pref=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k)==='1';localStorage.setItem(k,v?'1':'0');}catch(e){return false;}};
  function benchHtml(benches,pregame){
    const n=Math.max(...benches.map(x=>x.players.length)),more=Math.max(...benches.map(x=>x.rest.length));
    const label=pregame?'available by position':n?`${benches.reduce((s,x)=>s+x.players.length,0)} would have helped / close calls`:'no close calls';
    const all=more?`<details class="bench-all"${pref('sb-bench-all')?' open':''}><summary>Show all bench (${benches.reduce((s,x)=>s+x.rest.length,0)} more)</summary>${paired(benches[0].rest,benches[1].rest,Array(more).fill('BN'),false,!pregame)}</details>`:'';
    return `<details class="bench-d"${pref('sb-bench-open')?' open':''}><summary><h2>Bench · ${label}</h2></summary>${paired(benches[0].players,benches[1].players,Array(n).fill('BN'),false,!pregame)}${all}<div class="bz">${benches.map(x=>`<span>${x.zeros} more · bye / out / no projection</span>`).join('')}</div></details>`;
  }
  document.addEventListener('toggle',e=>{const d=e.target;if(d.classList?.contains('bench-d'))pref('sb-bench-open',d.open);else if(d.classList?.contains('bench-all'))pref('sb-bench-all',d.open);},true);
  // Image copy (CW, 2026-11-14, option b): always starters + the notable bench, whatever is folded.
  function snapHtml(){const c=$('board').cloneNode(true);
    c.querySelectorAll('.bench-all').forEach(x=>x.remove());
    c.querySelectorAll('details.bench-d').forEach(d=>{const h=d.querySelector('summary h2');d.querySelector('summary').replaceWith(h);d.replaceWith(...d.childNodes);});
    return c.outerHTML;}
  // Save image uses snapshot.js to render the same board at phone width from any device.
  let snapState='live';
  async function saveImage() {
    const btn=$('save-img'),label=btn.textContent;btn.disabled=true;btn.textContent='Saving…';
    try {
      await seriesReady;
      const names=chosen.map(r=>team(r.roster_id,r.leagueId).name).join(' vs ');
      await window.NCAASnap.save({html:snapHtml(),name:`${names} wk${week}`,title:names,stamp:{state:snapState,time:lastGood||new Date()},
        footer:`${cfg.brand||''} · ${location.host}${location.pathname.replace(/[^/]*$/,'')}`});
    } catch(e) {
      $('error').hidden=false;$('error').textContent=`Image could not be made (${e.message||e}).`;
    } finally {btn.disabled=false;btn.textContent=label;}
  }
  function schedule(ms) {clearTimeout(timer);if(!document.hidden)timer=setTimeout(()=>refresh(),ms);}
  async function refresh() {
    if(busy)return;
    busy=true;clearTimeout(timer);$('refresh').disabled=true;
    for(const id of ['league','week','game'])$(id).disabled=true;
    abort=new AbortController();
    try {
      const base=cfg.api.sleeper;
      if(isPost()){
        const [espn,feed]=await Promise.all([get(`${cfg.api.espn}?dates=${season}&week=${week}&seasontype=2`,abort.signal),get(`${base}/stats/nfl/regular/${season}/${week}`,abort.signal)]);
        await loadPost(abort.signal);
        const games=gameMap(espn),stats=C.statsMap(feed);
        const warnings=render(stats,games);failures=0;lastGood=new Date();
        $('updated').textContent=`Updated ${lastGood.toLocaleTimeString()}${snapState==='final'?'':' · Unofficial'} · ${live?`auto-refresh ${crunch?'30 seconds':'5 minutes'}`:'manual refresh while no starters are live'}`;
        $('error').hidden=!warnings.length;$('error').textContent=warnings.join(' ');
        const url=new URL(location.href);url.search=new URLSearchParams({season:String(season),week:String(week),post:postGame.id,...(route.has('overview')?{overview:route.get('overview')}:{}),...(embed?{embed:'1'}:{})}).toString();history.replaceState(null,'',url);
        const filter=route.get('overview')||'all';
        $('overview-back').href='scoreboard.html?'+new URLSearchParams({season,week,...(filter==='all'?{}:{league:filter})});
        if(live)schedule(crunch?cfg.refresh.crunch_ms:cfg.refresh.normal_ms);
        return;
      }
      postGame=null;
      const result=await Promise.all([
        get(`${base}/league/${leagueId}/matchups/${week}`,abort.signal),
        get(`${cfg.api.espn}?dates=${season}&week=${week}&seasontype=2`,abort.signal),
        get(`${base}/stats/nfl/regular/${season}/${week}`,abort.signal),
        leagueInfo?Promise.resolve(leagueInfo):Promise.all([`${base}/league/${leagueId}`,`${base}/league/${leagueId}/users`,`${base}/league/${leagueId}/rosters`].map(u=>get(u,abort.signal)))
      ]);
      const [rs,espn,feed,info]=result;leagueInfo=info;const [league,users,owners]=info;
      if(!Array.isArray(rs)||rs.length!==Object.keys(index.leagues[leagueId].teams).length)throw new Error('Incomplete matchup response; last good display retained.');
      const games=gameMap(espn),stats=C.statsMap(feed);
      if(Object.values(games).some(g=>g.state!=='pre') && Object.keys(stats).length<100)throw new Error('Statistics response is incomplete.');
      if(Date.now()-metadataAt>900000) {
        // Saved player file is refreshed server-side on game days; the browser never pulls Sleeper's full player feed.
        try {const saved=await get(`${cfg.data.scoreboard}/${season}/players.json`,abort.signal);if(Object.keys(saved).length<100)throw new Error();metadata=saved;metadataAt=Date.now();metadataWarning='';}
        catch(e) {if(abort.signal.aborted)throw e;metadataWarning='Player status file unavailable; using the copy loaded earlier.';metadataAt=Date.now()-840000;}
      }
      rosters=rs.map(r=>({...r,scoring:league.scoring_settings||{},ownerName:users.find(u=>u.user_id===owners.find(o=>o.roster_id===r.roster_id)?.owner_id)?.display_name||'Orphan'}));
      if(!Object.keys(league.scoring_settings||{}).length){leagueInfo=null;throw new Error('League scoring settings are missing.');}
      const gamesList=pairs(rosters);
      const requested=params.get('game');const requestedRoster=params.get('roster');
      const selected=$('game').value||requested||gamesList.find(([,g])=>g.some(r=>String(r.roster_id)===requestedRoster))?.[0]||gamesList[0]?.[0];
      setOptions($('game'),gamesList.map(([k,g])=>[k,`${team(g[0].roster_id).name} vs ${team(g[1].roster_id).name}`]),selected);
      chosen=gamesList.find(([k])=>k===selected)?.[1];
      if(!chosen)throw new Error('Requested game not found. Select a game above.');
      const warnings=render(stats,games);
      failures=0;lastGood=new Date();
      $('updated').textContent=`Updated ${lastGood.toLocaleTimeString()}${snapState==='final'?'':' · Unofficial'} · ${live?`auto-refresh ${crunch?'30 seconds':'5 minutes'}`:'manual refresh while no starters are live'}`;
      $('error').hidden=!warnings.length;$('error').textContent=warnings.join(' ');
      const url=new URL(location.href);url.search=new URLSearchParams({season:String(season),league:leagueId,week:String(week),game:selected,...(route.has('overview')?{overview:route.get('overview')}:{}),...(embed?{embed:'1'}:{})}).toString();history.replaceState(null,'',url);
      const filter=route.get('overview')||leagueId;
      $('overview-back').href='scoreboard.html?'+new URLSearchParams({season,week,...(filter==='all'?{}:{league:filter})});
      if(live)schedule(crunch?cfg.refresh.crunch_ms:cfg.refresh.normal_ms);
    } catch(e) {
      if(e.name==='AbortError' && document.hidden)return;
      failures++;
      $('error').hidden=false;
      $('error').textContent=`${e.message||'Unable to refresh.'} ${lastGood?`Last successful update: ${lastGood.toLocaleTimeString()}.`:'No live scores have loaded yet.'} Use Refresh to retry. Ping @${cfg.contact.username} on Discord if this persists.`;
      $('updated').textContent=lastGood?`STALE · last good update ${lastGood.toLocaleTimeString()}`:'Live data unavailable';
      schedule(Math.min(cfg.refresh.max_backoff_ms,Math.max(e.retry||0,60000*2**Math.min(failures-1,5))));
    } finally {busy=false;for(const id of ['league','week','game'])$(id).disabled=false;$('refresh').disabled=false;$('board').setAttribute('aria-busy','false');if(resumeNeeded&&!document.hidden){resumeNeeded=false;schedule(0);}}
  }
  async function select() {
    clearTimeout(timer);lastGood=null;$('board').innerHTML='';$('board').setAttribute('aria-busy','true');
    leagueId=$('league').value;week=Number($('week').value);chosen=[];leagueInfo=null;
    for(const id of ['league','week','game','refresh'])$(id).disabled=true;
    $('updated').textContent='Loading game…';
    try {
      baseline=await get(`${cfg.data.scoreboard}/${season}/week-${String(week).padStart(2,'0')}.json`);
      $('game').replaceChildren();
      await refresh();
      params.delete('game');params.delete('roster');params.delete('post');
    } finally {for(const id of ['league','week','game','refresh'])$(id).disabled=false;}
  }
  try {
    cfg=await get('../config/league.json');index=await get(`${cfg.data.scoreboard}/index.json`);season=Number(params.get('season')||index.season);
    if(season!==index.season)throw new Error('This scoreboard currently supports the active season only.');
    metadata=await get(`${cfg.data.scoreboard}/${season}/players.json`);metadataAt=Date.now();
    try{gotw=await get(`${cfg.data.scoreboard}/${season}/game-of-the-week.json`);}catch(e){gotw={};}
    leagueId=params.get('league')||Object.keys(index.leagues)[0];week=Number(params.get('week')||index.week);
    if(!index.leagues[leagueId])throw new Error('Unknown league in scoreboard URL.');
    if(!index.weeks.includes(week))throw new Error('No frozen pregame data for this week.');
    setOptions($('league'),Object.entries(index.leagues).map(([id,v])=>[id,v.label||v.name]),leagueId);
    setOptions($('week'),index.weeks.map(w=>[w,ScoreboardCore.weekLabel(cfg,w,true)]),week);  // short label: dropdowns
    $('chooser').addEventListener('submit',e=>e.preventDefault());
    for(const id of ['league','week'])$(id).addEventListener('change',()=>{if(!busy)select().catch(showError);});
    $('game').addEventListener('change',()=>{if(!busy)refresh();});
    $('refresh').addEventListener('click',()=>refresh());
    $('save-img').hidden=false;$('save-img').addEventListener('click',saveImage);
    document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(document.hidden)abort?.abort();else if(!busy)refresh();else resumeNeeded=true;});
    await select();
  } catch(e) {showError(e);}
  function showError(e) {$('error').hidden=false;$('error').textContent=e.message;$('updated').textContent='Unable to load scoreboard';$('board').setAttribute('aria-busy','false');}
})();
