"""Kit colour names from the team jersey prototypes the tracker learned (soccer/appearance: 4 grey bins at lightness
.1 / .38 / .65 / .92, then 10 hue bins x 2 brightness levels), so the report can say "Team A (white)".

Measured on CAN-ISL: prototype A has 96% of its mass in the grey bins, most of it the lightest (white); B 92% in the two
red hue bins (9 and 0). Every one of the 33 segments' frames agreed (B's shirts redder than A's in all 33).

Checked on the video of six matches (Dec 14): white shirts average a lightness of .62-.83 in the grey bins (sun, shadow
and creases: Bosnia v Qatar's white was called 'light grey'), navy ones .28-.35 with or without some blue in the hue bins
(PSG's navy and Bosnia's were called 'grey'), and a royal blue kit splits its colour over the light blue and blue bins
(the amateur match's blue team and PSG's blue against Barcelona were not named at all). Hence a white from WHITE_L, a dark
kit below DARK_L (navy when its colour outside the grey bins is mostly blue), a plain kit (no hue holding HUE_PLAIN) read
in the grey bins from GREY_MIN_PLAIN, and the two blue bins read together."""

GREYS = (.1, .38, .65, .92)
HUE_NAMES = ('red', 'orange', 'yellow', 'green', 'green', 'light blue', 'blue', 'purple', 'pink', 'red')
GREY_MIN = .6             # this share of the jersey in the grey bins: a white, grey, dark or black kit ...
GREY_MIN_PLAIN = .5       # ... or this share when no colour holds HUE_PLAIN of it (amateur footage spreads a white kit)
HUE_PLAIN = .25
WHITE_L = .55             # a grey-bin kit this light or lighter is white ...
DARK_L = .45              # ... darker than this a dark kit ...
BLACK_L = .18             # ... and darker than this black
NAVY_MIN = .1             # a dark kit with this share of blue (both blue bins) ...
NAVY_SHARE = .5           # ... making at least this share of its colour outside the grey bins: navy
HUE_MIN = .35             # a colour named needs this share of the jersey


def kit_name(prototype):
    """'white', 'grey', 'dark', 'navy', 'black', 'red', 'blue', 'light blue', ... or None when the prototype is empty or
    unclear (see the module doc)."""
    if not prototype or len(prototype) < 24:
        return None
    h = [float(v) for v in prototype[:24]]
    total = sum(h)
    if total <= 0:
        return None
    names = {}
    for k in range(10):
        names[HUE_NAMES[k]] = names.get(HUE_NAMES[k], 0.0)+h[4+2*k]+h[5+2*k]
    grey_mass = sum(h[:4])
    grey = grey_mass/total
    blue = names['blue']+names['light blue']
    if grey >= GREY_MIN or (grey >= GREY_MIN_PLAIN and max(names.values())/total < HUE_PLAIN):
        light = sum(h[i]*GREYS[i] for i in range(4))/max(grey_mass, 1e-9)
        if light >= WHITE_L:
            return 'white'
        if light >= DARK_L:
            return 'grey'
        if blue/total >= NAVY_MIN and blue >= NAVY_SHARE*(total-grey_mass):
            return 'navy'
        return 'dark' if light >= BLACK_L else 'black'
    if blue >= max(names.values()) and blue/total >= HUE_MIN:
        # a blue kit split over the two blue bins
        members = ('blue', 'light blue')
        name, mass = ('light blue' if names['light blue'] >= 2*names['blue'] else 'blue'), blue
    else:
        name, mass = max(names.items(), key=lambda kv: kv[1])
        members = (name,)
    if mass/total < HUE_MIN:
        return None
    dark = sum(h[4+2*k] for k in range(10) if HUE_NAMES[k] in members)
    bright = sum(h[5+2*k] for k in range(10) if HUE_NAMES[k] in members)
    return f'dark {name}' if dark > 2*bright and name not in ('red',) else name


def team_kits(index_or_result):
    """{'A': name, 'B': name} from a match index ('teams': {'prototypes': {A, B}}) or a run's result ('teams': {a, b})."""
    teams = (index_or_result or {}).get('teams') or {}
    protos = teams.get('prototypes') or {'A': teams.get('a'), 'B': teams.get('b')}
    out = {t: kit_name(protos.get(t)) for t in 'AB'}
    if out['A'] and out['A'] == out['B']:
        return {'A': None, 'B': None}
    return out
