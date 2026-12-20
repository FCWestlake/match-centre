# FC Westlake Match Centre

A PitchGeek-style site for FC Westlake only: standings, results, win chances for every upcoming game,
combined club tables for the Texas conference, and promotion/relegation odds with the key games left.

## How it fits together

```
scraper/collect.mjs  →  data/raw/*.txt  →  pipeline/build.py  →  site/data.json  →  site/index.html
   (league sites)        (compact data)     (model + rules)        (one JSON)          (static page)
```

* **scraper/** reads league websites only. PlayMetrics scores are never used.
  * ECNL, ECNL RL Texas, ECNL RL STXCL U14–U17: Total Global Sports conference schedules.
  * ECNL RL STXCL U13 (spring) and U18/19 (fall districts), Pre-ECNL Boys STXCL: AthleteOne public JSON.
  * N1 STXCL and STXCL Western Conference: GotSport event pages (only groups with an FC Westlake team).
* **config/leagues.json** holds every event/flight id. Update it each August for the new season.
* **pipeline/** fits a goals model per division, simulates the rest of the season 20,000 times,
  applies the promotion/relegation rules and builds the club program tables.
  * `rules.py` → `EAST_KEYS` / `DISTRICT_OVERRIDES` set STXCL East/West where the league publishes one table.
  * `rules.py` → `PROGRAM_ALIASES` merges a program that appears under two names (e.g. AHFC = Albion Hurricanes FC).
* `rules.py` → `PROGRAM_VARIANTS` builds what-if club tables (e.g. ECNL RL Girls with the U13 White/Blue teams swapped).
* **site/** is a static page; host it on GitHub Pages, Cloudflare Pages or the club website.

## Run it

```bash
npm install && pip install numpy scipy
node scraper/collect.mjs              # or: node scraper/collect.mjs tgs athleteone
python3 pipeline/build.py data/raw site/data.json --today 2026-12-20
python3 -m http.server -d site 8000   # open http://localhost:8000
```

`.github/workflows/update.yml` does this every night and deploys to GitHub Pages
(Settings → Pages → Source: GitHub Actions).

## Rules applied (confirmed by FC Westlake)

* ECNL RL STXCL and N1: East and West districts; 8th place (and anyone below in a bigger district) is relegated.
  STXCL ↔ N1 ↔ STXCL Western Conference.
* U13 is decided on fall standings only; U14–U18/19 on fall and spring.
* N1 district winners go up to STXCL; the STXCL WC Bracket A winner goes up to N1.
* STXCL U14–U17 East/West follows club location (the official table is one list); override in `DISTRICT_OVERRIDES`.
* Tables are ranked by points per game, then points, goal difference and goals for. Official tiebreakers
  (e.g. head-to-head) can order tied teams differently.

## Known gaps / next steps

1. **GotSport** sometimes shows a "verify you're human" page to automated clients. The scraper then stops
   that source and keeps the previous data. If it happens often, run the GotSport step from a club computer
   or ask STXCL for a data export.
2. **CTX Premier League** (owned by FC Westlake) and **STXCL** (board approval) have given permission to export
   their data. `scraper/collect.mjs ctx` renders the league's PlayMetrics division pages with Playwright; division ids
   are in `config/leagues.json`. Even simpler for CTX: a league admin can export schedules/results from the
   PlayMetrics admin and drop the file in `data/raw/`. CTX tables rank by points, like the league.
3. **Tournaments and ECNL showcases** (and Pre-ECNL girls events): use PlayMetrics team calendars
   only to find which events each team is entered in, then read results from each event's own site
   (most run on GotSport or AthleteOne). These results also connect leagues, which would allow one
   cross-league rating.

## Tournaments & showcases

`pipeline/events.py` adds every tournament, showcase and league cup to `data.json` (`events`, `unverified`).

- **Discovery:** the PlayMetrics club-admin games calendar, read only. Notes are in `data/raw/pm_event_notes.md`.
- **Scores:** only from each event's own pages. PlayMetrics scores are never used.
  - ECNL / ECNL RL / Pre-ECNL national events, Texas League Cups, STXCL Open Cup and Pre-ECNL Texas Cups come from Total Global Sports (AthleteOne). The raw data is `data/raw/events_tgs.txt` and `events_groups.txt`. Per-event club schedules: `api/Script/get-club-schedules-by-eventID-and-clubID/{event}/3234`; games via `api/Event/get-schedules-by-flight/{event}/{flight}/0`.
  - Lonestar SC tournaments (San Antonio Pre-Labor Day Cup, Austin Labor Day Cup, Boys College Showcase, Bat City Cup) come from the tournament's public PlayMetrics event pages, saved in `data/raw/pmev/*.txt`. PlayMetrics' terms restrict automated collection without written permission. These files were gathered for FC Westlake games only and are **not** in the nightly scraper; get Lonestar's or PlayMetrics' OK before automating them.
  - The HTX Houston Youth Cup comes from GotSport event 55130 (club schedule `?club=7493`).
- **Team matching:** event team names are mapped to league teams by program, gender, birth year and name suffix (`make_matcher`). Teams with no league table (Pre-ECNL girls, U9 academy, U12 STXCL girls) appear on the Tournaments page only.
- **Finish labels:** the round of the last knockout game (a final won on penalties counts as a title). For TGS flight tournaments, the finish is the place in the group from the official results.
- **Still to verify:** Dallas-area girls event (Aug 22–23), Schertz (Sep 5–7) and Plano girls event (Nov 20–22). These are listed without scores until their event pages are found.
