"""Detection and multi-object tracking of one frame: tracker choice and settings, full-frame or tiled."""
from pathlib import Path

TRACKERS = ('bytetrack','botsort','botsort-reid','ocsort','deepocsort','fasttrack','tracktrack')


def tracker_settings(name, high, low):
    """Ultralytics defaults for the tracker, with the same detection thresholds and buffer for every tracker.

    Camera-motion compensation is off (fixed traffic cameras); botsort-reid and deepocsort use appearance
    features taken from the detector itself (model: auto), so no extra ReID network is needed.
    """
    import yaml
    import ultralytics
    if name not in TRACKERS:
        raise ValueError(f'Unknown tracker {name}; choose one of {", ".join(TRACKERS)}')
    settings = yaml.safe_load((Path(ultralytics.__file__).parent/'cfg/trackers'/f"{name.removesuffix('-reid')}.yaml").read_text(encoding='utf-8'))
    settings.update(track_high_thresh=high,track_low_thresh=low,new_track_thresh=high,track_buffer=30)
    if 'gmc_method' in settings:
        settings['gmc_method'] = 'none'
    if 'with_reid' in settings:
        settings['with_reid'] = name.endswith('-reid') or name == 'deepocsort'  # Deep OC-SORT is OC-SORT plus appearance
    return settings


def write_tracker_config(path, name, high, low):
    """The tracker YAML used for this run (also kept with the results)."""
    if name == 'bytetrack':
        path.write_text(f'tracker_type: bytetrack\ntrack_high_thresh: {high}\ntrack_low_thresh: {low}\nnew_track_thresh: {high}\ntrack_buffer: 30\nmatch_thresh: 0.8\nfuse_score: true\n',encoding='utf-8')
    else:
        import yaml
        path.write_text(yaml.safe_dump(tracker_settings(name,high,low),sort_keys=False),encoding='utf-8')


class FrameTracker:
    """Runs the detector and tracker on one frame; returns the Ultralytics result (or the tiled equivalent)."""
    def __init__(self, model, config, classes, low_threshold, agnostic, nms_iou, device, imgsz, tile=0, tile_overlap=0.2):
        self.model, self.config, self.classes = model, config, classes
        self.low_threshold, self.agnostic, self.nms_iou = low_threshold, agnostic, nms_iou
        self.device, self.imgsz = device, imgsz
        self.tiled = None
        if tile:
            from .tiling import TiledTracker  # small vehicles (drone / high-resolution frames)
            self.tiled = TiledTracker(model,config,tile=tile,overlap=tile_overlap,imgsz=imgsz,full_frame=True)

    def track(self, frame):
        if self.tiled is not None:
            return self.tiled.track(frame,classes=self.classes,conf=self.low_threshold,iou=self.nms_iou,
                                    agnostic=self.agnostic,device=self.device)
        return self.model.track(frame,persist=True,tracker=str(self.config),classes=self.classes,conf=self.low_threshold,
                                agnostic_nms=self.agnostic,iou=self.nms_iou,device=self.device,imgsz=self.imgsz,verbose=False)[0]


def detections(result):
    """(raw track ID, xyxy box, class index, confidence) for every tracked box of a result."""
    boxes = result.boxes
    if boxes is None or boxes.id is None:
        return []
    return [(raw,box,cls,confidence) for box,raw,cls,confidence in zip(boxes.xyxy.cpu().tolist(),boxes.id.int().cpu().tolist(),
                                                                       boxes.cls.int().cpu().tolist(),boxes.conf.cpu().tolist())]
