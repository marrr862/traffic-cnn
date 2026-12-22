"""Command line: train, evaluate and analyze (python -m traffic_cnn.cli analyze ...).

The analysis itself is in traffic_cnn.pipeline; TRACKERS, tracker_settings and browser_playable are
re-exported here for scripts and tests that import them from this module.
"""
import argparse
import json
import math
from pathlib import Path

from .pipeline import analyze
from .render import browser_playable  # noqa: F401
from .tracking import TRACKERS, tracker_settings  # noqa: F401


def main():
    parser = argparse.ArgumentParser(description='CNN training and traffic analysis')
    sub = parser.add_subparsers(dest='command',required=True)
    train = sub.add_parser('train')
    train.add_argument('--data',required=True)
    train.add_argument('--epochs',type=int,default=50)
    train.add_argument('--batch',type=int,default=4)
    train.add_argument('--imgsz',type=int,default=640)
    train.add_argument('--device',default='cpu')
    train.add_argument('--from-scratch',action='store_true')
    train.add_argument('--name',default='vehicles')
    val = sub.add_parser('evaluate')
    val.add_argument('--data',required=True)
    val.add_argument('--weights',required=True)
    val.add_argument('--split',choices=['val','test'],default='test')
    val.add_argument('--device',default='cpu')
    video = sub.add_parser('analyze')
    video.add_argument('--video',required=True)
    video.add_argument('--weights',required=True)
    video.add_argument('--output',default='outputs/video')
    video.add_argument('--line',nargs=4,type=float)
    video.add_argument('--classes',default='car,van,truck,bus,motorcycle')
    video.add_argument('--conf',type=float,default=0.3)
    video.add_argument('--device',default='cpu')
    video.add_argument('--imgsz',type=int,default=640)
    video.add_argument('--interval-seconds',type=float,default=10,help='Window length for flow_windows.csv in real seconds (video seconds times --time-scale)')
    video.add_argument('--extra-line',nargs=4,type=float,action='append',help='Additional counting segment x1 y1 x2 y2; repeatable')
    video.add_argument('--max-seconds',type=float,help='Stop after this many seconds (recommended for live sources)')
    video.add_argument('--time-scale',type=float,default=1.0,help='Real seconds per video second for accelerated (time-lapse) recordings, e.g. 4 for a 4x video; scales times, speeds and flows')
    video.add_argument('--live-fps',type=float,default=10,help='Nominal frame rate of the saved video for live sources')
    video.add_argument('--class-nms',action='store_false',dest='agnostic_nms',help='Class-wise NMS (default: class-agnostic, suppresses duplicate boxes of different classes)')
    video.add_argument('--nms-iou',type=float,default=0.5,help='NMS IoU threshold')
    video.add_argument('--tile',type=int,default=0,help='Tiled detection: tile size in pixels (e.g. 640) for small vehicles in drone or 4K frames; 0 = off')
    video.add_argument('--tile-overlap',type=float,default=0.2,help='Overlap between neighbouring tiles (0-0.5)')
    video.add_argument('--calibration',help='JSON road calibration: four image points and road rectangle size in metres')
    video.add_argument('--no-render',action='store_false',dest='render',help='Do not draw or write annotated.mp4 (faster batch evaluation; tables and summary are unchanged)')
    video.add_argument('--tracker',choices=TRACKERS,default='bytetrack',help='Multi-object tracker (same detection thresholds for all; default ByteTrack). With --tile, trackers without appearance features only')
    tracking = video.add_mutually_exclusive_group()
    tracking.add_argument('--baseline-tracking',action='store_true',dest='baseline_tracking',help='Standard ByteTrack settings (default)')
    tracking.add_argument('--continuity-tracking',action='store_false',dest='baseline_tracking',help='Experimental continuity and class voting; may worsen counting')
    video.set_defaults(baseline_tracking=True)
    # Defaults chosen on held-out UA-DETRAC sequences (scripts/tune_counting_rules.py, reports/COUNTING_RULES.md;
    # the minimum approach against rain over-counting: scripts/tune_rain_rules.py, reports/RAIN_RULES.md).
    start = video.add_mutually_exclusive_group()
    start.add_argument('--start-crossings',action='store_true',dest='start_crossings',help='Also count tracks first seen just past the line (vehicles that crossed before being detected); off by default: on UA-DETRAC it added far more false counts than it recovered')
    start.add_argument('--no-start-crossings',action='store_false',dest='start_crossings',help='Do not count tracks first seen just past the line (default)')
    video.set_defaults(start_crossings=False)
    video.add_argument('--jump-guard',type=float,default=None,help='Ignore a line crossing made by a jump of the point between neighbouring frames larger than this fraction of the box height (ID moved onto another vehicle)')
    video.add_argument('--min-track-age',type=int,default=10,help='Count a track only after it has been seen in this many frames (default 10, 0.4 s at 25 fps; below 25 fps the same time is used instead of the frame count)')
    video.add_argument('--min-approach-frames',type=int,default=12,help='Count a crossing only when the track was seen on its starting side for this many frames (default 12, 0.48 s at 25 fps, chosen on UA-DETRAC; below 25 fps the same time is used instead of the frame count; 0 turns it off). Tracks present from the first frame are exempt')
    video.add_argument('--no-duplicate-guard',action='store_false',dest='duplicate_guard',help='Count every track ID that crosses, even when its box coincides with an already counted vehicle')
    args = parser.parse_args()
    try:
        if args.command == 'analyze':
            if args.imgsz <= 0:
                raise ValueError('Image size must be positive')
            if not 0 < args.conf < 1:
                raise ValueError('Confidence must be between 0 and 1')
            if not math.isfinite(args.interval_seconds) or args.interval_seconds <= 0:
                raise ValueError('Interval must be finite and positive')
            analyze(args)
        else:
            from ultralytics import YOLO
            if args.command == 'train':
                if min(args.epochs,args.batch,args.imgsz) <= 0:
                    raise ValueError('Training parameters must be positive')
                model = YOLO('yolov8n.yaml' if args.from_scratch else 'yolov8n.pt')
                model.train(data=args.data,epochs=args.epochs,batch=args.batch,imgsz=args.imgsz,
                            device=args.device,workers=0,seed=42,project=str(Path('runs/train').resolve()),name=args.name,
                            pretrained=not args.from_scratch)
            else:
                metrics = YOLO(args.weights).val(data=args.data,split=args.split,device=args.device,workers=0)
                print(json.dumps(metrics.results_dict,indent=2))
    except (ValueError,FileNotFoundError) as exc:
        parser.error(str(exc))

if __name__ == '__main__':
    main()
