"""The identity review (Player Identity V2): the few decisions that connect the most playing time.

The places (fullmatch/persons.py) join a place's holders into one player along its links (ESTIMATE_JOINS). A link
that no evidence made sure (link 'estimate': not you, not a shirt number, not the sub-second rule) is a question for
the user: is the later holder the same player as the one before it in that place? This module ranks those questions:

    priority = the playing time the answer decides (the smaller of the two holders' observed seconds: that much time
               moves out of the player's analytics if they are different) x how undecided the estimate is
               (1 - |2p - 1|, so 50/50 first)

Questions you answered (SAME = a merge, DIFFERENT, NOT SURE: corrections 'merge', 'different', 'unsure') never come
back: a SAME makes the link sure, a DIFFERENT takes the later holder out of that player (the places are solved again
without that link). A card carries what the page shows next to the two holders' reference crops (fullmatch/reid
thumbnails): when each was last / first seen, the gap, the estimate in words, the evidence. Nothing here changes the
people: the answers are corrections, applied by persons.resolve.
"""
LIMIT = 12


def _words(p):
    if p is None:
        return 'no estimate'
    if p >= .8:
        return 'likely the same player'
    if p >= .5:
        return 'possibly the same player'
    return 'unclear'


def cards(snap, limit=LIMIT, numbers=None):
    """The ranked review cards of a match snapshot (fullmatch/intel.snapshot): the estimated links of the places. Two
    holders with different confirmed shirt numbers (the fragments' own, or numbers: {fragment: {'number'}}) are
    never asked about (the places keep them apart already)."""
    if not snap or not snap.get('people'):
        return []
    auto, people, items = snap['auto'], snap['people'], snap.get('items') or []
    frag = auto['fragments']
    person_of = people['person']
    persons = people['people']
    asked = set()
    for c in items:
        if c.get('kind') in ('different', 'unsure', 'merge'):
            a, b = c.get('target'), c.get('other') or c.get('into')
            asked |= {(a, b), (b, a)}
    feats = {}
    for team in ('A', 'B'):
        feats.update((auto['teams'].get(team) or {}).get('feats') or {})

    def seconds(node):
        return sum(float((frag.get(f) or {}).get('seconds') or 0.0) for f in node.get('fragments') or [])

    def number(f):
        if numbers:
            return (numbers.get(f) or {}).get('number')
        v = frag.get(f) or {}
        return v.get('number') if v.get('numberState') == 'confirmed' else None
    out = []
    for team, plist in (people.get('places') or {}).items():
        for place in plist:
            nodes = place.get('nodes') or []
            for j in range(1, len(nodes)):
                prev, node = nodes[j-1], nodes[j]
                if node.get('link', 'estimate') != 'estimate':
                    continue
                a_frag, b_frag = prev['fragments'][-1], node['fragments'][0]
                pa, pb = person_of.get(a_frag), person_of.get(b_frag)
                if pa is None or pb is None or (a_frag, b_frag) in asked:
                    continue
                na, nb = number(a_frag), number(b_frag)
                if na is not None and nb is not None and na != nb:
                    continue
                p = node.get('p')
                undecided = 1.0-abs(2*(p if p is not None else .5)-1.0)
                sa, sb = seconds(prev), seconds(node)
                f = feats.get(f'{a_frag}>{b_frag}') or {}
                out.append({
                    'id': f'{a_frag}>{b_frag}', 'team': team, 'slot': place.get('slot'),
                    'earlier': {'person': pa, 'display': persons[pa]['display'], 'fragment': a_frag,
                                'lastSeen': prev.get('t1'), 'seconds': round(sa, 1)},
                    'later': {'person': pb, 'display': persons[pb]['display'], 'fragment': b_frag,
                              'firstSeen': node.get('t0'), 'seconds': round(sb, 1)},
                    'gapSeconds': None if prev.get('t1') is None or node.get('t0') is None else round(node['t0']-prev['t1'], 1),
                    'estimate': p, 'estimateText': _words(p),
                    'evidence': {k: f.get(k) for k in ('z', 'look2', 'role', 'place', 'reach', 'gap') if f.get(k) is not None},
                    'priority': round(min(sa, sb)*(.25+undecided), 2)})
    out.sort(key=lambda c: -c['priority'])
    return out[:limit]
