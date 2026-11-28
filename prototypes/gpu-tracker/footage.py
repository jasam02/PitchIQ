"""The footage switch: how a video was filmed, asked once in the page's Analyze dock ("Footage") instead of model
checkboxes. Each kind of footage turns on the models measured to help it:

- broadcast (a TV production: several cameras, cuts, replays): the ball model trained further on professional
  broadcasts (BROADCAST_BALL_MODEL, BALL_TRACKING.md 5c, 2026-11-17; held-out windows, frames with the ball shown on
  it: the two Barcelona matches 97 of 112 against 89 for the general model, La Liga 78 of 78 against 75, but CAN-ISL
  20 of 47 against 29) with the default player detector, which was trained on broadcast views (the amateur-trained one
  left broadcast unchanged or slightly worse: PLAYER_DETECTOR.md).
- singleCamera (one camera filming the whole pitch: Veo, phone, tripod or pole camera): the general ball model
  (models/ballnet.pt; the broadcast one did worse on the amateur validation sets, 299 of 358 frames against 325) and
  the player detector fine-tuned on amateur footage (PLAYER_DETECTOR.md: 57% -> 84% of the players found on amateur
  footage it never trained on).

The run's settings keep the choice (setting footage) next to what it turned on (ballModel, playerModel): the pipeline
reads those, and a full match's settings fingerprint covers them, so the choice itself changes no fingerprint. A match
resumes with its own stored settings (a broadcast match started before 2026-11-17 keeps ballModel true, the general
model, for all its segments). Settings without a choice keep their own ballModel / playerModel (runs from before the
switch, the command-line tools)."""

BROADCAST_BALL_MODEL = 'models/ballnet_broadcast.pt'   # relative: from the app folder (pipeline.ballnet_file)
FOOTAGE = {'broadcast': {'ballModel': BROADCAST_BALL_MODEL},
           'singleCamera': {'ballModel': True, 'playerModel': True}}
DECIDES = ('ballModel', 'playerModel')   # the settings a choice decides (one it does not turn on is left out)
PROBLEM = 'Footage must be "broadcast" (a TV production) or "singleCamera" (one camera filming the whole pitch: Veo, phone, tripod).'


def apply(settings):
    """A copy of settings with the models its footage choice turns on (the choice decides them: a stale ballModel or
    playerModel is replaced); without a choice (absent, None or empty) a copy without the footage key.
    ValueError for an unknown choice."""
    choice = settings.get('footage') or None
    out = {k: v for k, v in settings.items() if k != 'footage'}
    if choice is None:
        return out
    if not isinstance(choice, str) or choice not in FOOTAGE:
        raise ValueError(PROBLEM)
    for key in DECIDES:
        out.pop(key, None)
    out.update(FOOTAGE[choice])
    out['footage'] = choice
    return out
