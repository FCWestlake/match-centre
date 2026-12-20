"""Team strength model, match probabilities and season simulation.

Strength: a Poisson goals model per division (attack/defence per team) fitted
with an L2 prior that pulls every team toward average, recency weighting
(half-life HALF_LIFE days) and goals capped at GOAL_CAP so blowouts don't
dominate. League games get a home-field term; neutral sites don't (the feeds
don't flag neutral venues, so every league game is treated as home/away).
"""
import numpy as np
from decimal import Decimal, ROUND_HALF_UP
from scipy.stats import poisson

HALF_LIFE = 75.0
GOAL_CAP = 6
PRIOR = 1.2          # L2 strength on attack/defence (bigger = more shrinkage)
HOME = 0.12          # log-goal home advantage for league fixtures
MAXG = 11


def fit(n_teams, played, today):
    """played: list of dicts with h,a,hs,as,d. Returns (mu, att, dfn)."""
    att = np.zeros(n_teams)
    dfn = np.zeros(n_teams)
    if not played:
        return 0.3, att, dfn
    h = np.array([m["h"] for m in played])
    a = np.array([m["a"] for m in played])
    gh = np.minimum([m["hs"] for m in played], GOAL_CAP).astype(float)
    ga = np.minimum([m["as"] for m in played], GOAL_CAP).astype(float)
    w = 0.5 ** ((today - np.array([m["d"] for m in played])) / HALF_LIFE)
    w = np.clip(w, 0.15, 1.0)
    mu = np.log(max(0.3, (gh * w).sum() + (ga * w).sum()) / (2 * w.sum()))
    for _ in range(60):
        lh = np.exp(mu + HOME + att[h] - dfn[a])
        la = np.exp(mu + att[a] - dfn[h])
        # gradient / curvature for attack
        g_att = np.zeros(n_teams); c_att = np.full(n_teams, PRIOR)
        np.add.at(g_att, h, w * (gh - lh)); np.add.at(c_att, h, w * lh)
        np.add.at(g_att, a, w * (ga - la)); np.add.at(c_att, a, w * la)
        g_att -= PRIOR * att
        att += g_att / c_att
        lh = np.exp(mu + HOME + att[h] - dfn[a])
        la = np.exp(mu + att[a] - dfn[h])
        g_def = np.zeros(n_teams); c_def = np.full(n_teams, PRIOR)
        np.add.at(g_def, a, -w * (gh - lh)); np.add.at(c_def, a, w * lh)
        np.add.at(g_def, h, -w * (ga - la)); np.add.at(c_def, h, w * la)
        g_def -= PRIOR * dfn
        dfn += g_def / c_def
        lh = np.exp(mu + HOME + att[h] - dfn[a])
        la = np.exp(mu + att[a] - dfn[h])
        mu += np.log(((gh + ga) * w).sum() / ((lh + la) * w).sum())
    return float(mu), att, dfn


def rates(mu, att, dfn, h, a, neutral=False):
    hv = 0.0 if neutral else HOME
    return np.exp(mu + hv + att[h] - dfn[a]), np.exp(mu + att[a] - dfn[h])


def outcome_probs(lh, la):
    k = np.arange(MAXG)
    ph, pa = poisson.pmf(k, lh), poisson.pmf(k, la)
    m = np.outer(ph, pa)
    # small draw inflation (youth soccer draws a bit more than Poisson says)
    d = np.trace(m) * 1.08
    hw = np.tril(m, -1).sum(); aw = np.triu(m, 1).sum()
    s = hw + aw + d
    return hw / s, d / s, aw / s


def rating(mu, att, dfn):
    """Goal difference per game vs an average team in the same division, neutral site."""
    base = np.exp(mu)
    return base * np.exp(att) - base * np.exp(-dfn)


def standings(n, matches, teams_subset=None):
    rows = [dict(gp=0, w=0, d=0, l=0, gf=0, ga=0, pts=0) for _ in range(n)]
    for m in matches:
        if m["hs"] is None:
            continue
        for t, gf, ga in ((m["h"], m["hs"], m["as"]), (m["a"], m["as"], m["hs"])):
            r = rows[t]; r["gp"] += 1; r["gf"] += gf; r["ga"] += ga
            if gf > ga: r["w"] += 1; r["pts"] += 3
            elif gf == ga: r["d"] += 1; r["pts"] += 1
            else: r["l"] += 1
    for r in rows:
        r["gd"] = r["gf"] - r["ga"]
        r["ppg"] = float((Decimal(r["pts"]) / Decimal(r["gp"])).quantize(Decimal("0.01"), ROUND_HALF_UP)) if r["gp"] else 0.0
    return rows


def order(rows, idx, by="ppg"):
    """Rank by PPG, then points, goal difference, goals for (ECNL-style); by='pts' ranks on points first."""
    if by == "pts":
        return sorted(idx, key=lambda i: (-rows[i]["pts"], -rows[i]["gd"], -rows[i]["gf"]))
    return sorted(idx, key=lambda i: (-rows[i]["ppg"], -rows[i]["pts"], -rows[i]["gd"], -rows[i]["gf"]))


def simulate(n, matches, mu, att, dfn, groups, sims=20000, seed=7):
    """Monte Carlo the remaining fixtures.

    groups: dict name -> list of team idx to rank within (e.g. districts).
    Returns dict name -> (pos array [sims, len(group)] giving each member's
    finishing position 1..k), plus per-remaining-match outcome codes
    [sims, n_remaining] (0 home win, 1 draw, 2 away win) and the remaining list.
    """
    rng = np.random.default_rng(seed)
    base = standings(n, matches)
    pts0 = np.array([r["pts"] for r in base], float)
    gp0 = np.array([r["gp"] for r in base], float)
    gd0 = np.array([r["gd"] for r in base], float)
    gf0 = np.array([r["gf"] for r in base], float)
    rem = [m for m in matches if m["hs"] is None]
    pts = np.tile(pts0, (sims, 1)); gp = np.tile(gp0, (sims, 1))
    gd = np.tile(gd0, (sims, 1)); gf = np.tile(gf0, (sims, 1))
    codes = np.zeros((sims, len(rem)), np.int8)
    for j, m in enumerate(rem):
        lh, la = rates(mu, att, dfn, m["h"], m["a"])
        xh = rng.poisson(lh, sims); xa = rng.poisson(la, sims)
        hwin = xh > xa; draw = xh == xa
        codes[:, j] = np.where(hwin, 0, np.where(draw, 1, 2))
        pts[:, m["h"]] += 3 * hwin + draw; pts[:, m["a"]] += 3 * (xa > xh) + draw
        gp[:, [m["h"], m["a"]]] += 1
        gd[:, m["h"]] += xh - xa; gd[:, m["a"]] += xa - xh
        gf[:, m["h"]] += xh; gf[:, m["a"]] += xa
    ppg = np.where(gp > 0, pts / np.maximum(gp, 1), 0)
    out = {}
    for name, idx in groups.items():
        idx = np.array(idx)
        # composite sort key: ppg, pts, gd, gf, random tiebreak
        key = (np.round(ppg[:, idx], 4) * 1e9 + pts[:, idx] * 1e6 + (gd[:, idx] + 500) * 1e3
               + gf[:, idx] + rng.random((sims, len(idx))) * 0.5)
        ranks = (-key).argsort(axis=1).argsort(axis=1) + 1
        out[name] = ranks
    exp_pts = pts.mean(axis=0); exp_gp = gp.mean(axis=0)
    return out, codes, rem, exp_pts, exp_gp
