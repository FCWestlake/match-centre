"""Tournaments and showcases.

Event games come only from each event's own published schedule/results:
  * ECNL / ECNL RL / Pre-ECNL national events, Texas League Cups, STXCL Open Cup,
    Pre-ECNL Texas Cups  -> Total Global Sports / AthleteOne (the ECNL's event platform)
  * Lonestar SC tournaments -> the tournament's public PlayMetrics event pages
  * HTX Houston Youth Cup   -> GotSport event 55130
PlayMetrics club-admin calendars were used only to discover which events teams attended.
"""
import datetime as dt
import re
from collections import defaultdict

RAW = "data/raw"

TGS_EVENTS = {
    4399: ("STXCL Open Cup", "tournament", "Round Rock, TX", "Oct 10–11, 2026"),
    4407: ("ECNL Girls Texas League Cup", "league-cup", "Austin, TX", "Aug 29 – Sep 13, 2026"),
    4408: ("ECNL RL Girls Texas League Cup", "league-cup", "Texas & Oklahoma", "Aug 29 – Nov 1, 2026"),
    4416: ("ECNL Boys Atlanta", "showcase", "Georgia Sports Park, GA", "Sep 11–13, 2026"),
    4417: ("ECNL RL Boys St. Louis", "showcase", "St. Louis, MO", "Sep 11–13, 2026"),
    4418: ("ECNL RL Girls St. Louis", "showcase", "St. Louis, MO", "Sep 11–13, 2026"),
    4419: ("Pre-ECNL Girls Round Rock Friendlies", "showcase", "Round Rock, TX", "Oct 3–4, 2026"),
    4426: ("ECNL Boys Texas Champions Cup", "league-cup", "Texas", "Feb – Mar 2027"),
    4428: ("ECNL Girls Phoenix (Fall)", "showcase", "Reach 11, Phoenix, AZ", "Nov 13–15, 2026"),
    4429: ("ECNL Boys Phoenix", "showcase", "Phoenix & Scottsdale, AZ", "Nov 20–22, 2026"),
    4431: ("Pre-ECNL Girls Texas Cup", "tournament", "Beacon Park, Melissa, TX", "Nov 7–8, 2026"),
    4437: ("Pre-ECNL Boys Texas Cup", "tournament", "Beacon Park, Melissa, TX", "Nov 7–8, 2026"),
    4447: ("ECNL RL Boys Virginia", "showcase", "Richmond, VA", "Nov 20–22, 2026"),
    4448: ("ECNL Boys South Carolina", "showcase", "MESA, Greenville, SC", "Dec 4–6, 2026"),
    4449: ("ECNL RL Girls Arizona", "showcase", "Kino Sports Complex, Tucson, AZ", "Nov 13–15, 2026"),
    4450: ("ECNL RL Boys Arizona", "showcase", "Kino Sports Complex, Tucson, AZ", "Nov 20–22, 2026"),
    4451: ("ECNL RL Girls Florida (Fall)", "showcase", "Naples, FL", "Dec 4–6, 2026"),
    4452: ("ECNL Girls Florida (Fall)", "showcase", "Sanford, FL", "Dec 5–7, 2026"),
    4462: ("ECNL Girls Florida (Winter)", "showcase", "Lakewood Ranch, FL", "Jan 9–11, 2027"),
}
import json as _json, os as _os
_CFG = _os.path.join(_os.path.dirname(__file__), "..", "config", "leagues.json")
TGS_EVENTS.update({int(k): (v["name"], v["kind"], v["place"], v["dates"])
                   for k, v in _json.load(open(_CFG)).get("tgsEvents", {}).items()})
TGS_SOURCE = ("ECNL event results (Total Global Sports)", "https://theecnl.com")

PM_EVENTS = [
    # file, id, name, kind, place, dates, source
    ("pmev/plc_games.txt", "LSC-PLD", "San Antonio Pre-Labor Day Cup", "tournament", "San Antonio, TX", "Aug 29–30, 2026",
     "https://playmetricssports.com/g/leagues/1265-2161-3aebd460/league_view.html"),
    ("pmev/ldc_games.txt", "LSC-LDC", "Austin Labor Day Cup", "tournament", "Austin area, TX", "Sep 4–7, 2026",
     "https://playmetricssports.com/g/leagues/1098-2374-8988d108/league_view.html"),
    ("pmev/bcs_games.txt", "LSC-BCS", "Lonestar Boys College Showcase", "showcase", "Round Rock, TX", "Nov 28–29, 2026",
     "https://playmetricssports.com/g/leagues/1098-2593-6e3a7367/league_view.html"),
    ("pmev/bat_games.txt", "LSC-BAT", "Bat City Cup", "tournament", "Austin area, TX", "Dec 4–6, 2026",
     "https://playmetricssports.com/g/leagues/1098-2731-6d0d0cae/league_view.html"),
    ("pmev/hyc_games.txt", "HTX-HYC", "HTX Houston Youth Cup", "tournament", "The Woodlands, TX", "Aug 22–23, 2026",
     "https://system.gotsport.com/org_event/events/55130"),
]

# Events found on team calendars in PlayMetrics but not yet matched to a published event page.
UNVERIFIED = [
    {"name": "Dallas-area preseason girls event", "dates": "Aug 22–23, 2026", "place": "Veterans Park / Bachman Lake, Dallas area",
     "note": "Found on team calendars; the event's own results page has not been identified yet, so no scores are shown."},
    {"name": "Schertz Labor Day event", "dates": "Sep 5–7, 2026", "place": "Lions Pride Park, Schertz, TX",
     "note": "STXCL WC GU11/GU12 teams. Event page not identified yet; scores not shown."},
    {"name": "Plano girls event", "dates": "Nov 20–22, 2026", "place": "Russell Creek & Carpenter Park, Plano, TX",
     "note": "ECNL RL Girls Blue and White teams vs North Texas clubs. Event page not identified yet; scores not shown."},
]


def norm(name):
    s = name.lower()
    s = re.sub(r"\((txs?|tx)\)", " ", s)
    s = s.replace("fc westlake", " ").replace(" - ", " ")
    s = re.sub(r"\btxs?\b", " ", s)
    s = re.sub(r"[^a-z0-9/ ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def is_fcw(name):
    return "westlake" in name.lower() and "westlake high" not in name.lower()


def _score(s):
    m = re.match(r"^(\d+) - (\d+)$", s or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def load_events():
    events = []
    # --- TGS / AthleteOne
    by_ev = defaultdict(list)
    for line in open(f"{RAW}/events_tgs.txt", encoding="utf-8"):
        p = line.rstrip("\n").split("|")
        if len(p) < 13:
            continue
        ev, when, typ, div, flight, fgid, home, away, hs, as_, hpk, apk, cx = p[:13]
        hs_, as__ = (int(hs), int(as_)) if hs != "" and as_ != "" else (None, None)
        pk = (int(hpk), int(apk)) if hpk != "" and apk != "" else None
        by_ev[int(ev)].append({
            "date": when[:10], "time": when[11:16] if "T00:00" not in when else "",
            "div": div, "flight": flight, "round": "Group play" if typ == "G" else "Bracket",
            "group": fgid or None, "home": home.strip(), "away": away.strip(),
            "hs": hs_, "as": as__, "pk": pk, "venue": cx, "status": "",
        })
    groups = {}
    for line in open(f"{RAW}/events_groups.txt", encoding="utf-8"):
        key, rows = line.rstrip("\n").split("|", 1)
        tab = []
        for r in rows.split(";"):
            n, gp, w, d, l, gf, ga = r.split("~")
            tab.append({"name": n, "gp": int(gp), "w": int(w), "d": int(d), "l": int(l), "gf": int(gf), "ga": int(ga),
                        "pts": 3 * int(w) + int(d)})
        groups[key] = tab
    for ev, games in by_ev.items():
        name, kind, place, dates = TGS_EVENTS.get(ev, (f"ECNL event {ev}", "showcase", games[0]["venue"], ""))
        e = {"id": f"TGS-{ev}", "name": name, "kind": kind, "place": place, "dates": dates,
             "source": TGS_SOURCE[0], "url": TGS_SOURCE[1], "games": games, "groups": {}}
        for g in games:
            if g["group"] and f"{ev}:{g['group']}" in groups:
                e["groups"][g["group"]] = groups[f"{ev}:{g['group']}"]
        events.append(e)
    # --- PlayMetrics event pages and GotSport
    for fn, eid, name, kind, place, dates, url in PM_EVENTS:
        games = []
        for line in open(f"{RAW}/{fn}", encoding="utf-8"):
            line = line.rstrip("\n")
            if not line:
                continue
            div, date, time, gno, rnd, field, home, away, score, pk, status = line.split("|")
            hs, as_ = _score(score)
            pkv = tuple(int(x) for x in pk.split(" - ")) if pk else None
            if status == "Forfeit":
                pkv = None
            games.append({"date": date, "time": time, "div": div, "flight": "", "round": rnd or "Group play",
                          "group": None, "home": home, "away": away, "hs": hs, "as": as_, "pk": pkv,
                          "venue": field, "status": status})
        src = "GotSport (event results)" if "gotsport" in url else "Tournament results (PlayMetrics event pages)"
        events.append({"id": eid, "name": name, "kind": kind, "place": place, "dates": dates,
                       "source": src, "url": url, "games": games, "groups": {}})
    for e in events:
        e["games"].sort(key=lambda g: (g["date"], g["time"]))
        e["start"] = min(g["date"] for g in e["games"])
        e["end"] = max(g["date"] for g in e["games"])
    events.sort(key=lambda e: e["start"])
    return events


ROUND_RANK = {"final": 4, "semi": 3, "quarter": 2, "round 1": 1}


def _round_level(r):
    r = (r or "").lower()
    if "final" in r and "semi" not in r and "quarter" not in r:
        return 4
    if "semi" in r:
        return 3
    if "quarter" in r:
        return 2
    if "round" in r and "group" not in r:
        return 1
    return 0


def team_result(g, team):
    """Result for FCW `team` in game g: (gf, ga, res) where res W/D/L, or None if unplayed."""
    if g["hs"] is None:
        return None
    home = g["home"] == team
    gf, ga = (g["hs"], g["as"]) if home else (g["as"], g["hs"])
    res = "W" if gf > ga else "L" if gf < ga else "D"
    pk = None
    if g["pk"] and gf == ga:
        pf, pa = g["pk"] if home else g["pk"][::-1]
        pk = f"{pf}-{pa}"
        res_ko = "W" if pf > pa else "L"
    else:
        res_ko = res
    return gf, ga, res, res_ko, pk


def finish_for(e, team, games):
    """Best-effort finish label for tournaments."""
    lvl, last = 0, None
    for g in games:
        L = _round_level(g["round"])
        if L >= lvl and L > 0:
            lvl, last = L, g
    if lvl == 4:
        r = team_result(last, team)
        if r:
            return "Champions" if r[3] == "W" else "Finalist"
    if lvl == 3:
        r = team_result(last, team)
        if r and r[3] == "L":
            return "Semifinalist"
        return "Semifinalist"
    if lvl == 2:
        return "Quarterfinalist"
    if lvl == 1:
        return "Knockout round"
    if e["kind"] == "tournament":
        # TGS flight tables
        best = None
        for gid, tab in e["groups"].items():
            for r in tab:
                if r["name"].strip() == team and r["gp"] > 0 and (best is None or r["gp"] > best[1]):
                    best = (tab, r["gp"])
        if best:
            tab = best[0]
            tab2 = sorted(tab, key=lambda r: (-r["pts"], -(r["gf"] - r["ga"]), -r["gf"]))
            pos = [r["name"].strip() for r in tab2].index(team) + 1
            return f"{_ord(pos)} of {len(tab)} in group"
        return "Group stage"
    return None


def _ord(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1:'st',2:'nd',3:'rd'}.get(n % 10,'th')}"


SUFFIX_WORDS = {"white", "blue", "gold", "north", "central", "black", "gray", "grey", "elite", "east", "west",
                "south", "red", "royal", "arsenal", "boca", "juniors", "liverpool", "dortmund", "real", "madrid"}


def parse_team(name):
    """-> (codes, gender, age, suffix-set) for an FC Westlake team name as events publish it."""
    s = name.lower().replace("(txs)", "").replace("(tx)", "")
    s = re.sub(r"\btxs?\b", " ", s)
    g = age = None
    m = re.search(r"\b([bg])\s?(\d{4})(?:/\d{2,4})?", s)
    if m:
        g, age = m.group(1).upper(), 2026 - int(m.group(2))
    else:
        m = re.search(r"\b([bg])u(\d{1,2})\b", s)
        if m:
            g, age = m.group(1).upper(), int(m.group(2))
    if age is not None and age >= 18:
        age = 19
    if "pre-ecnl" in s or "pre ecnl" in s:
        codes = ["PRE_B", "PRESP_B"] if g == "B" else []
    elif "ecnl rl stxcl" in s:
        codes = ["STX_B" if g == "B" else "STX_G"]
    elif "ecnl rl" in s:
        codes = ["RLTX_B" if g == "B" else "RLTX_G"]
    elif "ecnl" in s:
        codes = ["ECNL_B" if g == "B" else "ECNL_G"]
    elif re.search(r"\bn1\b", s):
        codes = ["N1"]
    elif "stxcl wc" in s:
        codes = ["WC"]
    else:
        codes = ["CTX", "WC"]
    words = set(re.findall(r"[a-z]+", s.replace("fc westlake", " "))) & SUFFIX_WORDS
    if g == "B" and age in (11, 12) and "ctx" in codes[0].lower():
        pass
    return codes, g, age, words


def make_matcher(out):
    divs = {d["id"]: d for d in out["divisions"]}
    entries = []
    for k, f in enumerate(out["fcw"]):
        d = divs[f["div"]]
        nm = d["teams"][f["i"]]["name"]
        age = int(re.sub(r"\D", "", d["age"]) or 0)
        words = set(re.findall(r"[a-z]+", nm.lower().replace("fc westlake", " "))) & SUFFIX_WORDS
        entries.append((k, d["code"], d["gender"], age, words, nm))

    def match(name):
        codes, g, age, words = parse_team(name)
        if not codes or g is None:
            return []
        if codes[0] == "CTX":
            # no program in the name: CTX teams carry their age group ("BU12 Gray"); otherwise WC by exact suffix
            full = norm(name)
            ctx = [e for e in entries if e[1] == "CTX" and norm(e[5]) == full]
            if ctx:
                return [e[0] for e in ctx]
            return [e[0] for e in entries if e[1] == "WC" and e[2] == g and e[3] == age and e[4] == words]
        cand = [e for e in entries if e[1] in codes and e[2] == g and e[3] == age]
        exact = [e for e in cand if e[4] == words]
        if exact:
            return [e[0] for e in exact]
        for rel in (lambda a, b: a <= b, lambda a, b: b <= a):
            sub = [e for e in cand if words and e[4] and rel(words, e[4])]
            if len({e[5] for e in sub}) == 1:
                return [e[0] for e in sub]
        return []
    return match


PROGRAM = {"ECNL_B": "ECNL Boys", "ECNL_G": "ECNL Girls", "RLTX_B": "ECNL RL Boys", "RLTX_G": "ECNL RL Girls",
           "STX_B": "ECNL RL STXCL Boys", "STX_G": "ECNL RL STXCL Girls", "N1": "N1", "WC": "STXCL Western Conf.",
           "PRE_B": "Pre-ECNL Boys", "PRESP_B": "Pre-ECNL Boys", "CTX": "CTX Premier League"}


def program_label(name, codes, g, keys, out):
    s = name.lower()
    if keys:
        return PROGRAM[out["divisions_by_id"][out["fcw"][keys[0]]["div"]]["code"]]
    if "pre-ecnl" in s or "elite" in s and g == "G":
        return "Pre-ECNL Girls" if g == "G" else "Pre-ECNL Boys"
    if codes and codes[0] in PROGRAM and codes[0] not in ("CTX",):
        lab = PROGRAM[codes[0]]
        if codes[0] == "N1":
            return "N1"
        return lab
    return "Academy & other"


def build_events(out, today_iso):
    out = dict(out); out["divisions_by_id"] = {d["id"]: d for d in out["divisions"]}
    events = load_events()
    match = make_matcher(out)
    ev_out = []
    unmatched = set()
    for e in events:
        teams = sorted({n for g in e["games"] for n in (g["home"], g["away"]) if is_fcw(n)})
        parts = []
        for t in teams:
            gs = [g for g in e["games"] if t in (g["home"], g["away"])]
            rec = {"w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "gp": 0}
            for g in gs:
                r = team_result(g, t)
                if not r:
                    continue
                gf, ga, res = r[0], r[1], r[2]
                rec["gp"] += 1; rec["gf"] += gf; rec["ga"] += ga
                rec[{"W": "w", "D": "d", "L": "l"}[res]] += 1
            keys = match(t)
            if not keys:
                unmatched.add(t)
            fin = finish_for(e, t, gs) if e["kind"] == "tournament" else None
            if e["kind"] == "league-cup" and any(g["div"] and g.get("flight") == "Finals" for g in gs):
                fin = "Reached finals weekend"
            codes, g_, age_, _ = parse_team(t)
            prog = program_label(t, codes, g_, keys, out)
            upcoming = sum(1 for g in gs if g["hs"] is None and g["date"] >= today_iso)
            unposted = sum(1 for g in gs if g["hs"] is None and g["date"] < today_iso)
            m = re.search(r"\b([BG])(\d{4})", t) or re.search(r"\b([BG])U(\d+)", t)
            parts.append({"team": t, "keys": keys, **rec, "finish": fin, "program": prog,
                          "gender": g_, "age": f"U{age_}" if age_ else None,
                          "upcoming": upcoming, "unposted": unposted})
        ev_out.append({k: v for k, v in e.items() if k != "groups"} | {"teams": parts,
                       "groups": e["groups"]})
    return {"events": ev_out, "unverified": UNVERIFIED, "unmatched": sorted(unmatched)}
