"""Shirt numbers as identity evidence (Player Identity V2, PLAYER_IDENTITY_V2.md).

A number is never declared from one image. The chain is:

1. **Readings.** A reader looks at the torso crop of a clean, large, isolated player crop (reid/crops.py samples) and
   gives P(no legible number) and P(number n) for n = 1..99 (two digit heads: tens, which may be blank, and units).
2. **Occasions.** Readings of one fragment less than OCCASION_S apart are one look at the shirt: neighbouring frames
   repeat the same view and are not independent evidence, so however many frames an occasion has it counts once. Its
   number and confidence are those of its clearest reading (the highest probability any of its frames gave a number):
   the best view of a look decides it, and a blurred neighbour does not water it down.
3. **A fragment's number** (and a person's, over all its fragments):
   - CONFIRMED: at least MIN_OCCASIONS confident occasions (>= READ_CONF), at least OCCASION_GAP_S apart, read the
     same number, and confident occasions of any other number are at most OTHER_SHARE of them;
   - CONFLICTED: two numbers each with MIN_OCCASIONS confident occasions (a tracker hand-over inside the fragment, or
     a misread that repeats);
   - POSSIBLE: a single confident occasion, or a number with more support than any other but not confirmed;
   - UNKNOWN: otherwise.
   One low-confidence reading of 3 does not override several strong readings of 8: only confident occasions count,
   and the confirmed number needs a clear majority of them.
4. **Constraints** (fullmatch/persons.py):
   - two fragments of one team with different CONFIRMED numbers are different people, a cannot-link;
   - the same CONFIRMED number on the same team, never seen at the same time and with an appearance not against
     it, joins the two at any gap ('joined by shirt number');
   - a CONFLICTED fragment whose two numbers occupy two separate time spans is reported as a likely hand-over,
     for the review (never split silently).
   Numbers are never compared across teams: both teams often have a number 8.

The reader is pluggable (Reader: version, read(crops) -> probabilities). Its version is stored with every reading,
so readings of different readers are never mixed. Without a reader there are no readings and nothing here changes
the people.
"""
from collections import defaultdict

import numpy as np

OCCASION_S = 2.0        # readings of a fragment closer than this are one occasion
OCCASION_GAP_S = 4.0    # confirming occasions must be at least this far apart
READ_CONF = .9          # an occasion this confident in its number counts as a confident reading
MIN_OCCASIONS = 2       # confident occasions that confirm a number
OTHER_SHARE = .25       # confident occasions of other numbers allowed, as a share of the confirmed number's


def number_probs(legible, tens, units):
    """(N, 100) probabilities from the reader's heads: column 0 = no legible number, column n = number n (1..99).
    legible: (N,) P(a number is legible); tens: (N, 10) over [blank, 1..9]; units: (N, 10) over [0..9]."""
    legible = np.asarray(legible, float).reshape(-1)
    tens, units = np.asarray(tens, float), np.asarray(units, float)
    out = np.zeros((len(legible), 100))
    out[:, 0] = 1.0-legible
    n = np.arange(1, 100)
    t = np.where(n < 10, 0, n//10)        # tens head index: 0 = blank, 1..9
    u = n % 10
    joint = tens[:, t]*units[:, u]
    joint /= np.maximum(joint.sum(1, keepdims=True), 1e-12)
    out[:, 1:] = legible[:, None]*joint
    return out


def occasions(times, probs, occasion_s=OCCASION_S):
    """[(t0, t1, number, confidence, readings)] of one fragment's readings (times sorted with probs)."""
    order = np.argsort(times)
    times, probs = np.asarray(times, float)[order], np.asarray(probs, float)[order]
    groups, cur = [], []
    for k in range(len(times)):
        if cur and times[k]-times[cur[-1]] > occasion_s:
            groups.append(cur)
            cur = []
        cur.append(k)
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        P = probs[g][:, 1:]
        k, j = np.unravel_index(int(np.argmax(P)), P.shape)
        out.append((float(times[g[0]]), float(times[g[-1]]), int(j)+1, float(P[k, j]), len(g)))
    return out


def consensus(occ, read_conf=READ_CONF):
    """{'state', 'number', 'support', 'others', 'possible'} from occasions."""
    conf = [o for o in occ if o[3] >= read_conf]
    by = defaultdict(list)
    for o in conf:
        by[o[2]].append(o)

    def spread(lst):
        """Occasions of a number at least OCCASION_GAP_S apart (greedy in time)."""
        kept = []
        for o in sorted(lst):
            if not kept or o[0]-kept[-1][1] >= OCCASION_GAP_S:
                kept.append(o)
        return kept
    support = {n: len(spread(lst)) for n, lst in by.items()}
    if not support:
        weak = sorted(occ, key=lambda o: -o[3])
        return {'state': 'unknown', 'number': None, 'support': 0, 'others': 0,
                'possible': weak[0][2] if weak and weak[0][3] >= .5 else None}
    ranked = sorted(support.items(), key=lambda kv: -kv[1])
    best, n_best = ranked[0]
    others = sum(v for k, v in support.items() if k != best)
    strong = [k for k, v in support.items() if v >= MIN_OCCASIONS]
    if len(strong) >= 2:
        return {'state': 'conflicted', 'number': None, 'support': n_best, 'others': others,
                'numbers': sorted(strong), 'possible': best}
    if n_best >= MIN_OCCASIONS and others <= OTHER_SHARE*n_best:
        return {'state': 'confirmed', 'number': best, 'support': n_best, 'others': others, 'possible': best}
    return {'state': 'possible', 'number': None, 'support': n_best, 'others': others, 'possible': best}


def fragment_numbers(readings):
    """{fragment: consensus} from readings {fragment: (times, probs)}."""
    return {f: consensus(occasions(t, p)) | {'occasions': len(occasions(t, p))} for f, (t, p) in readings.items() if len(t)}


def hand_over(times, probs):
    """For a conflicted fragment: the time between two numbers' spans when each number's confident occasions lie on
    one side of it, else None."""
    occ = [o for o in occasions(times, probs) if o[3] >= READ_CONF]
    nums = sorted({o[2] for o in occ})
    if len(nums) != 2:
        return None
    a = [o for o in occ if o[2] == nums[0]]
    b = [o for o in occ if o[2] == nums[1]]
    if max(o[1] for o in a) < min(o[0] for o in b):
        return (max(o[1] for o in a)+min(o[0] for o in b))/2
    if max(o[1] for o in b) < min(o[0] for o in a):
        return (max(o[1] for o in b)+min(o[0] for o in a))/2
    return None
