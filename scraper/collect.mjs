// Collects league schedules/results into data/raw/*.txt (compact format read by pipeline/load.py).
// Run: node scraper/collect.mjs            (Node 20+, `npm i cheerio`)
// Sources: league websites only (never PlayMetrics scores).
import { writeFileSync, readFileSync, mkdirSync } from 'node:fs';
import * as cheerio from 'cheerio';

const CFG = JSON.parse(readFileSync(new URL('../config/leagues.json', import.meta.url)));
const OUT = new URL('../data/raw/', import.meta.url);
mkdirSync(OUT, { recursive: true });
const BASE = Date.UTC(2026, 7, 1) / 864e5;
const b36 = (n, w) => n.toString(36).padStart(w, '0');
const HEADERS = { 'User-Agent': 'FCWestlakeMatchCentre/1.0 (club stats; contact: webmaster@fcwestlake.org)', Origin: 'https://theecnl.com', Referer: 'https://theecnl.com/' };
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function get(url, json = false) {
  for (let i = 0; i < 3; i++) {
    const r = await fetch(url, { headers: HEADERS });
    if (r.ok) return json ? r.json() : r.text();
    await sleep(1500 * (i + 1));
  }
  throw new Error(`GET ${url} failed`);
}
const enc = (d, h, a, hs, as) => {
  if (h > 35 || a > 35) throw new Error('more than 36 teams in one division');
  const p = hs !== '' && hs != null && as !== '' && as != null;
  return b36(Math.max(0, d), 2) + b36(h, 1) + b36(a, 1) + (p ? b36(+hs, 1) + b36(+as, 1) : '__');
};
const dayOf = s => Math.round(Date.parse(s + ' UTC') / 864e5 - BASE);
const stripTGS = s => s.replace(/\s+[GB]\d{4}(\/\d{2,4})?\b/, '').replace(/\s+(Pre-ECNL STXCL|Pre-ECNL|ECNL RL STXCL|ECNL RL|ECNL)\b/, '').replace(/\s+/g, ' ').trim();
const stripGS = s => s.replace(/\s*\((TX|TXS)\)/g, '').replace(/\s+[GB](U?\d{2}|\d{4}(\/\d{2,4})?)\b/g, '').replace(/\s+(N1|STXCL WC|ECNL RL STXCL)\b/, '').replace(/\s+/g, ' ').trim();

// ---- ECNL / ECNL RL / STXCL via Total Global Sports conference schedules (HTML) ----
async function tgs() {
  const lines = [];
  for (const L of CFG.tgs) {
    for (const [age, flight] of Object.entries(L.flights)) {
      const html = await get(`https://api.athleteone.com/api/Script/get-conference-schedules/${L.org}/${L.season}/${L.event}/${flight}/0`);
      const $ = cheerio.load(html); const tl = [], ti = {}; let ms = '';
      $('tr').slice(1).each((_, tr) => {
        const c = $(tr).children('td'); if (c.length < 4) return;
        const d = dayOf($(c[1]).find('div').first().text().trim());
        const tm = $(c[2]).find('.individual-team-item'); if (tm.length < 2) return;
        const ix = tm.toArray().map(x => { const id = $(x).attr('data-team-id'); if (!(id in ti)) { ti[id] = tl.length; tl.push(stripTGS($(x).text().trim())); } return ti[id]; });
        const sc = $(c[3]).children('div').filter((_, x) => !$(x).attr('class')).toArray().map(x => $(x).text().trim());
        ms += enc(d, ix[0], ix[1], sc[0] ?? '', sc[1] ?? '');
      });
      if (ms) lines.push(`${L.code}|${age}|${tl.join(';')}|${ms}`);
      await sleep(400);
    }
  }
  if (!lines.length) throw new Error('tgs.txt: nothing read; keeping previous data');
  writeFileSync(new URL('tgs.txt', OUT), lines.join('\n') + '\n');
  console.log('tgs', lines.length);
}

// ---- AthleteOne JSON (STXCL U13/U19 district flights, Pre-ECNL STXCL) ----
async function athleteone() {
  const lines = [];
  for (const E of CFG.athleteone) {
    const j = await get(`https://api.athleteone.com/api/Event/get-event-schedule-or-standings-athleteone/${E.event}`, true);
    const divs = [...(j.data.boysDivAndFlightList || []), ...(j.data.girlsDivAndFlightList || [])];
    for (const dv of divs) {
      const age = dv.divisionName.replace(/^[BG]/, '').replace('U18/19', 'U19');
      if (E.ages && !E.ages.includes(age)) continue;
      for (const fl of dv.flightList) {
        const s = await get(`https://api.athleteone.com/api/Event/get-schedules-by-flight/${E.event}/${fl.flightID}/0`, true);
        const ms = (s.data || []).filter(m => m.homeTeam && m.awayTeam);
        const tl = [], ti = {}; const ix = n => { if (!(n in ti)) { ti[n] = tl.length; tl.push(n); } return ti[n]; };
        const e = ms.map(m => enc(Math.round(Date.parse(m.gameDate1 + 'Z') / 864e5 - BASE), ix(m.homeTeam), ix(m.awayTeam), m.hometeamscore, m.awayteamscore));
        if (e.length && (!E.onlyClub || tl.some(n => new RegExp(CFG.club, 'i').test(n))))
          lines.push(`${E.code}|${age}|${fl.flightName}|${tl.map(stripTGS).join(';')}|${e.join(',')}`);
        await sleep(300);
      }
    }
  }
  if (!lines.length) throw new Error('athleteone.txt: nothing read; keeping previous data');
  writeFileSync(new URL('athleteone.txt', OUT), lines.join('\n') + '\n');
  console.log('athleteone', lines.length);
}

// ---- GotSport (N1 STXCL, STXCL Western Conference) ----
// GotSport can show a "verify you're human" page to automated clients. If that happens the run
// fails loudly (instead of publishing empty tables) and the previous gs.txt is kept.
async function gotsport() {
  const lines = [];
  for (const E of CFG.gotsport) {
    const page = await get(`https://system.gotsport.com/org_event/events/${E.event}`);
    if (/verify_captchas/.test(page)) throw new Error('GotSport asked for a human check; keeping previous data');
    const $ = cheerio.load(page); const groups = {};
    $('a[href*="schedules?group="]').each((_, a) => { const id = $(a).attr('href').split('group=')[1]; const nm = $(a).parent().prev().text().trim(); if (nm && nm !== 'Schedule') groups[id] = nm; });
    for (const [gid, gname] of Object.entries(groups)) {
      const html = await get(`https://system.gotsport.com/org_event/events/${E.event}/schedules?group=${gid}&date=All`);
      const $$ = cheerio.load(html); const brackets = {};
      $$('table').each((_, tb) => {
        if (!/PTS/.test($$(tb).find('tr').first().text())) return;
        const head = $$(tb).prevAll().text().match(/(Eastern|Western)\s*$/);
        $$(tb).find('tr a').each((_, a) => { brackets[$$(a).text().trim().replace(/\s*\(TXS\)$/, '')] = head ? head[1] : ''; });
      });
      const tl = [], ti = {}; const ix = n => { if (!(n in ti)) { ti[n] = tl.length; tl.push(n); } return ti[n]; };
      const ms = [];
      $$('table tr').each((_, tr) => {
        const c = $$(tr).children('td').toArray().map(x => $$(x).text().trim().replace(/\s+/g, ' '));
        if (c.length < 6 || !/^\d{4,}$/.test(c[0]) || !c[2] || !c[4]) return;
        const sc = c[3].match(/(\d+)\s*-\s*(\d+)/);
        ms.push(enc(dayOf(c[1].replace(/\s+\d+:\d+.*$/, '')), ix(c[2]), ix(c[4]), sc ? sc[1] : '', sc ? sc[2] : ''));
      });
      if (!ms.length || (E.onlyClub && !tl.some(n => new RegExp(CFG.club, 'i').test(n)))) continue;
      const names = tl.map(n => stripGS(n) + (E.districts && brackets[n] ? '~' + brackets[n][0] : ''));
      lines.push(`${E.code}|${gname}|${names.join(';')}|${ms.join(',')}`);
      await sleep(800);
    }
  }
  if (!lines.length) throw new Error('gs.txt: nothing read; keeping previous data');
  writeFileSync(new URL('gs.txt', OUT), lines.join('\n') + '\n');
  console.log('gotsport', lines.length);
}

// ---- CTX Premier League (league-published standings on PlayMetrics league pages; FC Westlake owns the league) ----
// Pages are rendered client-side, so this uses Playwright (`npm i playwright && npx playwright install chromium`).
async function ctx() {
  const { chromium } = await import('playwright');
  const C = CFG.ctx; const browser = await chromium.launch(); const page = await browser.newPage({ userAgent: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 FCWestlakeMatchCentre/1.0' });
  const lines = [];
  try {
    for (const id of C.divisions) {
      await page.goto(`https://playmetricssports.com/g/leagues/${C.league}/divisions/${id}/division_view.html`, { waitUntil: 'domcontentloaded', timeout: 60000 });
      try { await page.waitForFunction(() => /#\d+ [A-Z][a-z]{2} \d+/.test(document.body.innerText), null, { timeout: 30000 }); }
      catch { throw new Error(`CTX division ${id}: page never showed its games (blocked or slow); keeping previous data. Page began: ${(await page.evaluate(() => document.body.innerText)).slice(0, 200).replace(/\s+/g, ' ')}`); }
      await page.waitForTimeout(1000);
      const text = await page.evaluate(() => document.body.innerText);
      const L = text.split('\n').map(s => s.trim()).filter(Boolean);
      const k = L.findIndex(l => /^CTX Premier League - /.test(l));
      const tl = [], ti = {}; const ix = n => { if (!(n in ti)) { ti[n] = tl.length; tl.push(n); } return ti[n]; };
      const ms = []; let cur = null, day = null;
      const flush = () => {
        if (cur) { const h = cur.t.find(x => x.s === 'H'), a = cur.t.find(x => x.s === 'A');
          if (h && a && cur.d != null) { const p = /^(Played|Forfeit)$/.test(cur.status); ms.push(enc(cur.d, ix(h.n), ix(a.n), p ? h.g : '', p ? a.g : '')); } }
        cur = null;
      };
      for (let i = 0; i < L.length; i++) {
        const dh = L[i].match(/^[A-Z][a-z]+day, ([A-Z][a-z]+ \d+, \d{4})$/);
        if (dh) { day = dayOf(dh[1]); continue; }
        if (/^#\d+/.test(L[i])) { flush(); cur = { d: day, t: [], status: L[i + 1] }; continue; }
        if (!cur) continue;
        const tm = L[i].match(/^(.*)\s+\((H|A)\)$/);
        if (tm && cur.t.length < 2) cur.t.push({ n: tm[1].trim(), s: tm[2], g: /^\d+$/.test(L[i + 1] || '') ? L[i + 1] : null });
      }
      flush();
      const heads = L.filter(l => /^#\d+/.test(l)).length;
      if (heads !== ms.length) throw new Error(`CTX division ${id}: ${heads} games listed, ${ms.length} parsed`);
      if (ms.length) lines.push(`CTX|${L[k + 1]}|${L[k + 2]}|${tl.join(';')}|${ms.join(',')}`);
    }
  } finally { await browser.close(); }
  if (lines.length !== C.divisions.length) throw new Error(`CTX: only ${lines.length} of ${C.divisions.length} divisions read; keeping previous data`);
  writeFileSync(new URL('ctx.txt', OUT), lines.join('\n') + '\n');
  console.log('ctx', lines.length);
}


// ---- ECNL-run events (showcases, Texas cups, STXCL Open Cup, Pre-ECNL cups) via AthleteOne ----
// Finds every event in the scan range that lists an FC Westlake team, then keeps only FC Westlake games.
async function events() {
  const S = CFG.tgsEventScan, known = CFG.tgsEvents || {}, club = String(CFG.tgsClubId || 3234);
  const found = [];
  for (let e = S.from; e <= S.to; e++) {
    if (S.skip.includes(e)) continue;
    let t = '';
    try { t = await get(`https://api.athleteone.com/api/Script/get-club-schedules-by-eventID-and-clubID/${e}/${club}`); } catch { continue; }
    if (t.includes(`data-club-id="${club}"`)) found.push(e);
    await sleep(150);
  }
  const lines = [], groups = [];
  const s = x => (x ?? '').toString().trim();
  for (const e of found) {
    if (!known[e]) console.warn(`::warning::new ECNL event ${e} with FC Westlake games - add its name to config/leagues.json tgsEvents`);
    const j = await get(`https://api.athleteone.com/api/Event/get-event-schedule-or-standings-athleteone/${e}`, true);
    const fl = [...(j.data.girlsDivAndFlightList || []), ...(j.data.boysDivAndFlightList || [])].flatMap(d => d.flightList).filter(f => f.teamsCount > 0);
    for (const f of fl) {
      const all = (await get(`https://api.athleteone.com/api/Event/get-schedules-by-flight/${e}/${f.flightID}/0`, true)).data || [];
      const mine = all.filter(g => g.homeTeamClubID == club || g.awayTeamClubID == club);
      for (const g of mine) lines.push([e, s(g.gameDate).slice(0, 16), s(g.type)[0], g.division, g.flight, g.flightgroupID ?? '', s(g.homeTeam) || 'TBD', s(g.awayTeam) || 'TBD',
        s(g.hometeamscore), s(g.awayteamscore), s(g.hometeamPKscore), s(g.awayteamPKscore), s(g.complex)].join('|'));
      if (known[e]?.groups && mine.length) {
        const byG = {};
        for (const g of all.filter(g => /group/i.test(g.type || ''))) (byG[g.flightgroupID] ||= []).push(g);
        for (const [gid, gs] of Object.entries(byG)) {
          if (!gs.some(g => g.homeTeamClubID == club || g.awayTeamClubID == club)) continue;
          const t = {};
          const add = (n, f, a) => { n = n.trim(); const r = t[n] ||= { p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0, pts: 0 }; if (f == null || a == null) return;
            r.p++; r.gf += f; r.ga += a; if (f > a) { r.w++; r.pts += 3 } else if (f == a) { r.d++; r.pts++ } else r.l++; };
          for (const g of gs) { add(g.homeTeam, g.hometeamscore, g.awayteamscore); add(g.awayTeam, g.awayteamscore, g.hometeamscore); }
          const rows = Object.entries(t).sort((x, y) => y[1].pts - x[1].pts || (y[1].gf - y[1].ga) - (x[1].gf - x[1].ga) || y[1].gf - x[1].gf);
          groups.push(`${e}:${gid}|` + rows.map(([n, r]) => [n, r.p, r.w, r.d, r.l, r.gf, r.ga].join('~')).join(';'));
        }
      }
      await sleep(250);
    }
  }
  if (!lines.length) throw new Error('no event games found; keeping previous files');
  writeFileSync(new URL('events_tgs.txt', OUT), lines.join('\n') + '\n');
  writeFileSync(new URL('events_groups.txt', OUT), groups.join('\n') + '\n');
  console.log('events', found.length, 'events', lines.length, 'games');
}

const which = process.argv.slice(2);
const jobs = { tgs, athleteone, gotsport, ctx, events };
let failed = 0;
for (const [k, fn] of Object.entries(jobs)) {
  if (which.length && !which.includes(k)) continue;
  if (k === 'ctx' && CFG.ctx.seasonComplete && !which.includes('ctx')) { console.log('ctx: fall season complete, skipped'); continue; }
  try { await fn(); } catch (e) { failed++; console.error(k, 'FAILED:', e.message); }
}
process.exitCode = failed ? 2 : 0;
