"""Fine-tune the pipeline's person/ball detector (models/football-yolov8x.pt: ball, goalkeeper, player, referee) on the
amateur training set of tools/players_data.py.

    python tools/players_train.py DATA_DIR OUT_NAME [--epochs 12] [--batch 6] [--imgsz 1280] [--freeze 10] [--lr 0.002]

Offline by construction: Ultralytics' mixed-precision self-test (it downloads a small model to compare outputs) is
skipped - this GPU runs bf16/fp16 fine - and no plots are drawn (they would fetch a font). The run lands in
models/players/OUT_NAME (weights/best.pt, weights/last.pt, results.csv); best.pt is chosen by Ultralytics' validation
on the val split of DATA_DIR (windows never trained on). The class names stay those of the pipeline's detector."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('data'), ap.add_argument('name')
    ap.add_argument('--epochs', type=int, default=12)
    ap.add_argument('--batch', type=int, default=6)
    ap.add_argument('--imgsz', type=int, default=1280)
    ap.add_argument('--freeze', type=int, default=10, help='backbone layers kept as they are (the broadcast skills stay)')
    ap.add_argument('--lr', type=float, default=.002)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--init', default=str(ROOT/'models'/'football-yolov8x.pt'))
    a = ap.parse_args(argv)
    import ultralytics.engine.trainer as trainer
    trainer.check_amp = lambda model: True          # no download for the self-test
    from ultralytics import YOLO
    model = YOLO(a.init)
    if dict(model.names) != {0: 'ball', 1: 'goalkeeper', 2: 'player', 3: 'referee'}:
        raise SystemExit(f'unexpected classes {model.names}')
    model.train(data=str(Path(a.data)/'data.yaml'), epochs=a.epochs, batch=a.batch, imgsz=a.imgsz, freeze=a.freeze,
                optimizer='AdamW', lr0=a.lr, lrf=.1, cos_lr=True, warmup_epochs=1.0, close_mosaic=3,
                mosaic=.5, scale=.4, translate=.1, degrees=0.0, fliplr=.5, hsv_h=.015, hsv_s=.5, hsv_v=.3,
                workers=a.workers, project=str(ROOT/'models'/'players'), name=a.name, exist_ok=True,
                plots=False, val=True, amp=True, seed=0, deterministic=False, verbose=True, patience=100)


if __name__ == '__main__':
    main()
