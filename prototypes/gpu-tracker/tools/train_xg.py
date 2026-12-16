"""Fit PitchIQ's estimated-xG model (soccer/xg.py) to historical shots and write models/xg.json.

Data: the Wyscout public event data set (Pappalardo et al. 2019, "A public data set of spatio-temporal match events in
soccer competitions", Scientific Data 6:236; figshare collection 10.6084/m9.figshare.c.4415000, licence CC BY 4.0,
which allows use in a product with attribution). The 2017/18 seasons of the five big European leagues, the 2018 World
Cup and Euro 2016. Download events.zip (and tags2name.csv / eventid2name.csv to check the codes) into a folder of its own
and unzip it there; pass that folder as --wyscout. Read it with python -I (untrusted data). (StatsBomb's open data has
shot freeze frames, but its user agreement, 1.2.2, forbids commercial use of the data or of analysis derived from it, so
it is not used here.)

What is fitted. Every open-play shot and direct free-kick shot (penalties apart, shoot-outs and own goals out) with only
what is known before the strike (soccer/xg.py FEATURES). Looking back from the shot over the shooter's team's events in
the same period (an event of the other team other than a duel, a save attempt or a foul ends the look: possession lost):
    dist, angle   the shot's place in metres (metres_of: Wyscout's percentages keep the penalty area, the goal area,
                  the spot and the goal at fixed places whatever the pitch, so they are mapped piecewise between those
                  markings onto a 105 x 68 m pitch; read straight as percentages of 105 x 68 the goal would be 8.2 m
                  wide and the spot 10.5 m out)
    head          the body-part tag (403 head/body; 401 / 402 the feet); never known to the app today
    cross         the team's last pass within LOOK_S was a cross, a free-kick cross or a corner ending in the penalty area
    through       that pass was a 'smart pass' (Wyscout's line-breaking pass; the app's through ball)
    rebound       a shot of the team within REBOUND_S before
    corner        a corner of the team within CORNER_S before
    direct_fk     a free-kick shot (sub-event 33)
The counter-attack tag (1901) is read and reported but not fitted: the app has no counter-attack reading at the shot.
'through' is read and reported but not fitted either: the app's through ball (soccer/events/passes.py pass_type) also
counts any forward pass received in the penalty area, so it flagged 8 of 27 BAR-RMA shots against Wyscout's 5.6% of
shots (an annotator's 'smart pass'); fitted, it would push those shots up by a coefficient learned on a narrower thing,
and it adds little held out (Dec 9, context tier: log loss .2798 with it, .2807 without).
Tiers (soccer/xg.py): 'full' (all), 'context' (no body part), 'no_service' (no body part, no pass type: the app found
no pass before the shot and cannot tell 'none' from 'not seen'), 'location' (dist, angle, direct_fk). The geometric
terms are chosen by leave-one-competition-out log loss on the location tier. A logistic regression: gradient boosting
on the same features scored no better here (Dec 9: log loss .2781 vs .2782, calibration slope 1.019 vs .995).

How it is checked. Leave-one-competition-out: for each of the seven competitions a model fitted on the other six
predicts it; reported per tier, pooled and per competition: log loss, Brier score, ROC AUC, the calibration slope and
intercept (logistic recalibration of the held-out predictions), the expected calibration error over ten equal-count
bins, expected vs actual goals per tenth of predicted xG, beside the base rate, and per situation (byCategory: each
context flag on and off, held-out xG against goals with a 95% interval of the sum, sqrt(sum p(1-p)) * 1.96).
Penalties: one value for every penalty, PENALTY_XG = .76, Wyscout's own fixed penalty xG (dataglossary.wyscout.com/xg;
Opta .79, Hudl-StatsBomb .78). The training data's own penalties are reported beside it, not used: one season, 423 of
582 scored (.727, 95% interval .689-.761: the Premier League's 2017/18 had 21 of 80 saved), a low draw against those
long-run values.

Run:  python -I tools/train_xg.py --wyscout DIR [--out models/xg.json] [--report out.json]
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from soccer import xg as xgm  # noqa: E402

L, W = 105.0, 68.0
LOOK_S = 6.0                 # the last pass before the shot: at most this long before it
REBOUND_S = 5.0
CORNER_S = 12.0
SHOT, FREE_KICK, PASS, DUEL, FOUL, SAVE = 10, 3, 8, 1, 2, 9
SUB_FK_SHOT, SUB_PENALTY, SUB_CORNER, SUB_FK_CROSS, SUB_CROSS, SUB_SMART = 33, 35, 30, 32, 80, 86
TAG_GOAL, TAG_OWN_GOAL, TAG_HEAD, TAG_LEFT, TAG_RIGHT, TAG_COUNTER = 101, 102, 403, 401, 402, 1901
BOX_X = 100*(1-16.5/L)           # Wyscout x of the penalty area's line
BOX_Y = 100*20.16/W              # half the penalty area's width, Wyscout y
PERIODS = {'1H': 0, '2H': 1, 'E1': 2, 'E2': 3, 'P': 4}
# Wyscout's markings (ggsoccer's pitch_wyscout from Wyscout support; mplsoccer's Standardizer): penalty area 16 deep and
# 62 wide, goal area 6 deep and 26 wide, the spot 10 out, the goal 12 wide; their places in metres on 105 x 68
WY_X = (0, 6, 10, 16, 50, 84, 90, 94, 100)
M_X = (0, 5.5, 11, 16.5, 52.5, 88.5, 94, 99.5, 105)
WY_Y = (0, 19, 37, 44, 50, 56, 63, 81, 100)
M_Y = (0, 13.84, 24.84, 30.34, 34, 37.66, 43.16, 54.16, 68)
GEOMETRIES = {'angle+dist': ['angle', 'dist'],
              'angle+logdist': ['angle', 'logdist'],
              'angle+angle2+dist+logdist': ['angle', 'angle2', 'dist', 'logdist'],
              'angle+dist+dist_angle': ['angle', 'dist', 'dist_angle']}
TIERS = {'full': ['head', 'cross', 'rebound', 'corner', 'direct_fk'],
         'context': ['cross', 'rebound', 'corner', 'direct_fk'],
         'no_service': ['rebound', 'corner', 'direct_fk'],
         'location': ['direct_fk']}
TIER_ORDER = ['full', 'context', 'no_service', 'location']
C_REG = 1.0
PENALTY_XG = .76
PENALTY_FROM = "Wyscout's fixed penalty xG (dataglossary.wyscout.com/xg), the training data's provider"
CATEGORIES = ('head', 'cross', 'through', 'rebound', 'corner', 'direct_fk', 'counter')


def metres_of(x, y):
    """(x, y) in metres on a 105 x 68 m pitch of a Wyscout place (percentages), piecewise between the markings."""
    return float(np.interp(x, WY_X, M_X)), float(np.interp(y, WY_Y, M_Y))


def tags(e):
    return {int(t['id']) for t in e.get('tags') or [] if isinstance(t, dict) and 'id' in t}


def _context(evs, k, team, t, period):
    """(cross, through, rebound, corner) of the shot evs[k] from the team's events before it (module doc)."""
    cross = through = rebound = corner = 0
    seen_pass = False
    for j in range(k-1, -1, -1):
        p = evs[j]
        dt = t-float(p.get('eventSec', 0))
        if p.get('matchPeriod') != period or dt > max(LOOK_S, REBOUND_S, CORNER_S):
            break
        pev, psub = int(p.get('eventId', -1)), int(p.get('subEventId') or -1)
        if p.get('teamId') != team:
            if pev in (DUEL, SAVE, FOUL):
                continue
            break                                      # the other team had the ball in between
        if pev == SHOT and dt <= REBOUND_S:
            rebound = 1
        if pev == FREE_KICK and psub == SUB_CORNER and dt <= CORNER_S:
            corner = 1
        if not seen_pass and dt <= LOOK_S and (pev == PASS or (pev == FREE_KICK and psub in (SUB_CORNER, SUB_FK_CROSS, 31))):
            seen_pass = True
            pp = p.get('positions') or []
            end = pp[1] if len(pp) > 1 else None
            in_box = end is not None and float(end['x']) >= BOX_X and abs(float(end['y'])-50) <= BOX_Y
            cross = 1 if psub in (SUB_CROSS, SUB_FK_CROSS, SUB_CORNER) and in_box else 0
            through = 1 if psub == SUB_SMART else 0
    return cross, through, rebound, corner


def shots_of(events, competition):
    """[{competition, match, goal, dist, angle, head, cross, through, rebound, corner, direct_fk, counter}] and the
    penalties' goal flags of one competition's events (time order restored per match and period)."""
    by_match = {}
    for e in events:
        by_match.setdefault(e['matchId'], []).append(e)
    out, pens = [], []
    for mid, evs in by_match.items():
        evs.sort(key=lambda e: (PERIODS.get(e.get('matchPeriod'), 9), float(e.get('eventSec', 0))))
        for k, e in enumerate(evs):
            ev, sub = int(e.get('eventId', -1)), int(e.get('subEventId') or -1)
            if e.get('matchPeriod') == 'P':
                continue
            tg = tags(e)
            if ev == FREE_KICK and sub == SUB_PENALTY:
                pens.append(1 if TAG_GOAL in tg else 0)
                continue
            if not (ev == SHOT or (ev == FREE_KICK and sub == SUB_FK_SHOT)):
                continue
            if TAG_OWN_GOAL in tg:
                continue
            pos = e.get('positions') or []
            if not pos:
                continue
            x, y = float(pos[0]['x']), float(pos[0]['y'])
            if not (0 <= x <= 100 and 0 <= y <= 100):
                continue
            dist, angle = xgm.geometry(*metres_of(x, y), L, W)
            head = 1 if TAG_HEAD in tg else (0 if tg & {TAG_LEFT, TAG_RIGHT} else None)
            cross, through, rebound, corner = _context(evs, k, e.get('teamId'), float(e.get('eventSec', 0)), e.get('matchPeriod'))
            fk = 1 if (ev == FREE_KICK and sub == SUB_FK_SHOT) else 0
            out.append({'competition': competition, 'match': mid, 'goal': 1 if TAG_GOAL in tg else 0, 'dist': dist,
                        'angle': angle, 'head': head, 'cross': 0 if fk else cross, 'through': 0 if fk else through,
                        'rebound': rebound, 'corner': corner, 'direct_fk': fk, 'counter': 1 if TAG_COUNTER in tg else 0})
    return out, pens


def matrix(rows, terms):
    X = np.array([[xgm.design(term, r) for term in terms] for r in rows], float)
    y = np.array([r['goal'] for r in rows], float)
    return X, y


def fit(X, y):
    from sklearn.linear_model import LogisticRegression
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd < 1e-9] = 1.0
    clf = LogisticRegression(C=C_REG, max_iter=2000)
    clf.fit((X-mu)/sd, y)
    return {'mean': mu.tolist(), 'scale': sd.tolist(), 'coef': clf.coef_[0].tolist(), 'intercept': float(clf.intercept_[0])}


def prob(spec, X):
    z = spec['intercept']+((X-np.array(spec['mean']))/np.array(spec['scale'])) @ np.array(spec['coef'])
    return 1/(1+np.exp(-z))


def scores(p, y, tenths=True):
    from sklearn.metrics import roc_auc_score
    p = np.clip(p, 1e-6, 1-1e-6)
    ll = float(-np.mean(y*np.log(p)+(1-y)*np.log(1-p)))
    brier = float(np.mean((p-y)**2))
    auc = float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else None
    lp = np.log(p/(1-p))
    try:
        from sklearn.linear_model import LogisticRegression
        c = LogisticRegression(C=1e6, max_iter=1000).fit(lp.reshape(-1, 1), y)
        slope, inter = float(c.coef_[0][0]), float(c.intercept_[0])
    except Exception:  # noqa: BLE001
        slope = inter = None
    order = np.argsort(p)
    deciles, ece = [], 0.0
    for part in np.array_split(order, 10):
        if len(part):
            deciles.append({'n': int(len(part)), 'meanXg': round(float(p[part].mean()), 4), 'xg': round(float(p[part].sum()), 1),
                            'goals': int(y[part].sum())})
            ece += len(part)/len(p)*abs(float(p[part].mean())-float(y[part].mean()))
    out = {'n': int(len(y)), 'goals': int(y.sum()), 'xg': round(float(p.sum()), 1), 'logLoss': round(ll, 4),
           'brier': round(brier, 4), 'auc': None if auc is None else round(auc, 4),
           'calibrationSlope': None if slope is None else round(slope, 3),
           'calibrationIntercept': None if inter is None else round(inter, 3), 'ece': round(ece, 4)}
    if tenths:
        out['byTenth'] = deciles
    return out


def by_category(rows, p, y):
    """Held-out xG against goals for each context flag on and off: {flag: {on|off: {n, goals, xg, band}}}; band is
    the 95% interval of the summed xG (independent shots)."""
    out = {}
    for k in CATEGORIES:
        part = {}
        for name, val in (('on', 1), ('off', 0)):
            m = np.array([r.get(k) == val for r in rows])
            if not m.any():
                continue
            pk = p[m]
            sd = float(np.sqrt((pk*(1-pk)).sum()))
            part[name] = {'n': int(m.sum()), 'goals': int(y[m].sum()), 'xg': round(float(pk.sum()), 1),
                          'band': [round(float(pk.sum())-1.96*sd, 1), round(float(pk.sum())+1.96*sd, 1)]}
        out[k] = part
    return out


def usable(rows, uses):
    return [r for r in rows if all(r.get(f) is not None for f in uses)]


def loco(rows, terms, comps):
    """Held-out predictions of every competition from a fit on the others: (p, y, base, per-competition rows)."""
    ps, ys, pb, comp = [], [], [], []
    for c in comps:
        tr = [r for r in rows if r['competition'] != c]
        te = [r for r in rows if r['competition'] == c]
        if not te:
            continue
        Xtr, ytr = matrix(tr, terms)
        Xte, yte = matrix(te, terms)
        ps.append(prob(fit(Xtr, ytr), Xte))
        ys.append(yte)
        pb.append(np.full(len(yte), ytr.mean()))
        comp += [c]*len(yte)
    return np.concatenate(ps), np.concatenate(ys), np.concatenate(pb), np.array(comp)


def choose_geometry(rows, comps):
    """The geometric terms with the lowest pooled held-out log loss (location tier)."""
    best = None
    for name, terms in GEOMETRIES.items():
        p, y, _, _ = loco(rows, terms+TIERS['location'], comps)
        ll = scores(p, y, tenths=False)['logLoss']
        if best is None or ll < best[1]:
            best = (name, ll)
    return best


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k/n
    den = 1+z*z/n
    c = (p+z*z/(2*n))/den
    h = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [round(c-h, 3), round(c+h, 3)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--wyscout', required=True, help='folder with the unzipped events_*.json')
    ap.add_argument('--out', default=str(ROOT/'models'/'xg.json'))
    ap.add_argument('--report', default=None)
    a = ap.parse_args()
    started = time.perf_counter()
    rows, pens = [], []
    files = sorted(Path(a.wyscout).rglob('events_*.json'))
    if not files:
        sys.exit(f'no events_*.json under {a.wyscout}')
    for f in files:
        comp = f.stem[len('events_'):]
        r, p = shots_of(json.loads(f.read_text(encoding='utf-8')), comp)
        rows += r
        pens += p
        print(f'{comp}: {len(r)} shots, {sum(x["goal"] for x in r)} goals, {len(p)} penalties', flush=True)
    comps = sorted({r['competition'] for r in rows})
    shares = {k: round(float(np.mean([r[k] == 1 for r in rows])), 3) for k in ('head', 'cross', 'through', 'rebound', 'corner', 'direct_fk', 'counter')}
    print('feature shares', shares, flush=True)
    geo_name, geo_ll = choose_geometry(rows, comps)
    geo = GEOMETRIES[geo_name]
    print(f'geometry: {geo_name} (held-out log loss {geo_ll:.4f})', flush=True)
    evaluation = {'method': 'leave-one-competition-out (each competition predicted by a fit on the other six)',
                  'competitions': comps, 'geometry': geo_name, 'featureShares': shares, 'tiers': {}}
    for tier in TIER_ORDER:
        uses = ['dist', 'angle']+TIERS[tier]
        data = usable(rows, uses)
        p, y, pb, comp = loco(data, geo+TIERS[tier], comps)
        per = {c: scores(p[comp == c], y[comp == c], tenths=False) for c in comps}
        evaluation['tiers'][tier] = {'model': scores(p, y), 'baseRate': scores(pb, y, tenths=False), 'byCompetition': per,
                                     'byCategory': by_category(data, p, y)}
        m = evaluation['tiers'][tier]['model']
        print(f"{tier:10} n {m['n']} LL {m['logLoss']} Brier {m['brier']} AUC {m['auc']} slope {m['calibrationSlope']} "
              f"ECE {m['ece']} xG {m['xg']} goals {m['goals']}", flush=True)
    tiers = {}
    for tier in TIER_ORDER:
        uses = ['dist', 'angle']+TIERS[tier]
        terms = geo+TIERS[tier]
        X, y = matrix(usable(rows, uses), terms)
        tiers[tier] = dict(fit(X, y), terms=terms, uses=uses)
    k, n = int(sum(pens)), len(pens)
    model = {'name': 'pitchiq-xg-wyscout-v2', 'label': xgm.LABEL,
             'trainedOn': {'dataset': 'Wyscout public event data (2017/18 Premier League, La Liga, Serie A, Bundesliga, '
                                      'Ligue 1; World Cup 2018; Euro 2016)', 'shots': len(rows),
                           'goals': int(sum(r['goal'] for r in rows)), 'competitions': comps},
             'licence': 'CC BY 4.0',
             'attribution': 'Pappalardo, L., Cintia, P., Rossi, A. et al. A public data set of spatio-temporal match events in '
                            'soccer competitions. Sci Data 6, 236 (2019). Data by Wyscout.',
             'definitions': {'lookS': LOOK_S, 'reboundS': REBOUND_S, 'cornerS': CORNER_S,
                             'pitch': [L, W]},
             'tierOrder': TIER_ORDER, 'tiers': tiers,
             'penalty': {'xg': PENALTY_XG, 'from': PENALTY_FROM,
                         'trainingData': {'n': n, 'goals': k, 'rate': round(k/n, 3) if n else None, 'ci95': wilson(k, n),
                                          'note': 'one season; reported, not used'}},
             'evaluation': evaluation}
    Path(a.out).write_text(json.dumps(model, indent=1), encoding='utf-8')
    if a.report:
        Path(a.report).write_text(json.dumps(evaluation, indent=1), encoding='utf-8')
    print(f'wrote {a.out} ({round(time.perf_counter()-started, 1)} s); penalties {k}/{n} ci {wilson(k, n)}', flush=True)


if __name__ == '__main__':
    main()
