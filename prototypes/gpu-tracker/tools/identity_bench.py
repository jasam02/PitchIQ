"""Player Identity V2 measurements with known answers, on a saved full match (read only: nothing is written into the
match folder; the evidence and every output go where --out says).

    python tools/identity_bench.py evidence MATCH_FOLDER --video VIDEO --out DIR
        the match's identity evidence (fullmatch/reid: crops, the match's own appearance model, galleries) into DIR
    python tools/identity_bench.py links MATCH_FOLDER --evidence DIR --data DATA_NPZ [--gaps 0,30,60,120] [--json OUT]
        the link model and the automatic-join rule judged on known answers (below)
    python tools/identity_bench.py fit MATCH,EVIDENCE_DIR,DATA_NPZ [...] [--gaps ...]
        the LINK_V3 weights fitted on several matches pooled (what fullmatch/persons.py ships)

Known answers. Every outfield chain the segment overlaps stitched is one person (the overlap matched the same boxes in
two runs). Each such chain is cut at every one of its boundaries and GAP seconds around each cut are hidden
(fullmatch/persons.fragments' split / gap_cut hook), so the resolver sees pieces separated by gaps of known length,
and every link between two pieces can be judged. Gaps of several lengths are pooled.

Two folds. The match's halves: the link model is fitted on the pieces that begin in one half and judged on the other,
and the same the other way round; an automatic-join rule is chosen on one half and its precision reported on the
other. The scores are persons.Scorer's (role, place, reach, the runs' OSNet look) stacked with the match's own
appearance (fullmatch/reid: the earlier piece's tail against the later piece's head, as a z-score against the match's
certain-different pairs) and the gap.

Limits: the cut chains are players both runs had named at a boundary, so they were on screen there; real junctions
often follow a longer time off camera. Links into fragments the overlaps never joined cannot be judged and are not
counted.
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from fullmatch import persons, reid  # noqa: E402
from fullmatch.reid import crops as cr  # noqa: E402

FEATURES = ('bias', 'base', 'z', 'noLook', 'logGap', 'zLogGap')


def fit_logistic(X, y, l2=1e-2, iters=60):
    """Newton's method on the L2-penalized logistic loss (the bias is penalized too, lightly)."""
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1/(1+np.exp(-np.clip(X @ w, -30, 30)))
        g = X.T @ (p-y)/len(y)+l2*w
        H = (X.T*(p*(1-p))) @ X/len(y)+l2*np.eye(len(w))
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-7:
            break
    return w


def auc(s, y):
    s, y = np.asarray(s, float), np.asarray(y)
    pos, neg = s[y == 1], s[y == 0]
    if not len(pos) or not len(neg):
        return float('nan')
    ranks = np.concatenate([pos, neg]).argsort().argsort()+1
    return float((ranks[:len(pos)].sum()-len(pos)*(len(pos)+1)/2)/(len(pos)*len(neg)))


def features(base, look, gap):
    """The link model's inputs (FEATURES) for one candidate pair."""
    g = math.log(max(gap, .2))
    if look is None:
        return [1.0, base, 0.0, 1.0, g, 0.0]
    z = float(np.clip(look[1], -4.0, 8.0))
    return [1.0, base, z, 0.0, g, z*g]


class Setup:
    """One gap length: the cut fragments, their pieces' galleries and every candidate pair with its features."""

    def __init__(self, index, data, gals, ev, gap_cut):
        split = set()
        for r in index['roster']:
            if r.get('role') == 'PLAYER' and r.get('team') in persons.TEAMS:
                for s in sorted({m[0] for m in r['members']})[1:]:
                    split.add((r['matchId'], s))
        self.frags = frags = persons.fragments(index, data, gals, split=split, gap_cut=gap_cut)
        persons.flag_non_players(frags, data)
        persons.keeper_teams(frags, data)
        pairs = persons.Pairs(frags, data)
        self.scorer = scorer = persons.Scorer(frags, pairs)
        cut = {m for m, _ in split}
        self.chain = {i: f.id.split('~')[0] for i, f in enumerate(frags)}
        self.piece = {i: self.chain[i] in cut for i in range(len(frags))}
        self.gal = self._piece_galleries(ev)
        self.halftime = next((float(p['start']) for p in data.periods if int(p['index']) == 1), float(data.t[-1])/2)
        self.rows = []
        for team in persons.TEAMS:
            ids = [i for i, f in enumerate(frags) if f.team == team and f.role != 'GOALKEEPER' and not f.flag and f.n]
            for z in ids:
                for p in ids:
                    if p == z or not (0 < frags[z].t0-frags[p].t1 <= persons.GAP_MAX_S) or p in scorer.nbr[z]:
                        continue
                    sc = scorer.score(p, z)
                    if sc is None:
                        continue
                    look = self._look(ev, p, z)
                    gap = frags[z].t0-frags[p].t1
                    label = int(self.chain[p] == self.chain[z]) if self.piece[p] and self.piece[z] else None
                    self.rows.append({'p': p, 'z': z, 'team': team, 'x': features(sc[0], look, gap), 'label': label,
                                      'half': int(frags[z].t0 >= self.halftime), 'gap': gap, 'gapCut': gap_cut})

    def _piece_galleries(self, ev):
        rows, emb, keys = ev.rows, ev.emb, ev.keys
        code, t = rows[:, cr.C['code']].astype(np.int64), rows[:, cr.C['time']]
        by_key = defaultdict(list)
        for j in np.flatnonzero(code >= 0):
            by_key[keys[code[j]]].append(j)
        frag_rows = {}
        for i, f in enumerate(self.frags):
            if not f.n:
                continue
            for seg, local in f.members:
                for j in by_key.get(f'{int(seg)}|{local}', []):
                    if f.t0-.5 <= t[j] <= f.t1+.5:
                        frag_rows[j] = i
        return reid.galleries(rows, emb, frag_rows)

    def _look(self, ev, p, z):
        ga, gb = self.gal.get(p), self.gal.get(z)
        if not ga or not gb:
            return None
        s = reid.similarity(ga.get('tail'), gb.get('head'))
        if s is None:
            return None
        return (s,)+ev.scaled(s)


def flow(setup, score_of, half):
    """The places on the given scores; per link between two pieces of the given half: its flow confidence, margin
    (log-odds lead over the best other candidate of either end), gap and whether it is right; and the true
    successions found."""
    frags = setup.frags
    links, true_pairs, found = [], 0, 0
    for team in persons.TEAMS:
        ids = [i for i, f in enumerate(frags) if f.team == team and f.role != 'GOALKEEPER' and not f.flag and f.n and not f.mixed]
        nodes = {i: {'t0': frags[i].t0, 't1': frags[i].t1, 'seconds': frags[i].seconds} for i in ids}
        cand = defaultdict(list)
        for r in setup.rows:
            if r['team'] == team and r['p'] in nodes and r['z'] in nodes:
                cand[r['z']].append((score_of(r), r['p']))
        scores = {}
        for z, lst in cand.items():
            for s, p in sorted(lst, reverse=True)[:persons.PREDECESSORS]:
                scores[(p, z)] = s
        tracks, conf = persons.solve_places(nodes, scores)
        succ = {a: b for tr in tracks for a, b in zip(tr, tr[1:])}
        into, outof = defaultdict(list), defaultdict(list)
        for (p, q), s in scores.items():
            into[q].append((p, s))
            outof[p].append((q, s))
        for a, b in succ.items():
            if not (setup.piece[a] and setup.piece[b]) or int(frags[b].t0 >= setup.halftime) != half:
                continue
            s = scores.get((a, b))
            if s is None:
                continue
            second = max([v for p, v in into[b] if p != a]+[v for q, v in outof[a] if q != b]+[-30.0])
            links.append({'conf': conf.get((a, b), 0.0), 's': s, 'margin': s-second, 'gap': frags[b].t0-frags[a].t1,
                          'ok': setup.chain[a] == setup.chain[b], 'gapCut': None})
        pieces = defaultdict(list)
        for i in ids:
            if setup.piece[i]:
                pieces[setup.chain[i]].append(i)
        for lst in pieces.values():
            lst.sort(key=lambda i: frags[i].t0)
            for a, b in zip(lst, lst[1:]):
                if int(frags[b].t0 >= setup.halftime) == half:
                    true_pairs += 1
                    found += succ.get(a) == b
    return links, true_pairs, found


RULES = [(c, m) for c in (0.0, .8, .9, .95) for m in (1.0, 2.0, 3.0, 4.0, 5.0)]


def choose_rule(links, target=.97, min_links=10):
    """The rule (confidence, margin) with the most links at or above the target precision on these links."""
    best = None
    for c, m in RULES:
        sel = [l for l in links if l['conf'] >= c and l['margin'] >= m]
        if len(sel) < min_links:
            continue
        prec = sum(l['ok'] for l in sel)/len(sel)
        if prec >= target and (best is None or len(sel) > best[2]):
            best = (c, m, len(sel), prec)
    return best


def links_command(args):
    from soccer.moments import data as mdata
    folder = Path(args.match)
    index = json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
    data = mdata.load(args.data)
    gals = persons.galleries(folder, index)
    ev = reid.load(folder, out_dir=args.evidence, with_rows=True)
    if ev is None:
        sys.exit('no identity evidence for this match in ' + args.evidence + ' (run the evidence command first)')
    gaps = [float(g) for g in args.gaps.split(',')]
    setups = {g: Setup(index, data, gals, ev, g) for g in gaps}
    out = {'match': str(folder), 'gaps': gaps, 'features': FEATURES, 'folds': {}}
    for test in (1, 0):
        train = [r for s in setups.values() for r in s.rows if r['label'] is not None and r['half'] != test]
        X = np.array([r['x'] for r in train])
        y = np.array([r['label'] for r in train], float)
        w = fit_logistic(X, y)
        fold = {'weights': dict(zip(FEATURES, np.round(w, 4).tolist())), 'byGap': {}}
        chosen_links, old_links = [], []
        for g, s in setups.items():
            te = [r for r in s.rows if r['label'] is not None and r['half'] == test]
            yt = np.array([r['label'] for r in te])
            new = np.array([np.dot(w, r['x']) for r in te])
            old = np.array([r['x'][1] for r in te])
            res = {'labelled': len(te), 'positives': int(yt.sum()), 'aucOld': round(auc(old, yt), 4), 'aucNew': round(auc(new, yt), 4)}
            for name, fn in (('old', lambda r: r['x'][1]), ('new', lambda r: float(np.dot(w, r['x'])))):
                links, tp, found = flow(s, fn, test)
                res[name] = {'links': len(links), 'right': int(sum(l['ok'] for l in links)), 'truePairs': tp, 'found': int(found)}
                for l in links:
                    l['gapCut'] = g
                (chosen_links if name == 'new' else old_links).extend(links)
            fold['byGap'][str(g)] = res
        fold['links'] = chosen_links
        fold['linksOld'] = old_links
        out['folds'][str(test)] = fold
    # an automatic-join rule chosen on one half's links, judged on the other's
    summary = []
    for test, which in (('1', 'links'), ('0', 'links'), ('1', 'linksOld'), ('0', 'linksOld')):
        other = '0' if test == '1' else '1'
        rule = choose_rule(out['folds'][other][which], target=args.target)
        res = {'scores': 'new' if which == 'links' else 'old', 'testHalf': int(test),
               'rule': None if rule is None else {'confidence': rule[0], 'margin': rule[1],
                                                  'onChosenHalf': f'{round(rule[3]*rule[2])}/{rule[2]}'}}
        if rule is not None:
            by = {}
            for l in out['folds'][test][which]:
                if l['conf'] >= rule[0] and l['margin'] >= rule[1]:
                    k = str(l['gapCut'])
                    by.setdefault(k, [0, 0])
                    by[k][0] += 1
                    by[k][1] += l['ok']
            res['joinedRight'] = {k: f'{v[1]}/{v[0]}' for k, v in sorted(by.items(), key=lambda kv: float(kv[0]))}
            res['truePairs'] = {str(g): out['folds'][test]['byGap'][str(g)]['new']['truePairs'] for g in gaps}
        summary.append(res)
    out['rules'] = summary
    for test in ('1', '0'):
        f = out['folds'][test]
        print(f"test half {test}: weights {f['weights']}")
        for g in gaps:
            r = f['byGap'][str(g)]
            print(f"  gap {g:5.0f} s: labelled {r['labelled']} (+{r['positives']}) AUC old {r['aucOld']:.3f} new {r['aucNew']:.3f}; "
                  f"places old {r['old']['right']}/{r['old']['links']} right, found {r['old']['found']}/{r['old']['truePairs']}; "
                  f"new {r['new']['right']}/{r['new']['links']}, found {r['new']['found']}/{r['new']['truePairs']}")
    for r in summary:
        print('rule chosen on the other half, judged on half', r['testHalf'], ':', json.dumps(r))
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1), encoding='utf-8')


def fit_command(args):
    """One LINK_V3 fitted on the cut chains of several matches pooled (every half, every gap): the weights to ship."""
    from soccer.moments import data as mdata
    X, y, per = [], [], {}
    for spec in args.items:
        match, evidence, data_path = spec.split(',')
        folder = Path(match)
        index = json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
        data = mdata.load(data_path)
        gals = persons.galleries(folder, index)
        ev = reid.load(folder, out_dir=evidence, with_rows=True)
        if ev is None:
            sys.exit('no identity evidence for ' + match)
        n = 0
        for g in [float(v) for v in args.gaps.split(',')]:
            for r in Setup(index, data, gals, ev, g).rows:
                if r['label'] is not None:
                    X.append(r['x'])
                    y.append(r['label'])
                    n += 1
        per[match] = n
    w = fit_logistic(np.array(X), np.array(y, float))
    print('labelled pairs', per, 'positives', int(sum(y)))
    print('LINK_V3 =', {k: round(float(v), 4) for k, v in zip(FEATURES, w)})


def evidence_command(args):
    import time
    started = time.time()

    def say(f, text):
        print(f'{time.time()-started:7.1f}s {f:5.2f} {text}', flush=True)
    ev = reid.build(args.match, args.video, out_dir=args.out, progress=say)
    print(json.dumps({k: v for k, v in ev.meta.items() if k != 'scale'}, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    e = sub.add_parser('evidence')
    e.add_argument('match'), e.add_argument('--video', required=True), e.add_argument('--out', required=True)
    k = sub.add_parser('links')
    k.add_argument('match'), k.add_argument('--evidence', required=True), k.add_argument('--data', required=True)
    k.add_argument('--gaps', default='0,30,60,120'), k.add_argument('--json'), k.add_argument('--target', type=float, default=.97)
    f = sub.add_parser('fit')
    f.add_argument('items', nargs='+', help='MATCH_FOLDER,EVIDENCE_DIR,DATA_NPZ for every match pooled')
    f.add_argument('--gaps', default='0,2,6,10,30,60,120')
    args = ap.parse_args(argv)
    if args.cmd == 'evidence':
        evidence_command(args)
    elif args.cmd == 'fit':
        fit_command(args)
    else:
        links_command(args)


if __name__ == '__main__':
    main()
