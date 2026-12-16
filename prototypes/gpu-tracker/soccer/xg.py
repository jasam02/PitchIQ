"""PitchIQ's estimated xG: the chance that a shot like this one is scored, from a logistic model fitted to historical
shots (tools/train_xg.py) and stored as plain numbers in a JSON model file (models/xg.json), so the app needs no ML
library to use it. Shown as "PitchIQ estimated xG", never as a provider's (Opta / StatsBomb) value.

Only what is known BEFORE the ball is struck goes in (the place, the situation, how the ball came): never the outcome,
the ball's speed after the strike or where it ended.

Features (one definition here, used by the trainer and the app alike):
    dist       metres from the shot's place to the centre of the goal it is aimed at
    angle      the angle, in radians, the goal mouth (the 7.32 m between the posts) fills seen from that place
    head       1 for a header (or another part of the body that is not a foot), 0 for a foot
    cross      1 when the last pass to the shooter was a cross (from a wide area into the penalty area; a corner too)
    through    1 when that pass was a through ball (read by the trainer, in no tier: the app's through ball is broader)
    rebound    1 when the team had shot in the REBOUND_S before (the ball not won by the other team in between)
    corner     1 when the team had taken a corner in the CORNER_S before (the ball not won by the other team since)
    direct_fk  1 for a shot straight from a free kick
    counter    1 when the shot ended a fast break (read by the trainer, in no tier: the app cannot tell)
Penalties are not modelled: they all share one value, the conversion rate of the training data's penalties.

Tiers: the model file has several fitted models with fewer features each. predict() uses the richest one whose features
are all known for the shot and says which, so a shot whose body part or service is unknown is not given a guess for
them: the tier without that feature was fitted without it, which is the honest average over what it could have been.
The trained file (tools/train_xg.py) has 'full' (with the body part, which the app never knows today), 'context' (the
pass type known: a detected pass, or none because the shooter dribbled or it was a rebound), 'no_service' (no pass found
before the shot: 'none' and 'not seen' cannot be told apart) and 'location'.

Coordinates: metres, x along the length (0 at one goal line), y across (0 one touchline); the goal aimed at is the one
on goal_x (0 or the pitch length), its centre at y = width/2.

FALLBACK (used while no trained model file is installed). A published model, not one PitchIQ fitted: the richest of the
logistic regressions fitted in the Soccermatics course's lesson "Fitting the xG model" (D. Sumpter;
soccermatics.readthedocs.io, lesson 2, plot_xGModelFit), on the 8451 shots of Wyscout's public 2017/18 Premier League
events (headers among them; penalties and direct free kicks not), with these terms of the shot's place on a 105 x 68 m
pitch: Angle (the goal mouth's angle, as here), Distance (to the goal's centre), X (to the goal line), C (to the
pitch's long centre line), X^2, C^2 and Angle*X. The coefficients are copied from the lesson's printed fit. It knows the
place only (no body part, service, defenders or keeper); X is held at FALLBACK_X_MAX at most (its squared term would
make far shots rise again); PitchIQ has not tested it on held-out shots (the lesson printed no held-out check either).
A penalty gets PENALTY_FALLBACK, the low end of the 0.76-0.79 that published providers give (the requirement's range),
until a trained model brings its training data's conversion rate.
"""
import json
import math
from pathlib import Path

GOAL_WIDTH = 7.32
LABEL = 'PitchIQ estimated xG'
DEFAULT_MODEL = Path(__file__).resolve().parent.parent/'models'/'xg.json'
FEATURES = ('dist', 'angle', 'head', 'cross', 'through', 'rebound', 'corner', 'direct_fk', 'counter')
BINARY = ('head', 'cross', 'through', 'rebound', 'corner', 'direct_fk', 'counter')
REBOUND_S = 5.0
CORNER_S = 12.0

_cache = {}

FALLBACK = {
    'name': 'Soccermatics xG model (lesson 2, "Fitting the xG model")',
    'trainedOn': "Wyscout public events, Premier League 2017/18: 8451 shots (penalties and direct free kicks not among them)",
    'source': 'https://soccermatics.readthedocs.io/en/latest/gallery/lesson2/plot_xGModelFit.html',
    'attribution': 'D. Sumpter, Soccermatics course; data: Pappalardo et al. 2019, Wyscout public events (CC BY 4.0)',
    'intercept': 0.5103,
    'coef': {'angle': 0.6338, 'dist': -0.2798, 'x': 0.1243, 'c': -0.0300, 'x2': 0.0014, 'c2': 0.0041, 'angle_x': -0.1251},
}
FALLBACK_X_MAX = 40.0
PENALTY_FALLBACK = 0.76


def geometry(x, y, goal_x, width=68.0):
    """(dist, angle) of a shot from (x, y) at the goal on goal_x: metres to the goal's centre and the angle (radians)
    between the lines to its two posts (0 on the goal line beside the goal, pi on the line between the posts)."""
    dx = abs(float(goal_x)-float(x))
    dy = float(y)-float(width)/2
    dist = math.hypot(dx, dy)
    a1 = math.atan2(dy+GOAL_WIDTH/2, dx)
    a2 = math.atan2(dy-GOAL_WIDTH/2, dx)
    angle = abs(a1-a2)
    if dx < 1e-6 and abs(dy) < GOAL_WIDTH/2:
        angle = math.pi
    return dist, angle


def offsets(x, y, goal_x, width=68.0):
    """(X, C): metres from (x, y) to the goal line on goal_x and to the pitch's long centre line."""
    return abs(float(goal_x)-float(x)), abs(float(y)-float(width)/2)


def fallback(x, y, goal_x, width=68.0):
    """The FALLBACK model's chance for a shot from (x, y) at the goal on goal_x (see the module doc)."""
    X, C = offsets(x, y, goal_x, width)
    X = min(X, FALLBACK_X_MAX)
    dist, angle = geometry(goal_x-math.copysign(X, goal_x-x) if X else goal_x, y, goal_x, width)
    c = FALLBACK['coef']
    z = (FALLBACK['intercept']+c['angle']*angle+c['dist']*dist+c['x']*X+c['c']*C+c['x2']*X*X+c['c2']*C*C
         + c['angle_x']*angle*X)
    return _logistic(z)


def design(name, feats):
    """The design row of one term name (the model file's 'terms') from the base features; None when a base feature the
    term needs is unknown."""
    d, a = feats.get('dist'), feats.get('angle')
    if name == 'angle':
        return a
    if name == 'angle2':
        return None if a is None else a*a
    if name == 'dist':
        return d
    if name == 'logdist':
        return None if d is None else math.log(max(d, .5))
    if name == 'dist_angle':
        return None if d is None or a is None else d*a
    if name in BINARY:
        v = feats.get(name)
        return None if v is None else float(bool(v))
    if name.startswith('head_x_'):
        h, other = feats.get('head'), design(name[len('head_x_'):], feats)
        return None if h is None or other is None else float(bool(h))*other
    raise KeyError(name)


def load(path=None):
    """The model file (cached), or None when there is none (no model trained yet)."""
    p = Path(path) if path else DEFAULT_MODEL
    key = str(p)
    if key not in _cache:
        try:
            _cache[key] = json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            _cache[key] = None
    return _cache[key]


def _logistic(z):
    if z >= 0:
        return 1.0/(1.0+math.exp(-z))
    e = math.exp(z)
    return e/(1.0+e)


def predict(feats, penalty=False, model=None, place=None):
    """{'xg', 'tier', 'features', 'model'} for one shot. feats: the base features (FEATURES), None for an unknown one;
    dist and angle are needed for any tier. place: (x, y, goal_x, width) of the shot, for the FALLBACK when there is no
    trained model. None when the shot has no place."""
    m = model if model is not None else load()
    if not m:
        if penalty:
            return {'xg': PENALTY_FALLBACK, 'tier': 'penalty', 'features': ['penalty'], 'model': 'fallback'}
        if place is None:
            return None
        return {'xg': round(fallback(*place), 3), 'tier': 'location', 'features': ['place'], 'model': 'fallback'}
    if penalty:
        return {'xg': round(float(m['penalty']['xg']), 3), 'tier': 'penalty', 'features': ['penalty'], 'model': 'trained'}
    if feats.get('dist') is None or feats.get('angle') is None:
        return None
    for tier in m['tierOrder']:
        spec = m['tiers'][tier]
        row = [design(term, feats) for term in spec['terms']]
        if any(v is None for v in row):
            continue
        z = float(spec['intercept'])
        for v, mu, sd, c in zip(row, spec['mean'], spec['scale'], spec['coef']):
            z += float(c)*(float(v)-float(mu))/(float(sd) if sd else 1.0)
        return {'xg': round(_logistic(z), 3), 'tier': tier, 'features': [f for f in spec['uses']], 'model': 'trained'}
    return None


def about(model=None):
    """What the page says about the model: its label, data, licence, attribution and held-out scores (or None)."""
    m = model if model is not None else load()
    if not m:
        return {'label': LABEL, 'model': 'fallback', 'name': FALLBACK['name'], 'trainedOn': FALLBACK['trainedOn'],
                'source': FALLBACK['source'], 'attribution': FALLBACK['attribution'], 'licence': None,
                'evaluation': None, 'penalty': {'xg': PENALTY_FALLBACK, 'from': 'the requirement (0.76-0.79), not fitted'},
                'uses': ['the place of the shot'],
                'note': 'A published model of the place of the shot only, used until PitchIQ trains its own; not tested '
                        'on held-out shots by PitchIQ.'}
    return {'label': LABEL, 'model': 'trained', 'name': m.get('name'), 'trainedOn': m.get('trainedOn'), 'licence': m.get('licence'),
            'attribution': m.get('attribution'), 'evaluation': m.get('evaluation'), 'penalty': m.get('penalty'),
            'tiers': {k: v.get('uses') for k, v in (m.get('tiers') or {}).items()}, 'note': trained_note(m)}


def trained_note(m):
    """The page's sentence about a trained model, from its file: the data, the held-out check, what it uses and cannot
    see, and the data's attribution (its licence asks for it)."""
    on = m.get('trainedOn') or {}
    slopes = [((v or {}).get('model') or {}).get('calibrationSlope') for v in ((m.get('evaluation') or {}).get('tiers') or {}).values()]
    slopes = [float(s) for s in slopes if isinstance(s, (int, float))]
    lo, hi = (f'{min(slopes):.2f}', f'{max(slopes):.2f}') if slopes else (None, None)
    check = (f', checked by predicting each competition from a fit on the others (calibration slope '
             f'{lo if lo == hi else lo+" to "+hi}; 1 is ideal)') if slopes else ''
    n = int(on.get('shots') or 0)
    data = (f"Trained by PitchIQ{f' on {n:,} shots' if n else ''}{f' from ' + on['dataset'] if on.get('dataset') else ''}{check}. "
            'It learned from professional football, so in amateur and youth matches chances may be scored more or less '
            'often than it says.')
    pen = (m.get('penalty') or {}).get('xg')
    uses = ('It uses where the shot was struck from and, when the tracker saw them, whether it followed a cross, a rebound '
            'or a corner' + (f'; a penalty is {float(pen):.2f}' if pen is not None else '') + '. It cannot see headers or '
            'through balls, so a header can read high and a shot after a through ball low.')
    credit = ' '.join(x for x in (f"Data: {m['attribution']}" if m.get('attribution') else '',
                                  f"Licence: {m['licence']}." if m.get('licence') else '') if x)
    return ' '.join(x for x in (data, uses, credit) if x)
