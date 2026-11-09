"""Learn a match's kits (fullmatch/kits.py) from an uploaded video, into a JSON file, for evaluation.

    python tools/match_kits.py --video 5333c76af787e77b --periods 0-2651,3373-5985 --out C:/scratch/kits.json

The video is an upload key (uploads/<key>.mp4) or a path; --periods are the match periods in seconds. The detector is
the tracker's (pipeline.Resources); --image-size is its detail pass (the run's imageSize). Nothing under runs/ is read or
written.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--video', required=True)
    ap.add_argument('--periods', required=True, help='start-end,start-end (seconds)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--image-size', type=int, default=1280)
    ap.add_argument('--step', type=float, default=None)
    ap.add_argument('--colour-only', action='store_true', help='the colour kits alone (no kick-off appearance)')
    a = ap.parse_args(argv)
    import pipeline
    from fullmatch import kits
    video = Path(a.video) if Path(a.video).exists() else ROOT/'uploads'/f'{a.video}.mp4'
    periods = [{'start': float(p.split('-')[0]), 'end': float(p.split('-')[1])} for p in a.periods.split(',')]
    resources = pipeline.Resources()
    resources.load(pipeline.get_model())
    started = time.perf_counter()
    last = {'tenth': -1}

    def progress(f, text):
        if int(10*f) != last['tenth']:
            last['tenth'] = int(10*f)
            print(f'[{time.perf_counter()-started:5.0f}s] {text}', flush=True)
    result = kits.learn(video, periods, resources.detector, a.image_size, a.step or kits.SAMPLE_S, progress,
                        embedder=None if a.colour_only else resources.appearance.embed)
    result['seconds'] = round(time.perf_counter()-started, 1)
    Path(a.out).write_text(json.dumps(result, indent=1), encoding='utf-8')
    show = {k: v for k, v in result.items() if k != 'model'}
    print(json.dumps(show, indent=1))


if __name__ == '__main__':
    main()
