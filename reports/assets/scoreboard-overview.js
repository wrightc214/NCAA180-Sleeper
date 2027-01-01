/* League-block overview. A game/roster URL continues to use the detailed scoreboard. */
(async function(){
  'use strict';
  const params=new URLSearchParams(location.search);
  if(params.has('game')||params.has('post')||params.has('roster')||params.get('view')==='game')return;
  const $=id=>document.getElementById(id),C=window.ScoreboardCore,S=window.ScoreboardOverview;
  const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const pct=p=>p===null?'—':p===0?'0%':p===100?'100%':p<1?'<1%':p>99?'>99%':`${Math.round(p)}%`; // exactly 0 / 100 = proven (live_bounds) or a pregame record
  let cfg,index,metadata,baseline,colors,gotw={},season,week,generation=0,controller,timer,busy=false,failures=0,metadataAt=0;
  // Only reload on becoming visible if work was interrupted while hidden or data is over a minute old (avoids a duplicate load).
  let pausedHidden=false,loadedAt=Date.now();
  const settings=new Map(),cards=new Map();
  $('game').hidden=true;$('overview-help').hidden=false;
  const ccgW=()=>cfg.schedule.ccg_week;
  const wkName=w=>ScoreboardCore.weekLabel(cfg,w);
  // Postseason weeks 13+ (CW, 2026-11-04): games come from the frozen baseline (published pairings), cross-league.
  const isPost=()=>baseline?.event==='postseason';
  const PR=r=>(cfg.postseason?.playoff?.rounds||['First Round','Sweet 16','Elite 8','Final Four','National Championship'])[Number(r)-1];
  const SECT=[['Playoff','Playoff'],['Bowl','Bowls'],['NIT','NIT'],['Guillotine','The Guillotine']];
  function gLabel(g){if(g.round==='Guillotine')return `The Guillotine · ${g.stage||'Tiebreaker'}`;if(g.round==='Playoff')return [PR(g.playoff_round)||'Playoff',g.bowl].filter(Boolean).join(' · ');
    if(g.round==='Bowl')return g.bowl||'Bowl';return `${g.stage||'NIT'}${g.sides.length>2?` · Group ${String(g.id).split('-').pop()}`:''}`;}
  function postSel(){const sel=$('league').value,gs=(baseline.games||[]).filter(g=>!sel||g.sides.some(x=>String(x.LeagueID)===sel));
    const race=(baseline.games||[]).filter(g=>g.round==='NIT'&&g.sides.length>2);
    return {gs,ids:[...new Set([...gs,...(sel?race:[])].flatMap(g=>g.sides.map(x=>String(x.LeagueID))))]};}
  function postGames(every=false){
    const out=[];
    for(const g of every?(baseline.games||[]):postSel().gs){const parts=g.sides.map(x=>{const c=cards.get(String(x.LeagueID));const r=c?.rs?.find(r=>String(r.roster_id)===String(x.RosterID));return r?{r:{...r,leagueId:String(x.LeagueID)},sc:c.scoring}:null;});
      if(parts.some(x=>!x))continue;
      const match=parts.map(x=>x.r),s=S.summarize(match,metadata,baseline,lastGames,lastStats,parts.map(x=>x.sc),cfg,week<index.week);
      out.push({post:g,id:match[0].leagueId,match,s});}
    return out;}
  let lastGames={},lastStats={};
  const title=()=>{document.querySelector('h1').innerHTML=`${esc(cfg.brand||'')} <em>${week===ccgW()?'Conference Championships':week>=Number(cfg.schedule.postseason_start_week)?esc(wkName(week)):`${wkName(week)} Games`}</em>`;};
  async function get(url,signal){
    const abort=new AbortController(),cancel=()=>abort.abort();
    signal?.addEventListener('abort',cancel,{once:true});
    if(signal?.aborted)abort.abort();
    const timeout=setTimeout(cancel,20000);
    try {let r=await fetch(url,{signal:abort.signal,cache:'no-cache'});
      // Sleeper's CDN can keep serving a cached 404/5xx for a valid league (Dec 17): retry once past the cache.
      if(!r.ok&&(r.status===404||r.status>=500)&&url.startsWith(cfg?.api?.sleeper||'https://api.sleeper.app'))r=await fetch(`${url}${url.includes('?')?'&':'?'}_=${Date.now()}`,{signal:abort.signal,cache:'no-store'});
      if(!r.ok)throw Error(`HTTP ${r.status}`);return await r.json();}
    finally{clearTimeout(timeout);signal?.removeEventListener('abort',cancel);}
  }
  function options(el,items,value){el.replaceChildren(...items.map(([v,t])=>{const o=document.createElement('option');o.value=v;o.textContent=t;return o;}));el.value=String(value);}
  function schedule(ms){clearTimeout(timer);if(!document.hidden)timer=setTimeout(()=>refresh(),ms);}
  let kick={next:null,sunday:null};
  function nflGames(data){
    if(Number(data.season?.year)!==season||Number(data.week?.number)!==week||!data.events?.length)throw Error('NFL schedule does not match the selected week');
    const games={};kick={next:null,sunday:null};
    for(const ev of data.events){const st=ev.status||{},type=st.type||{};
      const game={state:type.state,period:Number(st.period||0),clock:st.displayClock||'',kickoff:ev.date,id:ev.id};
      if(type.state==='post'&&!type.completed)game.state='unknown';
      if(type.state==='in'&&!/^\d+:\d\d$/.test(game.clock))throw Error('Live NFL clock unavailable');
      const t=Date.parse(ev.date);
      if(type.state==='pre'&&(kick.next===null||t<kick.next))kick.next=t;
      // First Sunday kickoff of the week: the preview callouts stay up until then.
      if(new Date(ev.date).toLocaleString('en-US',{timeZone:'America/New_York',weekday:'short'})==='Sun'&&(kick.sunday===null||t<kick.sunday))kick.sunday=t;
      for(const comp of ev.competitions||[])for(const side of comp.competitors||[]){const a=side.team?.abbreviation;games[({WSH:'WAS',LA:'LAR',JAC:'JAX'})[a]||a]=game;}
    }return games;
  }
  // CCG week: Sleeper's pairings are placeholders; the frozen baseline carries the real games.
  function pairs(rs,id){if(baseline.pairs){const by=new Map(rs.map(r=>[String(r.roster_id),r]));return baseline.pairs.filter(p=>String(p.LeagueID)===String(id)).map(p=>[p.game,p.rosters.map(x=>by.get(String(x)))]).filter(([,g])=>g.every(Boolean));}
    const groups=new Map();for(const r of rs){if(r.matchup_id==null)continue;const k=String(r.matchup_id);groups.set(k,[...(groups.get(k)||[]),r]);}return [...groups].sort((a,b)=>Number(a[0])-Number(b[0]));}
  // Tuesday odds row for a pair: records, poll ranks, every-week line.
  function oddsRow(id,a,b){return baseline.odds.find(o=>String(o.LeagueID)===String(id)&&[String(o.RosterID),String(o.OpponentRosterID)].sort().join(',')===[String(a),String(b)].sort().join(','));}
  function side(o,rid){if(!o)return {rec:'',rank:''};const mine=String(o.RosterID)===String(rid);return {rec:mine?o.Rec:o.OppRec,rank:mine?o.Rank:o.OppRank};}
  const kickTxt=t=>new Date(t).toLocaleString('en-US',{timeZone:'America/New_York',weekday:'short',hour:'numeric',minute:'2-digit'})+' ET';
  // Team tiles (task 5.44, 2026-12-06): the logo sits on a white tile (.team-icon img background:#fff), so it is
  // always the regular file. logo_dark (alt-dark / glow-dark) is white or glowing and vanishes on white; logos.force
  // (logo_forced) is for team-colour blocks and doesn't apply on white tiles (site_common.is_white_tile).
  // Rank ordering is based on the smallest published poll rank; preserve original order for ties/unranked.
  const validRank=x=>{const n=Number(x);return x!==''&&x!=null&&Number.isInteger(n)&&n>0?n:Infinity;};
  const bestRank=g=>Math.min(validRank(g.o?.Rank),validRank(g.o?.OppRank));
  const rankedSections=all=>{
    const hasRank=x=>validRank(x)!==Infinity;
    const byRank=(a,b)=>bestRank(a)-bestRank(b);
    return {
      rvr:all.filter(g=>hasRank(g.o?.Rank)&&hasRank(g.o?.OppRank)).sort(byRank),
      ranked:all.filter(g=>hasRank(g.o?.Rank)!==hasRank(g.o?.OppRank)).sort(byRank)
    };
  };
  const rankFor=(g,i)=>validRank(side(g.o,g.match[i].roster_id).rank);
  const cardOrder=g=>{
    if(g.post){
      // Frozen postseason pairings are already in seed order.
      return g.match.map((_,i)=>i);
    }
    return g.match.map((_,i)=>i).sort((a,b)=>rankFor(g,a)-rankFor(g,b));
  };
  const winStrength=p=>p==null||!Number.isFinite(Number(p))?0:Math.min(1,Math.abs(Number(p)-50)/50);
  const chanceStyle=p=>p==null?'':` style="--win-mix:${(winStrength(p)*100).toFixed(1)}%;--win-pre-mix:${(winStrength(p)*60).toFixed(1)}%;--win-final-mix:${(winStrength(p)*30).toFixed(1)}%"`;
  // One row: logo | team (+ record) | Score | Proj | Win %. Same columns in every state (CW, 2026-10-30).
  function row(r,model,proj,probability,s,winner,info){
    const t=index.leagues[r.leagueId].teams[String(r.roster_id)]||{name:`Roster ${r.roster_id}`};
    const changed=Math.abs(model.actual-model.official)>.011;
    const score=model.played||s.final?`${model.actual.toFixed(2)}${changed?'†':''}`:'–';
    return `<div class="score-row r3${s.final?' final-odds':s.live?' live-odds':' pre-odds'}${probability!=null&&probability>50?' favorite':''}${probability!=null&&probability<50?' underdog':''}${s.final&&winner?' winner':''}"><span class="team-icon" style="background:${esc(t.primary)}">${t.logo?`<img src="${esc(t.logo)}" alt="" onerror="this.hidden=true">`:''}</span><span class="school">${info.seed?`<b class="rk seed">${esc(info.seed)}</b> `:''}${info.rank?`<b class="rk">#${esc(info.rank)}</b> `:''}${esc(t.name)}${info.tag?`<b class="ldtag ${info.tag[0]}">${esc(info.tag[1])}</b>`:''}${info.rec?`<small class="rec">${esc(info.rec)}</small>`:''}</span><span class="score${model.played||s.final?'':' dash'}" title="${changed?`Sleeper: ${model.official.toFixed(2)}`:'Standard score'}">${score}</span><span class="proj">${proj.toFixed(1)}</span><span class="chance"${chanceStyle(probability)}>${esc(pct(probability))}</span></div>`;
  }
  // Game of the Week (CW, 2026-11-04): one game per regular-season week, picked in data/scoreboard/<season>/game-of-the-week.json
  // Blue badge in the regular season, gold ("GOTW Postseason") from CCG week on.
  const badge=()=>week>=(cfg.schedule?.ccg_week||12)?'../assets/logos/badges/GOTW%20Postseason.png':'../assets/logos/badges/GOTW.png';
  // Entry: ["A","B"] (manual) or {teams:[A,B],reason,source:"auto"} (scripts/game_of_the_week.py)
  // National Championship: the natty logo, not the GotW badge (CW, 2026-11-04).
  const nattyLogo='../assets/logos/Playoffs/National%20Championship.png';
  const featBadge=g=>g?.post?nattyLogo:badge(),featAlt=g=>g?.post?'National Championship':'Game of the Week';
  const gotwPick=()=>{const p=gotw?.[String(week)];return Array.isArray(p)?{teams:p}:p&&Array.isArray(p.teams)?p:null;};
  function isGotw(g){if(g.post)return g.post.round==='Playoff'&&String(g.post.playoff_round)===String(cfg.postseason?.playoff?.rounds?.length||5);const pick=gotwPick()?.teams;if(!Array.isArray(pick)||pick.length!==2)return false;
    const t=index.leagues[g.id]?.teams||{},names=g.match.map(r=>String(t[String(r.roster_id)]?.name||'').toLowerCase()).sort();
    return names.join('|')===pick.map(x=>String(x).toLowerCase()).sort().join('|');}
  function groupCard(g){
    const {match,s,post}=g,href=`scoreboard.html?${new URLSearchParams({season,week,post:post.id,overview:$('league').value||'all'})}`;
    const status=s.active?`● Live · ${s.active} playing`:s.final?'Final':s.started?'In progress':s.next?kickTxt(s.next.kickoff):s.status;
    const ch=s.chances||[],top=Math.max(...s.models.map(m=>m.actual));
    const idx=match.map((_,i)=>i).sort((a,b)=>s.started?s.models[b].actual-s.models[a].actual:(ch[b]??0)-(ch[a]??0));
    const rows=idx.map(i=>{const x=post.sides.find(y=>String(y.RosterID)===String(match[i].roster_id)&&String(y.LeagueID)===String(match[i].leagueId))||{};
      const tag=raceTag.get(`${match[i].leagueId}|${match[i].roster_id}`);
      // With a lucky dog race, a team is only out once its group is final and it holds no advancing spot
      // (a team behind in its group can still be a lucky dog while games are live).
      const out=raceTag.size?s.final&&!tag:(s.final?s.models[i].actual<top:ch[i]!=null&&ch[i]<0.1&&s.started);
      return row(match[i],s.models[i],s.proj[i],ch[i]??null,s,s.final&&!out,{rec:x.Rec,tag:raceTag.get(`${match[i].leagueId}|${match[i].roster_id}`)}).replace('class="score-row r3',`class="score-row r3${out?' out':''}`);}).join('');
    return `<a class="mini-match grp" href="${esc(href)}" aria-label="${esc(gLabel(post))}"><div class="ptitle">${esc(gLabel(post))}</div><div class="hdr3"><span></span><span class="match-status${s.active?' is-live':''}">${esc(status)}</span><span>Score</span><span>${s.live?'Live proj':'Proj'}</span><span>${s.final?'Pre %':s.live?'Live win grp':'Win grp %'}</span></div>${rows}</a>`;
  }
  // Save image (task 5.48; site rule CW 2026-11-07 in assets/snapshot.js): every collapsible section and every
  // game card gets a button. Cards carry data-snap=<key>; the key maps back to the game so an image's label
  // (live / pregame / final) comes from the games in it. Buttons are added after each paint (snapDecorate).
  const snapReg=new Map();
  const gkey=g=>g.post?`p|${g.post.id}`:`g|${g.id}|${g.game}`;
  const tname=r=>index.leagues[r.leagueId]?.teams?.[String(r.roster_id)]?.name||`Roster ${r.roster_id}`;
  function snapWrap(g,a){snapReg.set(gkey(g),g);return `<div class="mm" data-snap="${esc(gkey(g))}">${a}</div>`;}
  function card(g){return snapWrap(g,cardHtml(g));}
  function cardHtml(g){
    if(g.post&&g.match.length>2)return groupCard(g);
    const {id,game,match,s,o}=g,league=index.leagues[id];
    const p=s.probability===null?null:s.probability,href=`scoreboard.html?${new URLSearchParams(g.post?{season,week,post:g.post.id,overview:$('league').value||'all'}:{season,week,league:id,game,overview:$('league').value||'all'})}`;
    const status=s.active?`● Live · ${s.active} playing`:s.final?'Final':s.started?'In progress':s.next?kickTxt(s.next.kickoff):s.status;
    const order=cardOrder(g);
    const pre=s.live&&s.pregame!=null?`<div class="ew">Pregame: ${esc(tname(match[order[0]]))} ${esc(pct(order[0]===0?s.pregame:100-s.pregame))}</div>`:'';
    const ew=!s.started&&o?.EveryWeek?`<div class="ew">If they'd played every week: ${esc(o.EveryWeekLeader?o.EveryWeekLeader+' ':'')}${esc(o.EveryWeek)}</div>`:'';
    const pt=g.post?`<div class="ptitle">${esc(gLabel(g.post))}</div>`:'';
    return `<a class="mini-match" href="${esc(href)}" aria-label="${esc(tname(match[order[0]]))} versus ${esc(tname(match[order[1]]))} — player details">${pt}<div class="hdr3"><span>${isGotw(g)?`<img class="gotw-mini" src="${featBadge(g)}" alt="${featAlt(g)}" title="${featAlt(g)}">`:''}</span><span class="match-status${s.active?' is-live':''}">${esc(status)}</span><span>Score</span><span>${s.live?'Live proj':'Proj'}</span><span>${s.live?'Live %':'Pre %'}</span></div>${order.map(i=>row(match[i],s.models[i],s.proj[i],p===null?null:i===0?p:100-p,s,s.models[i].actual>s.models[1-i].actual,g.post?pside(g,i):side(o,match[i].roster_id))).join('')}${pre}${ew}</a>`;
  }
  const gState=g=>g.s.final?'final':g.s.started?'live':'pregame';
  // Site labelling rule: live (or a mix of final and not started) -> live + "as of"; all final -> final; none started -> pregame.
  // "As of" = the oldest last successful load among the conferences whose games are in the image (cards.get(id).updated
  // only moves on success), so a conference kept as STALE after a failed refresh keeps its old time (5.48 follow-up).
  const gTimes=g=>g.match.map(r=>cards.get(String(r.leagueId))?.updated).filter(Boolean).map(Number);
  function snapStamp(gs){const st=new Set(gs.map(gState));
    const state=st.has('live')||(st.has('final')&&st.has('pregame'))?'live':st.size&&!st.has('pregame')?'final':'pregame';
    if(state!=='live')return {state};
    const t=gs.flatMap(gTimes),stale=gs.some(g=>g.match.some(r=>cards.get(String(r.leagueId))?.error));
    return {state,time:new Date(t.length?Math.min(...t):Date.now()),...(stale?{note:'some scores could not refresh'}:{})};}
  const snapFoot=()=>`${cfg.brand||''} · ${location.host}${location.pathname.replace(/[^/]*$/,'')}`;
  // Section name for buttons and images: the heading text without its count; conferences by short name.
  function secName(d){if(d.dataset.snapName)return d.dataset.snapName;if(d.classList.contains('conference'))return lname(d.dataset.id);
    const h=d.querySelector(':scope>summary h3');return (h?.firstChild?.textContent||h?.textContent||'Games').trim();}
  async function snapRun(btn,make){
    if(btn.disabled)return;btn.disabled=true;btn.classList.add('busy');
    try{await NCAASnap.save(make());}
    catch(e){$('error').hidden=false;$('error').textContent=`Image could not be made (${e.message||e}).`;console.error(e);}
    finally{btn.disabled=false;btn.classList.remove('busy');}
  }
  function snapButton(label,host,make,cls){
    const b=NCAASnap.button(label);b.classList.add(cls);host.append(b);
    for(const k of ['keydown','keyup'])b.addEventListener(k,e=>e.stopPropagation());  // Enter/Space must not toggle the section
    b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();snapRun(b,make);});
  }
  // Sections: the whole section, open, at phone width (400px, 2x). Long ones (NIT groups, a full Playoff
  // round) go out in parts cut between cards, each under snapshot.js's 8M px budget (half the iPhone cap).
  function sectionImage(d){
    const name=secName(d),c=d.cloneNode(true);c.open=true;c.setAttribute('open','');
    const gs=d.classList.contains('leaders')?raceGroups:[...d.querySelectorAll('[data-snap]')].map(x=>snapReg.get(x.dataset.snap)).filter(Boolean);
    const wrap=d.closest('.conference-grid')?'<div class="conference-grid">':d.classList.contains('leaders')?'<div class="race card">':'<div>';
    return {html:`${wrap}${c.outerHTML}</div>`,name:`${name} ${wkName(week)}`,title:`${name} · ${wkName(week)}`,
      footer:snapFoot(),stamp:snapStamp([...new Map(gs.map(g=>[gkey(g),g])).values()]),width:400,scale:2,split:true};
  }
  // Cards: that card only, titled with its section ("Pac-12 · First Round"; regular season "Big Sky · Week 6").
  function cardTitle(el,g){const d=el.closest('details');let sec=d?secName(d):'';
    sec=sec.replace(/ in the postseason$/i,'');
    const what=g.post?gLabel(g.post):wkName(week);
    return [sec&&!what.toLowerCase().startsWith(sec.toLowerCase())?sec:'',what].filter(Boolean).join(' · ');}
  function cardImage(el,g){const title=cardTitle(el,g),c=el.cloneNode(true);
    return {html:`<div><h3 class="sec snap-title">${esc(title)}</h3><section class="feat-card">${c.outerHTML}</section></div>`,
      name:`${title} ${g.match.map(tname).join(' vs ')}`.slice(0,120),title,footer:snapFoot(),stamp:snapStamp([g]),width:400,scale:2};}
  const cardLabel=g=>g.match.length>2?`${gLabel(g.post)} (${g.match.map(tname).join(', ')})`:g.match.map(tname).join(' vs ');
  function snapDecorate(){
    if(!window.NCAASnap)return;
    const roots=[$('gotw-slot'),$('board')].filter(Boolean);
    for(const root of roots){
      for(const d of root.querySelectorAll(SNAP_SEL)){const s=d.querySelector(':scope>summary');
        if(!s||s.querySelector(':scope>.snap-btn'))continue;
        snapButton(secName(d),s,()=>sectionImage(d),'sec-snap');}
      for(const el of root.querySelectorAll('.mm[data-snap]')){const g=snapReg.get(el.dataset.snap);
        if(!g||el.querySelector(':scope>.snap-btn'))continue;
        snapButton(cardLabel(g),el,()=>cardImage(el,g),'mm-snap');}
    }
  }
  function pside(g,i){const r=g.match[i],x=g.post.sides.find(y=>String(y.RosterID)===String(r.roster_id)&&String(y.LeagueID)===String(r.leagueId))||{};return {rec:x.Rec,seed:g.post.round==='Playoff'?x.Seed:''};}
  // Lucky dog race (CW, 2026-11-06): realigned NIT group stages advance every group leader plus the
  // best-scoring non-leaders ("lucky dogs"). Live order = current score once games start, projection before.
  const raceTag=new Map();let raceGroups=[];
  function luckyDogs(groups){
    const n=cfg.postseason?.nit,re=n?.realigned;
    if(!re||season<Number(n.realigned_from||9999)||!groups.length)return 0;
    const stage1=groups[0].post.stage===n.group_stage_1?.name;
    if(!stage1)return Number(re.round2_lucky_dogs||1);
    const pool=groups.reduce((a,g)=>a+g.match.length,0);
    return Math.max((pool>=Number(re.small_field_below||80)?Number(re.round2_field||28):Number(re.round2_field_small||21))-groups.length,0);
  }
  function race(all){
    raceTag.clear();
    const groups=all.filter(g=>g.post.round==='NIT'&&g.match.length>2),dogs=luckyDogs(groups);raceGroups=groups;
    if(!dogs)return '';
    const started=groups.some(g=>g.s.started),final=groups.every(g=>g.s.final);
    const val=(g,i)=>started?g.s.models[i].actual:g.s.proj[i];
    const leaders=[],rest=[];
    for(const g of groups){
      const idx=g.match.map((_,i)=>i).sort((a,b)=>val(g,b)-val(g,a));
      const t=i=>({g,i,r:g.match[i],v:val(g,i),proj:g.s.proj[i],grp:String(g.post.id).split('-').pop()});
      leaders.push(t(idx[0]));idx.slice(1).forEach(i=>rest.push(t(i)));
    }
    rest.sort((a,b)=>b.v-a.v);
    const k=x=>`${x.r.leagueId}|${x.r.roster_id}`,name=x=>index.leagues[x.r.leagueId].teams[String(x.r.roster_id)]?.name||`Roster ${x.r.roster_id}`;
    leaders.forEach(x=>raceTag.set(k(x),['lead',final?'Winner':'Leads']));
    rest.slice(0,dogs).forEach(x=>raceTag.set(k(x),['dog',final?'Lucky dog':'LD']));
    const cut=rest[dogs-1]?.v,first=rest[dogs]?.v,unit=started?'pts':'proj';
    const line=(x,i)=>{const inn=i<dogs,d=inn?(first==null?null:x.v-first):(cut==null?null:cut-x.v),gap=d==null?'':Math.abs(d)<0.005?'tie':`${inn?'+':'−'}${d.toFixed(1)}`;
      return `<li class="${inn?'in':'out'}"><span class="n">${i+1}</span><span class="t">${esc(name(x))}<small>${esc(lname(x.r.leagueId))} · Group ${esc(x.grp)}</small></span><span class="v">${x.v.toFixed(started?2:1)}</span><span class="gp">${gap}</span></li>`;};
    const chase=rest.slice(0,dogs+4);
    const sel=$('league').value,lead=leaders.slice().sort((a,b)=>a.grp.localeCompare(b.grp,undefined,{numeric:true}));
    return `<section class="race card"><h3>Lucky dog race <small>${final?'Final':started?'Live':'Projected'} · top ${dogs} non-leaders advance</small></h3>
      <ol class="dogs">${chase.map((x,i)=>(i===dogs?'<li class="cutline" aria-hidden="true">Cut line</li>':'')+line(x,i)).join('')}</ol>
      <details class="leaders" data-snap-name="NIT group ${final?'winners':'leaders'}"${sel?' open':''}><summary>${leaders.length} group ${final?'winners':'leaders'}</summary><ul>${lead.map(x=>`<li${sel&&x.r.leagueId===sel?' class="mine"':''}><b>${esc(x.grp)}</b> ${esc(name(x))} <span>${x.v.toFixed(started?2:1)}</span></li>`).join('')}</ul></details>
      <p class="note">Gap = ${unit} ahead of the first team out (+) or behind the last lucky dog (−). Exact ties: every-week head-to-head, then wins, then points.</p></section>`;
  }
  function postPaint(){
    snapReg.clear();const all=postGames();let html=strip(all,[]);
    const top=all.find(isGotw);
    const raceHtml=race(postGames(true).filter(g=>g.post.round==='NIT')),f=folded();
    const F=fol(),use=F.on&&!$('league').value,EV={Playoff:'playoff_results',Bowl:'bowl_results',NIT:'nit_results'};
    const sect=([k,name])=>{const gs=all.filter(g=>g.post.round===k);if(!gs.length)return '';
      return `<details class="sec-d psec" data-id="post-${k}"${f.has(`post-${k}`)?'':' open'}><summary><h3 class="sec">${name} <small>${nG(gs.length)}</small></h3></summary>${k==='NIT'?raceHtml:''}<div class="feat">${gs.map(g=>`<section class="feat-card">${card(g)}</section>`).join('')}</div></details>`;};
    html+=foldBar();
    const moved=new Set();
    if(!use)myBoard(F,all,false);
    if(use){
      const where=g=>(SECT.find(([k])=>k===g.post.round)||[])[1];
      myBoard(F,all,true);
      html+=followTeams(F,all,g=>where(g)?`<div class="fol-also">also in ${esc(where(g))} ↓</div>`:'');
      for(const label of F.leagues){const id=leagueIdOf(label);if(!id)continue;
        const gs=all.filter(g=>g.match.some(r=>String(r.leagueId)===String(id)));if(!gs.length)continue;
        html+=`<details class="sec-d fsec fol-lg" data-id="fol-lg-${esc(label)}"${f.has(`fol-lg-${label}`)?' open':''}><summary><h3 class="sec">${esc(label)} in the postseason <small>${esc(liveSum(gs))}</small></h3></summary><div class="feat">${gs.map(g=>`<section class="feat-card">${card(g)}</section>`).join('')}</div></details>`;}
      // Followed events: whole Playoff / Bowls / NIT sections move up here; Champions pins the title games.
      let ev='';
      for(const s of SECT){if(F.events.has(EV[s[0]])&&all.some(g=>g.post.round===s[0])){ev+=sect(s);moved.add(s[0]);}}
      if(F.events.has('champions')){const t=all.filter(g=>isGotw(g)||/stagg/i.test(gLabel(g.post)||''));
        if(t.length&&!t.every(g=>moved.has(g.post.round)))ev+=fsec('fol-champs','Title games','',`<div class="feat">${t.map(g=>`<section class="feat-card">${card(g)}</section>`).join('')}</div>`);}
      if(ev)html+=`<h3 class="sec fol-h">Your events</h3>`+ev;
    }
    topSlot(top&&fsec('gotw-top',featAlt(top),'',`<section class="gotw"><img class="gotw-badge" src="${featBadge(top)}" alt="${featAlt(top)}"><div class="feat-card">${card(top)}</div></section>`));
    for(const s of SECT)if(!moved.has(s[0]))html+=sect(s);
    if(use||F.on===false)html+=plainToggle(F);
    const errs=[...cards.entries()].filter(([,c])=>c?.error).map(([id,c])=>`${lname(id)}: ${c.error}`);
    if(errs.length)html+=`<p class="conference-error" role="status">${esc(errs.join(' · '))}</p>`;
    if(!all.length)html+=`<p class="conference-note">${$('league').value?'No postseason games for this conference this week. <a href="?">All games</a>':'Loading games…'}</p>`;
    $('board').innerHTML=html;
    for(const d of $('board').querySelectorAll('details.psec,details.fsec:not(.fol-lg)'))d.addEventListener('toggle',()=>setFolded(d.dataset.id,!d.open));
    for(const d of $('board').querySelectorAll('details.fol-lg'))d.addEventListener('toggle',()=>setFolded(d.dataset.id,d.open));  // collapsed by default
    wireFold();wireToggle();snapDecorate();
  }
  function block(id,rs,scoring,games,stats){
    const league=index.leagues[id],groups=pairs(rs,id);let allFinal=true,warning=false;
    if(rs.length!==Object.keys(league.teams).length||groups.some(([,g])=>g.length!==2)||(baseline.pairs?groups.length!==1:groups.length*2!==rs.length))throw Error('Incomplete matchup response');
    const list=[];
    for(const [game,group]of groups){
      const match=group.map(r=>({...r,leagueId:id})),s=S.summarize(match,metadata,baseline,games,stats,scoring,cfg,week<index.week);
      allFinal&&=s.final;warning||=s.incomplete||s.unknown||(s.started&&!s.final&&s.missing);
      list.push({id,game,match,s,o:oddsRow(id,match[0].roster_id,match[1].roster_id)});
    }
    return {games:list,allFinal,warning};
  }
  const lname=id=>index.leagues[id].label||index.leagues[id].name;
  // Follows first (CW, 2026-11-14; todo-games-follows.md). The notification picks saved on this device
  // (app.html -> localStorage "ncaa180.push": {follows:[{kind,key}]}) decide what comes first:
  // followed teams, followed conferences, followed events, then featured games, then everything else.
  // Keys: team "ncaa180|<conf>:<roster>", league "ncaa180|<conf>", event "ncaa180|<event>".
  function fol(){
    let f=[];try{const st=JSON.parse(localStorage.getItem('ncaa180.push')||'{}');if(Array.isArray(st.follows))f=st.follows;}catch(e){}
    const tail=k=>String(k).split('|').slice(1).join('|');
    const teams=new Set(f.filter(x=>x.kind==='team').map(x=>tail(x.key))),leagues=f.filter(x=>x.kind==='league').map(x=>tail(x.key));
    const events=new Set(f.filter(x=>x.kind==='event').map(x=>tail(x.key)));
    // My team; a device with team follows but no pick uses its first followed team (same rule as app.js,
    // which may load after this script).
    let mine='';try{const st=JSON.parse(localStorage.getItem('ncaa180.push')||'{}'),k=st.myTeam||(f.find(x=>x.kind==='team')||{}).key;if(k)mine=tail(k);}catch(e){}
    let on=true;try{on=localStorage.getItem('sb-follows-first')!=='0';}catch(e){}
    const app=matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;
    return {teams,leagues,events,on,app,mine,none:!teams.size&&!leagues.length&&!mine};
  }
  const tkey=(lid,rid)=>`${lname(lid)}:${rid}`;
  const hasTeam=(g,T)=>g.match.some(r=>T.has(tkey(r.leagueId,r.roster_id)));
  const leagueIdOf=label=>Object.keys(index.leagues).find(id=>lname(id)===label);
  const nG=n=>`${n} game${n===1?'':'s'}`;
  function liveSum(gs){const live=gs.filter(g=>g.s.active).length,fin=gs.filter(g=>g.s.final).length;return [nG(gs.length),live&&`${live} live`,fin&&`${fin} final`].filter(Boolean).join(' · ');}
  function fsec(id,title,small,body){const f=folded();return `<details class="sec-d fsec" data-id="${esc(id)}"${f.has(id)?'':' open'}><summary><h3 class="sec">${title}${small?` <small>${small}</small>`:''}</h3></summary>${body}</details>`;}
  const editLink='<a class="fol-edit" href="app.html">Edit follows</a>';
  // Followed teams: the only follow section with an empty-state message (CW, 2026-11-14).
  function followTeams(F,all,tag){
    if(F.none)return F.app?`<div class="fol-banner">Follow your teams to see them here. <a href="app.html">Choose teams</a></div>`:'';
    // My team's game has its own full board above, so it is left out of these cards; if it was the only
    // followed game, there is no section at all.
    const M=new Set(F.mine?[F.mine]:[]),T=new Set([...F.teams,...M]);
    if(!T.size)return '';
    const gsAll=all.filter(g=>hasTeam(g,T)),gs=gsAll.filter(g=>!hasTeam(g,M));
    if(!gs.length&&gsAll.length)return '';
    const body=gs.length?`<div class="feat">${gs.map(g=>`<section class="feat-card">${tag?tag(g):''}${card(g)}</section>`).join('')}</div>`:`<p class="conference-note">No followed teams playing this week. ${editLink}</p>`;
    return fsec('fol-teams','Your teams',`${gs.length?nG(gs.length)+' · ':''}${editLink}`,body);
  }
  // My team (CW, 2026-11-14): one full game board, the game page itself in an iframe. It lives in
  // #my-board outside #board, because #board is re-rendered on every refresh and moving or rewriting
  // an iframe reloads it. The embedded page refreshes on its own timer.
  function myBoard(F,all,use){
    const g=use&&F.mine?all.find(x=>hasTeam(x,new Set([F.mine]))):null;
    let box=$('my-board');
    if(!box&&!g)return;  // created only once there is a game to show
    if(!box){box=document.createElement('details');box.id='my-board';box.className='sec-d fsec my-board';box.dataset.id='my-team';box.hidden=true;
      box.innerHTML='<summary><h3 class="sec"></h3></summary><iframe title="My team game" loading="lazy" scrolling="no"></iframe>';
      box.open=!folded().has('my-team');box.addEventListener('toggle',()=>setFolded('my-team',!box.open));
      $('board').before(box);
      addEventListener('message',e=>{const fr=box.querySelector('iframe');if(e.source===fr.contentWindow&&e.data?.type==='ncaa180-h')fr.style.height=Math.ceil(e.data.h)+'px';});}
    if(!g){box.hidden=true;return;}
    const q=g.post?{season,week,post:g.post.id,embed:'1'}:{season,week,league:g.id,game:g.game,embed:'1'};
    const src=`scoreboard.html?${new URLSearchParams(q)}`,fr=box.querySelector('iframe');
    const [lab,rid]=[F.mine.slice(0,F.mine.lastIndexOf(':')),F.mine.slice(F.mine.lastIndexOf(':')+1)];
    const name=index.leagues[leagueIdOf(lab)]?.teams?.[rid]?.name||'My team';
    box.querySelector('h3').innerHTML=`My team <small>${esc(name)} · <a class="fol-edit" href="app.html">Change</a></small>`;
    if(fr.getAttribute('src')!==src)fr.setAttribute('src',src);
    box.hidden=false;
  }
  // Game of the Week gets top billing, above My team (CW, 2026-11-14): its own slot before #my-board
  // and #board. Plain HTML, so it is simply rewritten on each paint.
  function topSlot(html){
    let el=$('gotw-slot');
    if(!el){if(!html)return;el=document.createElement('div');el.id='gotw-slot';($('my-board')||$('board')).before(el);}
    el.innerHTML=html||'';
    el.querySelector('details')?.addEventListener('toggle',e=>setFolded('gotw-top',!e.target.open));
  }
  function plainToggle(F){
    if(F.none&&!F.events.size)return '';
    return `<p class="fol-toggle"><label><input type="checkbox" id="fol-first"${F.on?' checked':''}> Show my follows first</label></p>`;
  }
  function wireToggle(){$('fol-first')?.addEventListener('change',e=>{try{localStorage.setItem('sb-follows-first',e.target.checked?'1':'0');}catch(x){}paint(curIds);});}
  let curIds=[];
  // Folded conferences are a per-viewer convenience (this browser only).
  // Collapse / expand all sections (CW, 2026-11-06). One button; label follows the current state.
  const FOLD_SEL='details.conference,details.sec-d';
  const SNAP_SEL=FOLD_SEL+',details.leaders';  // every disclosure on the board gets a Save image button (5.48)
  function foldBar(){return `<div class="fold-bar"><button type="button" id="fold-all" class="fold-all"></button></div>`;}
  function wireFold(){
    const b=$('fold-all');if(!b)return;
    const ds=()=>[...($('gotw-slot')?.querySelectorAll(FOLD_SEL)||[]),...$('board').querySelectorAll(FOLD_SEL),...($('my-board')&&!$('my-board').hidden?[$('my-board')]:[])],label=()=>{b.textContent=ds().some(d=>d.open)?'Collapse all':'Expand all';};
    label();b.addEventListener('click',()=>{const open=!ds().some(d=>d.open);ds().forEach(d=>{d.open=open;});label();});
    ds().forEach(d=>d.addEventListener('toggle',label));
  }
  function folded(){try{return new Set(JSON.parse(localStorage.getItem('sb-folded')||'[]'));}catch(e){return new Set();}}
  function setFolded(id,on){try{const f=folded();on?f.add(id):f.delete(id);localStorage.setItem('sb-folded',JSON.stringify([...f]));}catch(e){}}
  function header(id,c){
    const theme=colors[id]||{},league=index.leagues[id],g=c?.games||[];
    const live=g.filter(x=>x.s.active).length,fin=g.filter(x=>x.s.final).length,under=g.filter(x=>x.s.started&&!x.s.final&&!x.s.active).length;
    const sum=!c?'':live||fin||under?[live&&`${live} live`,under&&`${under} underway`,fin&&`${fin} final`].filter(Boolean).join(' · '):`${g.length} game${g.length===1?'':'s'}`;
    return `<summary><h2 class="${theme.logo?'has-logo':''}" style="background:${esc(theme.background||'#14213a')};color:${esc(theme.text||'#fff')}">${theme.logo?`<span class="lgtag"><img src="${esc(theme.logo)}" alt="${esc(theme.label||league.name)}" onerror="this.parentElement.replaceWith(this.alt)"></span>`:esc(theme.label||league.name)}<span class="csum">${esc(sum)}</span></h2></summary>`;
  }
  function strip(all,ids){
    if(!all.length)return '';
    const live=all.reduce((a,g)=>a+g.s.active,0),started=all.filter(g=>g.s.started).length,fin=all.filter(g=>g.s.final).length;
    let cls='pre',txt;
    if(fin===all.length){cls='fin';txt=`<b>Final</b> All ${all.length} games final · pregame odds kept for reference`;}
    else if(live){cls='live';txt=`<b>● Live</b> ${live} player${live===1?'':'s'} playing · refreshes every 5 minutes`;}
    else if(started){txt=`<b>In progress</b> ${started} game${started===1?' has':'s have'} started${kick.next?` · next kickoff ${esc(kickTxt(kick.next))}`:''}`;}
    else{txt=`<b>Preview</b> Tuesday projections${kick.next?` · first kickoff ${esc(kickTxt(kick.next))}`:''}`;}
    return `<div class="wkstate wk-${cls}">${txt}</div>`;
  }
  function callouts(top){
    if(!baseline||baseline.pairs||!(kick.sunday===null||Date.now()<kick.sunday))return '';
    const odds=baseline.odds.filter(o=>!$('league').value||String(o.LeagueID)===$('league').value);if(!odds.length)return '';
    const gap=o=>Math.abs(Number(o.Proj)-Number(o.OppProj)),wp=o=>Number(o.WinPct);
    const close=odds.reduce((a,o)=>gap(o)<gap(a)?o:a),blow=odds.reduce((a,o)=>gap(o)>gap(a)?o:a);
    const rvr=odds.filter(o=>o.Rank&&o.OppRank).sort((a,b)=>(+a.Rank+ +a.OppRank)-(+b.Rank+ +b.OppRank))[0];
    return `<div class="callouts">${rvr&&!top?`<div><b>Top-ranked matchup</b>#${esc(rvr.Rank)} ${esc(rvr.Team)} vs #${esc(rvr.OppRank)} ${esc(rvr.OppTeam)} · ${esc(pct(wp(rvr)))} / ${esc(pct(100-wp(rvr)))}</div>`:''}<div><b>Closest projected game</b>${esc(close.Team)} vs ${esc(close.OppTeam)} · ${gap(close).toFixed(1)} pts · ${esc(pct(wp(close)))}</div><div><b>Biggest mismatch</b>${esc(blow.Team)} over ${esc(blow.OppTeam)} by ${gap(blow).toFixed(1)} · ${esc(pct(wp(blow)))}</div></div>`;
  }
  function paint(ids){
    if(isPost())return postPaint();
    snapReg.clear();
    const all=ids.flatMap(id=>cards.get(id)?.games||[]),f=folded(),one=!!$('league').value;
    const {rvr,ranked}=rankedSections(all);
    const feat=list=>`<div class="feat">${list.map(g=>`<section class="feat-card">${card(g)}</section>`).join('')}</div>`;
    const open=(()=>{try{return localStorage.getItem('sb-ranked-open')==='1';}catch(e){return false;}})();
    let html=strip(all,ids);curIds=ids;
    const F=fol(),use=F.on&&!one;
    const conf=id=>{const c=cards.get(id);
      return `<details class="conference" data-id="${esc(id)}"${one||!f.has(id)?' open':''} aria-label="${esc(lname(id))}">${header(id,c)}${c?.games?c.games.map(card).join(''):'<p class="conference-note">Loading games…</p>'}${c?.warning?'<p class="conference-note">Some stats, projections or statuses are unavailable; estimates may be incomplete.</p>':''}${c?.error?`<p class="conference-error" role="status">${esc(c.error)}${c.updated?` · last updated ${c.updated.toLocaleTimeString()}`:''}</p>`:''}</details>`;};
    if(!one)html+=foldBar();
    const lgIds=use?F.leagues.map(leagueIdOf).filter(id=>id&&ids.includes(id)):[];
    myBoard(F,all,use);
    if(use){
      html+=followTeams(F,all);
      if(lgIds.length)html+=fsec('fol-leagues','Your conferences',nG(lgIds.length===1?(cards.get(lgIds[0])?.games||[]).length:lgIds.reduce((a,id)=>a+(cards.get(id)?.games||[]).length,0)),`<div class="conference-grid">${lgIds.map(conf).join('')}</div>`);
    }
    const top=all.find(isGotw);
    let fe='';
    topSlot(top&&fsec('gotw-top','Game of the Week','',`<section class="gotw"><img class="gotw-badge" src="${badge()}" alt="Game of the Week"><div class="feat-card">${card(top)}${gotwPick()?.reason?`<p class="gotw-why">${esc(gotwPick().reason)}</p>`:''}</div></section>`));
    fe+=callouts(top);
    if(rvr.length)fe+=`<h3 class="sec">Ranked vs ranked <small>${nG(rvr.length)}</small></h3>${feat(rvr)}`;
    if(ranked.length)fe+=`<details class="sec-d" id="ranked-d"${open?' open':''}><summary><h3 class="sec">Ranked teams in action <small>${nG(ranked.length)}</small></h3></summary>${feat(ranked)}</details>`;
    if(fe)html+=fsec('featured','Featured','',fe);
    const rest=ids.filter(id=>!lgIds.includes(id));
    html+=`<h3 class="sec">${one?'Games':lgIds.length?'Other conferences':'By conference'}</h3><div class="conference-grid">`+rest.map(conf).join('')+'</div>';
    if(!one)html+=plainToggle(F);
    $('board').innerHTML=html;
    for(const d of $('board').querySelectorAll('details.fsec'))d.addEventListener('toggle',()=>setFolded(d.dataset.id,!d.open));
    for(const d of $('board').querySelectorAll('details.conference'))d.addEventListener('toggle',()=>{if(!one)setFolded(d.dataset.id,!d.open);});
    $('ranked-d')?.addEventListener('toggle',e=>{try{localStorage.setItem('sb-ranked-open',e.target.open?'1':'0');}catch(x){}});
    wireFold();wireToggle();snapDecorate();
  }
  async function refresh(){
    if(busy||document.hidden)return;busy=true;clearTimeout(timer);$('refresh').disabled=true;
    const turn=generation,signal=controller.signal,ids=isPost()?postSel().ids:Object.keys(index.leagues).filter(id=>!$('league').value||id===$('league').value).sort((a,b)=>lname(a).localeCompare(lname(b)));
    try{
      const [clock,feed]=await Promise.all([get(`${cfg.api.espn}?dates=${season}&week=${week}&seasontype=2`,signal),get(`${cfg.api.sleeper}/stats/nfl/regular/${season}/${week}`,signal)]);
      if(turn!==generation)return;
      const games=nflGames(clock),stats=C.statsMap(feed);lastGames=games;lastStats=stats;
      if(!feed||typeof feed!=='object')throw Error('NFL statistics are unavailable');
      if(Date.now()-metadataAt>900000){try{const m=await get(`${cfg.data.scoreboard}/${season}/players.json`,signal);if(Object.keys(m).length<100)throw Error('Incomplete metadata');metadata=m;metadataAt=Date.now();}catch(e){if(signal.aborted)throw e;throw Error('Player status file unavailable; last scores retained');}}
      let cursor=0,failed=0;
      async function worker(){while(cursor<ids.length){const id=ids[cursor++];try{
        const [rs,league]=await Promise.all([get(`${cfg.api.sleeper}/league/${id}/matchups/${week}`,signal),settings.has(id)?settings.get(id):get(`${cfg.api.sleeper}/league/${id}`,signal)]);
        if(turn!==generation||signal.aborted)return;
        if(!Object.keys(league.scoring_settings||{}).length)throw Error('Scoring settings missing');settings.set(id,league);
        cards.set(id,isPost()?{rs,scoring:league.scoring_settings,updated:new Date(),allFinal:false}:{...block(id,rs,league.scoring_settings,games,stats),updated:new Date()});
      }catch(e){if(turn!==generation||signal.aborted)return;failed++;cards.set(id,{...cards.get(id),error:`${cards.get(id)?.updated?'STALE — ':'Unavailable — '}${e.message}`});}
      if(turn===generation)paint(ids);}}
      await Promise.all(Array.from({length:Math.min(4,ids.length)},()=>worker()));
      if(turn!==generation||signal.aborted)return;
      failures=failed?failures+1:0;
      const times=ids.map(id=>cards.get(id)?.updated).filter(Boolean);
      loadedAt=Date.now();
      $('updated').textContent=failed?`${ids.length-failed} of ${ids.length} conferences refreshed · see warnings`:`Updated ${new Date().toLocaleTimeString()} · Unofficial · refreshes every 5 minutes until final`;
      $('error').hidden=!failed;$('error').textContent=failed?'Some conferences could not refresh. Last successful scores are retained where available.':'';
      const notFinal=isPost()?postGames().some(g=>!g.s.final):ids.some(id=>!cards.get(id)?.allFinal);
      if(failed||notFinal)schedule(failed?Math.min(cfg.refresh.max_backoff_ms,60000*2**Math.min(failures,5)):cfg.refresh.normal_ms);
      else $('updated').textContent=`Updated ${times.length?new Date(Math.min(...times)).toLocaleTimeString():''} · all games final`;
    }catch(e){if(turn!==generation||signal.aborted)return;failures++;for(const id of ids)cards.set(id,{...cards.get(id),error:`${cards.get(id)?.updated?'STALE — ':''}${e.message}`});paint(ids);$('error').hidden=false;$('error').textContent='Refresh failed. Scores below have not been updated. Use Refresh to retry.';$('updated').textContent='Live data unavailable / stale';schedule(Math.min(cfg.refresh.max_backoff_ms,60000*2**Math.min(failures-1,5)));}
    finally{if(turn===generation){busy=false;$('refresh').disabled=false;$('board').setAttribute('aria-busy','false');}}
  }
  async function select(){
    generation++;const turn=generation;controller?.abort();controller=new AbortController();clearTimeout(timer);busy=false;failures=0;
    const newWeek=Number($('week').value);if(newWeek!==week)cards.clear();week=newWeek;title();
    $('updated').textContent='Loading games…';$('board').setAttribute('aria-busy','true');$('refresh').disabled=true;
    const url=new URL(location.href);url.search=new URLSearchParams({season,week,...($('league').value?{league:$('league').value}:{})});history.replaceState(null,'',url);
    paint(Object.keys(index.leagues).filter(id=>!$('league').value||id===$('league').value).sort((a,b)=>lname(a).localeCompare(lname(b))));
    try{const b=await get(`${cfg.data.scoreboard}/${season}/week-${String(week).padStart(2,'0')}.json`,controller.signal);if(turn!==generation)return;baseline=b;await refresh();}
    catch(e){if(turn!==generation)return;$('error').hidden=false;$('error').textContent=`Unable to load this week's pregame data: ${e.message}`;$('updated').textContent='Unable to load games';$('refresh').disabled=false;}
  }
  try{
    cfg=await get('../config/league.json');index=await get(`${cfg.data.scoreboard}/index.json`);season=Number(params.get('season')||index.season);
    if(season!==index.season)throw Error('Only the active season is available');
    week=Number(params.get('week')||index.week);if(!index.weeks.includes(week))throw Error('No supported baseline for this week');title();
    [metadata,colors]=await Promise.all([get(`${cfg.data.scoreboard}/${season}/players.json`),get(`${cfg.data.scoreboard}/leagues.json`)]);metadataAt=Date.now();
    try{gotw=await get(`${cfg.data.scoreboard}/${season}/game-of-the-week.json`);}catch(e){gotw={};}
    options($('week'),index.weeks.map(w=>[w,ScoreboardCore.weekLabel(cfg,w,true)]),week);  // short label: dropdowns
    options($('league'),[['','All conferences'],...Object.entries(index.leagues).sort((a,b)=>lname(a[0]).localeCompare(lname(b[0]))).map(([id,l])=>[id,colors[id]?.label||l.label||l.name])],index.leagues[params.get('league')]?params.get('league'):'');
    $('chooser').addEventListener('submit',e=>e.preventDefault());for(const id of ['league','week'])$(id).addEventListener('change',select);
    $('refresh').addEventListener('click',select);
    document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(document.hidden){if(busy||timer)pausedHidden=true;generation++;controller?.abort();busy=false;}else if(pausedHidden||Date.now()-loadedAt>60000){pausedHidden=false;select();}});
    await select();
  }catch(e){$('error').hidden=false;$('error').textContent=e.message;$('updated').textContent='Unable to load scoreboard';}
})();
