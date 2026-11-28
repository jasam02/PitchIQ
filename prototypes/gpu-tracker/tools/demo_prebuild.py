"""Make the layers of a demo's matches before it is shared (tools/demo_setup.py), so visitors never wait for them:
the match data, the identity evidence (about 5 minutes on the GPU per match the first time), the people and their
places, the game state, and the possession v2 record. The coaching report and its key moments are made afterwards by
tools/demo_warm.py through the running servers, exactly as a visitor's page asks for them.

    python tools/demo_prebuild.py DEMO_DIR [--only ID ...] [--no-evidence]

--no-evidence: CPU only (the people are found without the identity evidence, as before Player Identity V2), for when
the GPU is busy with an analysis; run it again without the flag later: the evidence is then made and the people found
again with it. Only the demo's own copies (DEMO_DIR/app/runs/...) are written; pending matches are skipped.
"""
import argparse
import json
import sys
import time
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('demo')
    ap.add_argument('--only', nargs='*', default=None)
    ap.add_argument('--no-evidence', action='store_true')
    a = ap.parse_args(argv)
    demo = Path(a.demo).resolve()
    app = demo/'app'
    sys.path.insert(0, str(app))
    from fullmatch import intel, possession_match as pm, reid
    if a.no_evidence:
        reid.BUILD = False
    config = json.loads((demo/'demo.json').read_text(encoding='utf-8'))
    for m in config['matches']:
        if m.get('pending') or (a.only and m['id'] not in a.only):
            continue
        video = app/m['video']
        key16 = video.stem
        folder = app/'runs'/key16/'matches'/m['match']
        started = time.time()

        def say(f, text, mid=m['id']):
            print(f'  [{mid}] {time.time()-started:6.0f}s {f*100:5.1f}% {text}', flush=True)
        print(f"{m['id']}: {folder}", flush=True)
        snap = intel.build(folder, video=video, progress=say)
        if snap is None or snap.get('state') is None:
            sys.exit(f"{m['id']}: the match state could not be made.")
        pm.build(folder, snap, progress=lambda f, text: say(f, text))
        people = snap['people']
        evidence = (folder/'assembly'/'identity').is_dir() and any((folder/'assembly'/'identity').glob('evidence-*.json'))
        print(f"{m['id']}: ready in {time.time()-started:.0f} s; people {len(people['people'])}, automatic joins "
              f"{len(people.get('joins') or [])}, identity evidence {'yes' if evidence else 'no'}", flush=True)


if __name__ == '__main__':
    main()
