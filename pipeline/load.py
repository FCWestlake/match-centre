"""Load compact raw league data into a normalized structure.

Raw formats (produced by scraper/collect_*.js):
  tgs.txt : LEAGUE|AGE|team;team;...|matches
  gs.txt  : N1|Girls U16|team~E;team~W;...|matches   (WC lines have no district)
Each match is 6 chars: day(2, base36, days since 2026-08-01) home(1) away(1)
home_goals(1) away_goals(1) — goals are '__' when not yet played.
"""
import datetime as dt
import re
from pathlib import Path

BASE = dt.date(2026, 8, 1)

LEAGUES = {
    "ECNL_G": ("ECNL", "G", "ECNL Girls · Texas Conference"),
    "ECNL_B": ("ECNL", "B", "ECNL Boys · Texas Conference"),
    "RLTX_G": ("ECNL RL", "G", "ECNL RL Girls · Texas"),
    "RLTX_B": ("ECNL RL", "B", "ECNL RL Boys · Texas"),
    "STX_G": ("ECNL RL STXCL", "G", "ECNL RL Girls · STXCL"),
    "STX_B": ("ECNL RL STXCL", "B", "ECNL RL Boys · STXCL"),
    "N1": ("N1", None, "N1 · South District 3 (STXCL)"),
    "WC": ("STXCL WC", None, "STXCL Western Conference"),
    "PRE_B": ("Pre-ECNL", "B", "Pre-ECNL Boys · STXCL · Fall"),
    "PRESP_B": ("Pre-ECNL", "B", "Pre-ECNL Boys · STXCL · Spring"),
    "CTX": ("CTX Premier League", None, "CTX Premier League · Fall 2026"),
}
SOURCES = {
    "ECNL": "https://theecnl.com",
    "ECNL RL": "https://theecnl.com",
    "ECNL RL STXCL": "https://app.athleteone.com/public/event/4261/schedules-standings",
    "N1": "https://system.gotsport.com/org_event/events/54056",
    "STXCL WC": "https://system.gotsport.com/org_event/events/55084",
    "Pre-ECNL": "https://app.athleteone.com/public/event/4331/schedules-standings",
    "CTX Premier League": "https://www.ctxpremierleague.com/",
}
AO_EVENT = {"STX_B": 4261, "STX_G": 4260, "PRE_B": 4331, "PRESP_B": 4514}
AGE_ORDER = ["U11", "U12", "U13", "U14", "U15", "U16", "U17", "U19"]


def day_to_date(d):
    return BASE + dt.timedelta(days=d)


def _matches(s):
    out = []
    for i in range(0, len(s), 6):
        c = s[i:i + 6]
        d, h, a = int(c[0:2], 36), int(c[2], 36), int(c[3], 36)
        if c[4:6] == "__":
            hs = ags = None
        else:
            hs, ags = int(c[4], 36), int(c[5], 36)
        out.append({"d": d, "h": h, "a": a, "hs": hs, "as": ags})
    return out


def load(raw_dir):
    raw = Path(raw_dir)
    divs = []
    for line in filter(None, (raw / "tgs.txt").read_text().strip().split("\n")):
        code, age, teams, ms = line.split("|")
        league, g, title = LEAGUES[code]
        divs.append({
            "id": f"{code}-{age}", "code": code, "league": league, "gender": g,
            "age": age, "group": None, "title": title,
            "teams": [{"name": t, "district": None} for t in teams.split(";")],
            "matches": _matches(ms),
        })
    for line in filter(None, (raw / "gs.txt").read_text().strip().split("\n")):
        code, gname, teams, ms = line.split("|")
        league, _, title = LEAGUES[code]
        g = "G" if gname.startswith("Girls") else "B"
        age = gname.split()[1].replace("U18/19", "U19")
        group = " ".join(gname.split()[2:]) or None
        tl = []
        for t in teams.split(";"):
            name, _, dist = t.partition("~")
            tl.append({"name": name, "district": {"E": "East", "W": "West"}.get(dist)})
        slug = gname.replace("/", "-").replace(" ", "-")
        divs.append({
            "id": f"{code}-{slug}", "code": code, "league": league, "gender": g,
            "age": age, "group": group, "title": title,
            "teams": tl, "matches": _matches(ms),
        })
    ao = raw / "athleteone.txt"
    if ao.exists():
        for line in filter(None, ao.read_text().strip().split("\n")):
            code, age, flight, teams, ms = line.split("|")
            league, g, title = LEAGUES[code]
            dist = "West" if flight.upper().startswith("WEST") else ("East" if flight.upper().startswith("EAST") else None)
            phase = "spring" if flight.isupper() and code.startswith("STX") else None
            divs.append({
                "id": f"{code}-{age}-{flight.replace(' ', '-')}", "code": code, "league": league, "gender": g,
                "age": age, "group": flight if not code.startswith("STX") else f"{dist} district" + (" · spring" if phase else " · fall"),
                "title": title, "phase": phase,
                "teams": [{"name": t, "district": dist if code.startswith("STX") else None} for t in teams.split(";")],
                "matches": _matches(ms.replace(",", "")),
            })
    ctx = raw / "ctx.txt"
    if ctx.exists():
        for line in filter(None, ctx.read_text().strip().split("\n")):
            code, dname, tier, teams, ms = line.split("|")
            head, _, bracket = dname.partition(" CTX ")
            g = head[0]; age = "U" + head[2:].split("/")[0].replace("U", "")
            divs.append({
                "id": "CTX-" + re.sub(r"[^A-Za-z0-9]+", "-", dname).strip("-"), "code": "CTX",
                "league": "CTX Premier League", "gender": g, "age": age,
                "group": "CTX " + bracket + (" (" + head + ")" if "/" in head else ""),
                "title": LEAGUES["CTX"][2], "phase": "fall",
                "teams": [{"name": t, "district": None} for t in teams.split(";")],
                "matches": _matches(ms.replace(",", "")),
            })
    return divs
