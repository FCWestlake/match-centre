"""League rules: districts, promotion/relegation, program tables.

Promotion/relegation (as described by FC Westlake):
  * ECNL RL STXCL and N1 are split into East and West districts of 8.
  * The 8th-placed team in each district is relegated at season end
    (teams finishing below 8th in a larger district are treated as relegated too).
  * STXCL <-> N1 and N1 <-> STXCL Western Conference swap teams.
  * U13 is decided on fall standings only; U14-U18/19 on fall + spring.
Confirmed by FC Westlake (Dec 2026):
  * The district winner in N1 goes up to ECNL RL STXCL.
  * The Bracket A winner in each STXCL WC age group (U13+) goes up to N1.
  * Teams finishing 8th or lower in a district of more than 8 go down.
  * ECNL RL STXCL U14-U17 tables are published as one 16-team table; East/West
    is assigned by geography (Houston area = East; Austin, San Antonio, RGV,
    Corpus Christi, Temple = West), overridable in DISTRICT_OVERRIDES.
"""
from collections import defaultdict
import numpy as np

EAST_KEYS = ["ahfc", "htx", "challenge", "sg1", "imperial", "rise", "houstonians", "mafc",
             "dynamos", "vcf", "cavalry", "texas united", "texas premier", "inwood",
             "madison county", "coastal premier", "rgsa", "psc", "fierce"]
DISTRICT_OVERRIDES = {}   # e.g. {"STX_B-U14|TC Premier SC": "West"}

RELEGATE_FROM = 8
FCW = "westlake"


def guess_district(name):
    n = name.lower()
    return "East" if any(n.startswith(k) or f" {k}" in f" {n}" for k in EAST_KEYS) else "West"


def assign_districts(dv):
    if dv["code"] in ("STX_G", "STX_B"):
        for t in dv["teams"]:
            if t.get("district"):
                t["districtAssumed"] = False
                continue
            key = f'{dv["id"]}|{t["name"]}'
            t["district"] = DISTRICT_OVERRIDES.get(key) or guess_district(t["name"])
            t["districtAssumed"] = key not in DISTRICT_OVERRIDES
    elif dv["code"] == "N1":
        for t in dv["teams"]:
            if not t.get("district"):
                t["district"] = guess_district(t["name"]); t["districtAssumed"] = True


def kind(dv):
    if dv["code"] in ("STX_G", "STX_B"):
        if dv.get("phase") == "spring" and dv["age"] == "U13":
            return "stxcl-u13-spring"
        return "stxcl"
    if dv["code"] == "N1":
        if dv["age"] == "U13":
            return "n1-u13-qual" if (dv["group"] or "").startswith("Qualifier") else "n1-u13-spring"
        return "n1"
    if dv["code"] == "WC":
        return "wc" if dv["age"] in ("U13", "U14", "U15", "U16", "U17", "U19") else "wc-young"
    return None


def groups_for(dv):
    k = kind(dv)
    if k in ("stxcl", "n1", "n1-u13-qual"):
        g = defaultdict(list)
        for i, t in enumerate(dv["teams"]):
            g[t["district"]].append(i)
        return dict(g)
    return {}


def rule_text(dv):
    k = kind(dv)
    if k == "stxcl":
        return ("East and West districts of 8. The 8th-placed team in each district drops to N1 at season end. "
                "Fall and spring results both count. The league publishes one combined table; the district split "
                "used here is confirmed by FC Westlake.")
    if k == "n1":
        return ("East and West districts. The 8th-placed team (and anyone below) in each district drops to the STXCL "
                "Western Conference; the district winner goes up to ECNL RL STXCL. Fall and spring both count.")
    if k == "n1-u13-qual":
        return "U13 placement is decided on fall standings only. This fall qualifier set the spring tiers."
    if k in ("n1-u13-spring", "stxcl-u13-spring"):
        return "U13 placement was decided on fall standings; these spring games don't change it. No results yet."
    if dv["code"] == "CTX":
        return "Fall-only league. Season complete: these are the final fall standings as published by the league."
    if dv["code"].startswith("PRE"):
        return ("Pre-ECNL flights include crossover games against teams from other flights. The table ranks only the "
                "flight's own teams; crossover opponents are listed separately. No promotion or relegation rules applied.")
    if k == "wc":
        return "The Bracket A winner goes up to N1 for next season. Fall season."
    return None


def _cut_probs(ranks_g, members, cond):
    return {m: float(cond(ranks_g[:, j]).mean()) for j, m in enumerate(members)}


def prorel(dv, teams, ranks, codes, rem, today):
    k = kind(dv)
    if k is None or k in ("wc-young", "n1-u13-spring", "stxcl-u13-spring"):
        return None
    res = {"kind": k, "teams": {}, "keyGames": {}}
    groups = groups_for(dv) if k != "wc" else {"all": list(range(len(teams)))}
    for gname, members in groups.items():
        rg = ranks[gname] if gname in ranks else ranks["all"]
        size = len(members)
        rel = _cut_probs(rg, members, lambda r: r >= RELEGATE_FROM) if k in ("stxcl", "n1", "n1-u13-qual") else {}
        if k in ("n1",):
            pro = _cut_probs(rg, members, lambda r: r == 1)
        elif k == "wc" and (dv["group"] or "").endswith("A"):
            pro = _cut_probs(rg, members, lambda r: r == 1)
        else:
            pro = {}
        for j, m in enumerate(members):
            dpos = np.bincount(rg[:, j], minlength=size + 1)[1:] / rg.shape[0]
            cur = sorted(members, key=lambda i: (-teams[i]["ppg"], -teams[i]["pts"], -teams[i]["gd"], -teams[i]["gf"]))
            res["teams"][m] = {
                "district": gname if gname != "all" else None, "size": size,
                "districtPos": cur.index(m) + 1,
                "relegation": round(rel.get(m, 0.0), 3) if rel else None,
                "promotion": round(pro.get(m, 0.0), 3) if pro else None,
                "posDist": [round(float(x), 3) for x in dpos],
            }
            if teams[m]["fcw"]:
                res["keyGames"][m] = key_games(m, j, rg, members, codes, rem, teams, rel, pro, today)
    return res


def key_games(team, j, rg, members, codes, rem, teams, rel, pro, today):
    """Remaining games whose result most changes this team's relegation (or promotion) odds."""
    out = []
    targets = []
    if rel and 0.005 < rel[team] < 0.995:
        targets.append(("relegation", rg[:, j] >= RELEGATE_FROM))
    if pro and 0.005 < pro[team] < 0.995:
        targets.append(("promotion", rg[:, j] == 1))
    mem = set(members)
    for label, ev in targets:
        cand = []
        for jj, m in enumerate(rem):
            if m["h"] not in mem and m["a"] not in mem:
                continue
            c = codes[:, jj]
            pr = []
            for o in (0, 1, 2):
                s = c == o
                pr.append(float(ev[s].mean()) if s.sum() > 200 else None)
            valid = [p for p in pr if p is not None]
            if len(valid) < 2:
                continue
            swing = max(valid) - min(valid)
            freq = [float((c == o).mean()) for o in (0, 1, 2)]
            cand.append({"what": label, "d": m["d"], "h": m["h"], "a": m["a"], "swing": round(swing, 3),
                         "ifHome": pr[0], "ifDraw": pr[1], "ifAway": pr[2], "freq": [round(f, 3) for f in freq],
                         "own": team in (m["h"], m["a"])})
        cand.sort(key=lambda x: -x["swing"])
        for c in cand[:6]:
            for kk in ("ifHome", "ifDraw", "ifAway"):
                if c[kk] is not None:
                    c[kk] = round(c[kk], 3)
            out.append(c)
    return out


# Alternate tables: (base code, new code, title, {age: {name: counted as}})
PROGRAM_VARIANTS = [
    ("RLTX_G", "RLTX_G_SWAP", "ECNL RL Girls · Texas · U13 swapped",
     {"U13": {"FC Westlake White": "FC Westlake Blue", "FC Westlake Blue": "FC Westlake White"}}),
]

PROGRAM_CODES = {"ECNL_G": "ECNL Girls · Texas", "ECNL_B": "ECNL Boys · Texas",
                 "RLTX_G": "ECNL RL Girls · Texas", "RLTX_B": "ECNL RL Boys · Texas"}


# Same program published under two names in different age groups (checked: ages don't overlap).
PROGRAM_ALIASES = {"ECNL_G": {"AHFC": "Albion Hurricanes FC"}}


def program_tables(divs):
    """Combine every age group per program (club name incl. program suffix, e.g. 'FC Westlake White')."""
    out = []
    jobs = [(c, c, t, {}) for c, t in PROGRAM_CODES.items()] + [(b, n, t, s) for b, n, t, s in PROGRAM_VARIANTS]
    for code, out_code, title, swap in jobs:
        ds = sorted([d for d in divs if d["code"] == code], key=lambda d: ["U13", "U14", "U15", "U16", "U17", "U19"].index(d["age"]))
        progs = {}
        for d in ds:
            sched = defaultdict(int)
            for m in d["matches"]:
                sched[m["h"]] += 1; sched[m["a"]] += 1
            for t in d["teams"]:
                pname = PROGRAM_ALIASES.get(code, {}).get(t["name"], t["name"])
                pname = swap.get(d["age"], {}).get(pname, pname)
                p = progs.setdefault(pname, {"name": pname, "fcw": t["fcw"], "gp": 0, "w": 0, "d": 0, "l": 0,
                                                  "gf": 0, "ga": 0, "pts": 0, "ages": {}, "projPts": 0.0, "schedGp": 0, "ratings": []})
                for k in ("gp", "w", "d", "l", "gf", "ga", "pts"):
                    p[k] += t[k]
                p["projPts"] += t["projPts"]; p["schedGp"] += sched[t["i"]]
                p["ratings"].append(t["rating"])
                p["ages"][d["age"]] = {"pos": t["pos"], "of": len(d["teams"]), "ppg": t["ppg"], "div": d["id"], "i": t["i"]}
        rows = []
        for p in progs.values():
            p["gd"] = p["gf"] - p["ga"]
            p["ppg"] = round(p["pts"] / p["gp"], 3) if p["gp"] else 0
            p["projPpg"] = round(p["projPts"] / p["schedGp"], 3) if p["schedGp"] else 0
            p["avgRating"] = round(float(np.mean(p["ratings"])), 2)
            p["nAges"] = len(p["ages"]); del p["ratings"]
            p["projPts"] = round(p["projPts"], 1)
            rows.append(p)
        rows.sort(key=lambda p: (-p["ppg"], -p["pts"], -p["gd"]))
        for i, p in enumerate(rows):
            p["pos"] = i + 1
        proj = sorted(rows, key=lambda p: -p["projPpg"])
        for i, p in enumerate(proj):
            p["projPos"] = i + 1
        out.append({"code": out_code, "title": title, "ages": [d["age"] for d in ds], "rows": rows,
                    "swapped": {a: list(m.keys()) for a, m in swap.items()} or None})
    return out


def coverage_notes():
    return [
        {"league": "ECNL Girls & Boys (Texas Conference)", "status": "live", "source": "theecnl.com (Total Global Sports)"},
        {"league": "ECNL RL Girls & Boys (Texas)", "status": "live", "source": "theecnl.com (Total Global Sports)"},
        {"league": "ECNL RL STXCL U14–U17", "status": "live", "source": "theecnl.com (Total Global Sports)"},
        {"league": "ECNL RL STXCL U13 (spring) & U18/19 (fall districts)", "status": "live", "source": "AthleteOne public schedules (events 4260/4261)"},
        {"league": "Pre-ECNL Boys STXCL (fall & spring)", "status": "live", "source": "AthleteOne public schedules (events 4331/4514)"},
        {"league": "Pre-ECNL Girls", "status": "events", "source": "No league in South Texas; girls play events only (covered with tournaments)"},
        {"league": "N1 STXCL (South District 3)", "status": "live", "source": "GotSport event 54056 (groups with FC Westlake teams)"},
        {"league": "STXCL Western Conference", "status": "live", "source": "GotSport event 55084 (brackets with FC Westlake teams)"},
        {"league": "CTX Premier League (fall, complete)", "status": "final", "source": "ctxpremierleague.com → the league's own published standings (PlayMetrics league pages), used with the league's permission. Club-entered PlayMetrics scores are not used."},
        {"league": "Tournaments & ECNL showcases", "status": "pending", "source": "Next phase: use PlayMetrics team calendars to find events, results from each event's own site"},
    ]
