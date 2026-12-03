#!/bin/zsh
# Overnight GPU queue (2026-12-03): larger COCO-pretrained YOLO26 models on UA-DETRAC counting, then the
# 12-epoch YOLO26s fine-tune that did not fit in 16 GB at batch 16. Each step logs to reports/night-*.log.
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
SEQ_ARGS=(--trackers bytetrack --device mps --imgsz 960)

# COCO-pretrained weights (car, bus, truck, motorcycle; no van). Ultralytics downloads them on first use.
$PY -c "from ultralytics import YOLO; [YOLO(m) for m in ('yolo26m.pt','yolo26l.pt')]" > reports/night-download.log 2>&1

# Same 20 evaluation sequences and current counting rules (min approach 12) for every model.
for spec in "yolov8s-long-r12:runs/experiments/vehicle-road-yolov8s-long/weights/best.pt" "yolo26m-coco:yolo26m.pt" "yolo26l-coco:yolo26l.pt"; do
  name=${spec%%:*}; weights=${spec#*:}
  $PY scripts/evaluate_detrac_counting.py "${SEQ_ARGS[@]}" --weights "$weights" \
      --outputs "outputs/detrac-models/$name" --report "detrac-model-$name" > "reports/night-eval-$name.log" 2>&1
done

# The YOLO26s continuation: same recipe as vehicle-road-yolov8s-long except batch 8 (Ultralytics accumulates
# gradients to a nominal batch of 64, so this mainly saves memory). --resume continues it after a stop.
caffeinate -i $PY scripts/run_experiment.py --name vehicle-road-yolo26s-long --weights runs/experiments/vehicle-road-yolo26s/weights/best.pt \
    --data configs/combined-road.yaml --epochs 12 --imgsz 640 --batch 8 --optimizer AdamW --lr0 0.0005 --device mps \
    > reports/night-train-yolo26s-long.log 2>&1
echo "night queue finished $(date)" >> reports/night-download.log
