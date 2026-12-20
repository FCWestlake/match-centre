"""Build site data (JSON) from raw league data.

python3 pipeline/build.py data/raw site/data.json --today 2026-12-20
"""
import argparse, datetime as dt, json, re
from collections import defaultdict
import numpy as np

from load import load, BASE, AGE_ORDER, SOURCES, day_to_date
import model as M
import rules as R

CLUB = re.compile(r"westlake", re.I)


def is_fcw(name):
    return bool(CLUB.search(name))


def fmt_date(d):
    x = day_to_date(d)
    return x.isoformat()


def build(raw, today):
    divs = load(raw)
    out_divs, fcw_teams = [], []
    for dv in divs:
        n = len(dv["teams"]); ms = dv["matches"]
        played = [m for m in ms if m["hs"] is not None]
        mu, att, dfn = M.fit(n, played, today)
        rat = M.rating(mu, att, dfn)
        rows = M.standings(n, ms)
        R.assign_districts(dv)
        groups = R.groups_for(dv)
        sim_groups = {"all": list(range(n))}
        sim_groups.update(groups)
        ranks, codes, rem, exp_pts, exp_gp = M.simulate(n, ms, mu, att, dfn, sim_groups)
        apps = [0] * n
        for m in ms:
            apps[m["h"]] += 1; apps[m["a"]] += 1
        if dv["code"].startswith("PRE"):
            core = [t for t in range(n) if apps[t] >= max(apps) / 2]
        else:
            core = list(range(n))
        order_all = M.order(rows, core, "pts" if dv["code"] == "CTX" else "ppg")
        pos_all = {t: i + 1 for i, t in enumerate(order_all)}
        # finishing-position distribution for the whole table
        r_all = ranks["all"]
        teams = []
        for t in range(n):
            tm = dv["teams"][t]
            dist = np.bincount(r_all[:, t], minlength=n + 1)[1:] / r_all.shape[0]
            teams.append({
                "i": t, "name": tm["name"], "district": tm.get("district"),
                "fcw": is_fcw(tm["name"]), **rows[t], "pos": pos_all.get(t), "core": t in pos_all,
                "rating": round(float(rat[t]), 2),
                "projPpg": round(float(exp_pts[t] / exp_gp[t]), 2) if exp_gp[t] else 0,
                "projPts": round(float(exp_pts[t]), 1),
                "posDist": [round(float(x), 3) for x in dist],
            })
        # rating rank within division
        for k, t in enumerate(sorted(range(n), key=lambda i: -rat[i])):
            teams[t]["ratingRank"] = k + 1
        matches = []
        rem_ix = {id(m): j for j, m in enumerate(rem)}
        for m in sorted(ms, key=lambda m: m["d"]):
            lh, la = M.rates(mu, att, dfn, m["h"], m["a"])
            ph, pd, pa = M.outcome_probs(lh, la)
            matches.append({
                "date": fmt_date(m["d"]), "d": m["d"], "h": m["h"], "a": m["a"],
                "hs": m["hs"], "as": m["as"],
                "p": [round(ph, 3), round(pd, 3), round(pa, 3)],
                "xg": [round(float(lh), 2), round(float(la), 2)],
            })
        prorel = R.prorel(dv, teams, ranks, codes, rem, today)
        dv_out = {
            "id": dv["id"], "code": dv["code"], "league": dv["league"], "gender": dv["gender"],
            "age": dv["age"], "group": dv["group"], "title": dv["title"],
            "source": SOURCES.get(dv["league"]),
            "played": len(played), "total": len(ms),
            "teams": teams, "matches": matches, "prorel": prorel,
            "rules": R.rule_text(dv), "phase": dv.get("phase"),
            "final": all(m["d"] < today for m in ms) and len(ms) > 0,
            "unposted": sum(1 for m in ms if m["hs"] is None and m["d"] < today),
        }
        out_divs.append(dv_out)
        for t in teams:
            if t["fcw"]:
                fcw_teams.append({"div": dv["id"], "i": t["i"]})
    programs = R.program_tables(out_divs)
    backtest = backtest_all(divs, today)
    return {
        "generated": dt.datetime.now().isoformat(timespec="minutes"),
        "today": fmt_date(today), "todayD": today,
        "divisions": out_divs, "fcw": fcw_teams, "programs": programs,
        "backtest": backtest,
        "coverage": R.coverage_notes(),
    }


def backtest_all(divs, today):
    """Weekly walk-forward test: predict each week's games from earlier results only."""
    rows = []
    start = (dt.date(2026, 10, 15) - BASE).days
    for dv in divs:
        n = len(dv["teams"])
        pl = sorted([m for m in dv["matches"] if m["hs"] is not None], key=lambda m: m["d"])
        for wk in range(start, today, 7):
            train = [m for m in pl if m["d"] < wk]
            test = [m for m in pl if wk <= m["d"] < wk + 7]
            if len(train) < n or not test:
                continue
            mu, att, dfn = M.fit(n, train, wk)
            for m in test:
                ph, pd, pa = M.outcome_probs(*M.rates(mu, att, dfn, m["h"], m["a"]))
                res = 0 if m["hs"] > m["as"] else (1 if m["hs"] == m["as"] else 2)
                rows.append((ph, pd, pa, res, dv["gender"]))
    if not rows:
        return None
    arr = np.array([r[:4] for r in rows])
    p = arr[:, :3]; res = arr[:, 3].astype(int)
    decided = res != 1
    fav = np.where(p[:, 0] >= p[:, 2], 0, 2)
    acc = float((fav[decided] == res[decided]).mean())
    onehot = np.eye(3)[res]
    brier = float(((p - onehot) ** 2).sum(axis=1).mean())
    # calibration of the favourite's win chance (decided + drawn games)
    favp = np.where(fav == 0, p[:, 0], p[:, 2]); won = (fav == res)
    bins = [(0.3, 0.4), (0.4, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)]
    cal = []
    for lo, hi in bins:
        s = (favp >= lo) & (favp < hi)
        if s.sum() >= 20:
            cal.append({"said": round(float(favp[s].mean()), 3), "happened": round(float(won[s].mean()), 3), "n": int(s.sum())})
    return {"n": len(rows), "decided": int(decided.sum()), "accuracy": round(acc, 3),
            "drawShare": round(float((res == 1).mean()), 3), "brier": round(brier, 3), "calibration": cal,
            "from": "2026-10-15"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("raw"); ap.add_argument("out")
    ap.add_argument("--today", default=dt.date.today().isoformat())
    a = ap.parse_args()
    today = (dt.date.fromisoformat(a.today) - BASE).days
    data = build(a.raw, today)
    import events as EV
    EV.RAW = a.raw
    data.update(EV.build_events(data, a.today))
    data["coverage"].append({"league": "Tournaments & showcases", "status": "live",
                             "source": "Each event's own results: ECNL events (Total Global Sports), Lonestar tournaments (PlayMetrics event pages), HTX (GotSport). Event discovery from PlayMetrics team calendars; scores never taken from PlayMetrics."})
    with open(a.out, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print("divisions", len(data["divisions"]), "fcw teams", len(data["fcw"]), "events", len(data["events"]), "backtest", data["backtest"] and {k: data["backtest"][k] for k in ("n", "accuracy", "brier")})
