"""analyze: video (file or live stream) -> detection and tracking -> counting, speed, density -> result files.

The work is split over small modules: tracking (detector + tracker), lines (counting lines and duplicate
guards), tracks (per-track state and class votes), render (annotated video), outputs (CSV files) and
summary (summary.json). This module reads the frames and connects them.
"""
import hashlib
import json
import math
import signal
from pathlib import Path
from time import perf_counter

from . import outputs
from .calibration import Calibration, SpeedEstimator
from .flow import flow_windows
from .geometry import validate_line
from .heatmap import Heatmap, draw_trajectories
from .lines import CountingLines
from .motion import MotionMeter
from .render import Renderer
from .sources import is_live, resolve, LatestFrameReader
from .summary import Run, build
from .tracking import FrameTracker, detections, write_tracker_config
from .tracklets import Tracklets
from .tracks import TrackState
from .traffic_state import density as zone_density


def source_digest(video, live):
    """SHA-256 of a video file; a stream has no fixed content, so its address is hashed instead."""
    digest = hashlib.sha256()
    if live:
        digest.update(str(video).encode())
    else:
        with Path(video).open('rb') as handle:
            for chunk in iter(lambda:handle.read(1024*1024),b''):
                digest.update(chunk)
    return digest.hexdigest()


def counting_rules(args):
    return dict(start_crossings=getattr(args,'start_crossings',False),jump_fraction=getattr(args,'jump_guard',None),
                min_age=getattr(args,'min_track_age',10),min_approach=getattr(args,'min_approach_frames',12))


def analyze(args):
    import cv2
    from ultralytics import YOLO
    live = is_live(args.video)
    if not Path(args.weights).is_file():
        raise ValueError('Trained weights must exist locally')
    if not live and not Path(args.video).is_file():
        raise ValueError('Video file must exist (or give a webcam index / stream URL)')
    out = Path(args.output)
    outputs.prepare(out)
    if getattr(args,'calibration',None) and not Path(args.calibration).is_file():
        raise ValueError('Calibration file must exist')
    model = YOLO(args.weights)
    digest = source_digest(args.video,live)
    stop = {'requested': False}
    def request_stop(*_):
        stop['requested'] = True
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    baseline = args.baseline_tracking
    # ByteTrack two-stage association: detections down to low_threshold reach the tracker
    # (second association of existing tracks); new tracks and the first association use args.conf.
    low_threshold = min(0.1,args.conf/2)
    high = args.conf
    tracker_name = getattr(args,'tracker','bytetrack')
    tracker_config = out/'tracker.yaml'
    write_tracker_config(tracker_config,tracker_name,high,low_threshold)
    ids = [i for i, name in model.names.items() if name in args.classes.split(',')]
    agnostic = getattr(args,'agnostic_nms',True) or not baseline
    nms_iou = getattr(args,'nms_iou',0.5)
    tracker = FrameTracker(model,tracker_config,ids,low_threshold,agnostic,nms_iou,args.device,args.imgsz,
                           tile=getattr(args,'tile',0),tile_overlap=getattr(args,'tile_overlap',0.2))
    if not ids:
        raise ValueError(f'No requested classes in model: {model.names}')
    cap = cv2.VideoCapture(resolve(args.video))
    renderer = track_table = reader = None
    try:
        if not cap.isOpened():
            raise ValueError('Cannot open video source')
        fps = cap.get(cv2.CAP_PROP_FPS)
        w, h = int(cap.get(3)), int(cap.get(4))
        if live:
            reader = LatestFrameReader(cap)
            ok, probe, _, _ = reader.read(0, timeout=20)
            if not ok:
                raise ValueError('No frames received from the live source')
            h, w = probe.shape[:2]
            fps = float(getattr(args, 'live_fps', 10))  # nominal rate of the written video; real times are measured
        if not math.isfinite(fps) or fps <= 0 or min(w,h) <= 0:
            raise ValueError('Invalid video FPS or dimensions')
        # An accelerated (time-lapse) video covers time_scale real seconds per video second:
        # times, speeds and flows use the real-time frame rate, the written video keeps fps.
        time_scale = float(getattr(args,'time_scale',1.0) or 1.0)
        if not math.isfinite(time_scale) or time_scale <= 0:
            raise ValueError('Time scale must be finite and positive')
        if live and time_scale != 1:
            raise ValueError('Time scale applies to recorded videos only')
        time_fps = fps/time_scale
        motion = MotionMeter()
        line = validate_line(args.line or [0,h*0.6,w-1,h*0.6],w,h)
        rules = counting_rules(args)
        extra_lines = [validate_line(l,w,h) for l in (getattr(args,'extra_line',None) or [])]
        lines = CountingLines(line,extra_lines,rules,guard_enabled=getattr(args,'duplicate_guard',True))
        calibration = Calibration.load(args.calibration) if getattr(args,'calibration',None) else None
        speed = SpeedEstimator(calibration,time_fps) if calibration else None
        heat = Heatmap(w,h)
        first_frame_image = None
        tracklets = Tracklets()
        tracks = TrackState(model.names,tracklets.max_gap)
        render = getattr(args,'render',True)  # off for batch evaluation: tables only, no annotated video
        if render:
            renderer = Renderer(out,fps,w,h)
        track_table = outputs.TrackTable(out/'tracks.csv')
        frame_stats, zone_observations = [], []  # zone_observations: (frame, track) inside the zone, for density by direction
        n, start, t_now, sequence = 0, perf_counter(), 0.0, 0
        max_seconds = getattr(args, 'max_seconds', None)
        while not stop['requested']:
            if live:
                ok, frame, stamp, sequence = reader.read(sequence)
                if not ok:
                    break
                t_now = stamp - start
            else:
                ok, frame = cap.read()
                if not ok:
                    break
                t_now = n/time_fps
            if max_seconds and t_now >= max_seconds:
                break
            if first_frame_image is None:
                first_frame_image = frame.copy()
            result = tracker.track(frame)
            visible, in_zone, labels = 0, 0, []
            found = detections(result)
            if found:
                observations = [(raw,raw,box,cls,confidence) for raw,box,cls,confidence in found] if baseline else tracklets.update(found,n)
                frame_boxes = {identity:box for identity,_,box,_,_ in observations}
                for identity, raw, box, cls, confidence in observations:
                    visible += 1
                    point = ((box[0]+box[2])/2,box[3])
                    tracks.observe(identity,point,cls,confidence,n)
                    heat.add(point)
                    motion.update(identity,point,box[3]-box[1],n)
                    kmh, world, inside, lane = None, (None,None), False, None
                    if calibration is not None:
                        kmh = speed.update(identity,point,n,t=t_now)
                        inside = calibration.contains(point)
                        if inside:
                            in_zone += 1
                            zone_observations.append((n,identity))
                            world = tuple(calibration.to_world(point)[0])
                            lane = calibration.lane_of(point)
                    if kmh is not None:
                        labels.append((box,f'{kmh:.0f} km/h'))
                    track_table.write(n,t_now,identity,raw,model.names[cls],confidence,point,box,world,kmh)
                    lines.update(identity,point,box,frame_boxes,n,t_now,model.names[cls],kmh,inside,lane)
            stat = dict(frame=n,time_seconds=round(t_now,4),visible_tracked_vehicles=visible,cumulative_crossings=len(lines.events))
            if calibration is not None:
                k, k_lane = zone_density(in_zone,calibration.length_m,calibration.lanes)
                stat.update(vehicles_in_zone=in_zone,density_per_km=k,density_per_km_per_lane='' if k_lane is None else k_lane)
            frame_stats.append(stat)
            tracks.drop_old_paths(n)
            if n % 100 == 0:
                lines.forget(n)
                if speed is not None:
                    speed.forget(t_now)
                motion.forget(n)
            if render:
                renderer.draw(result,tracks.paths,calibration,labels,line,extra_lines,len(lines.events),in_zone)
            n += 1
            if render:
                renderer.preview()
            if n % 25 == 0 or live:
                if n % 5 == 0 or not live:
                    total = 0 if live else int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                    outputs.write_progress(out,dict(frames=n,total_frames=total,crossings=len(lines.events),seconds=round(t_now,1),
                                                    max_seconds=max_seconds,live=live))
        elapsed = perf_counter()-start
        if not n:
            raise ValueError('No decodable frames')
        if live:
            # Frames of a live source are taken as they arrive; use the measured rate for durations.
            fps = time_fps = n/max(t_now,1e-6)
        voted = tracks.voted_classes()
        class_changes = sum(e['vehicle_class'] != voted.get(e['track_id'],e['vehicle_class']) for e in lines.events)
        lines.relabel(voted)
        tracks.relabel(voted)
        if speed is not None:
            # A vehicle that enters close to the line has no speed yet at the crossing
            # moment; use the median speed of the whole track measured afterwards.
            for event in lines.line_events:
                if event['speed_kmh'] == '' and speed.track_speed(event['track_id']) is not None:
                    event['speed_kmh'] = round(speed.track_speed(event['track_id']),2)
        interval = getattr(args, 'interval_seconds', 10)
        windows = flow_windows(lines.events, frame_stats, time_fps, interval)
        outputs.write_csv(out/'crossings.csv',outputs.CROSSING_FIELDS,lines.events,ignore_extra=True)
        outputs.write_csv(out/'frame_stats.csv',list(frame_stats[0]),frame_stats)
        outputs.write_csv(out/'flow_windows.csv',list(windows[0]),windows)
        outputs.write_csv(out/'tracks_summary.csv',outputs.TRACK_SUMMARY_FIELDS,outputs.track_summary_rows(tracks.movements,time_fps,speed))
        outputs.write_csv(out/'duplicate_crossings.csv',outputs.DUPLICATE_FIELDS,lines.duplicates)
        outputs.write_csv(out/'line_crossings.csv',outputs.LINE_CROSSING_FIELDS,lines.line_events)
        if first_frame_image is not None:
            cv2.imwrite(str(out/'heatmap.png'),heat.render(first_frame_image))
            cv2.imwrite(str(out/'trajectories.png'),draw_trajectories(first_frame_image,{k:(v[0],v[1]) for k,v in tracks.full_paths.items()}))
        tracking = dict(tracker=tracker_name,mode='baseline' if baseline else 'continuity',detector_threshold=low_threshold,
                        initialization_threshold=high,agnostic_nms=agnostic,nms_iou=nms_iou,
                        continuity_max_gap=0 if baseline else tracklets.max_gap,continuity_iou=tracklets.overlap,
                        class_vote='confidence-weighted over the whole track',class_vote_changed_crossings=class_changes)
        summary = build(Run(args=args,live=live,digest=digest,frames=n,elapsed=elapsed,fps=fps,time_fps=time_fps,time_scale=time_scale,
                            lines=lines,tracks=tracks,frame_stats=frame_stats,motion=motion,
                            video_codec=renderer.codec if renderer else None,interval=interval,tracking=tracking,
                            stopped_early=stop['requested'],rules=rules,calibration=calibration,speed=speed,voted=voted,
                            zone_observations=zone_observations))
        (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        outputs.write_progress(out,dict(frames=n,total_frames=n,crossings=len(lines.events),status='complete'))
        print(json.dumps(summary,indent=2))
    finally:
        if reader is not None:
            reader.stop()
        cap.release()
        if renderer is not None:
            renderer.close()
        if track_table is not None:
            track_table.close()

