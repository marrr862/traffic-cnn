"""summary.json: totals, flow, per-line counts and, with a calibration, speed, density, LOS, q = k·v and plausibility."""
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .calibration import speed_statistics
from .geometry import direction_labels
from .traffic_state import directional_los, fundamental_check, level_of_service, plausibility_issues, vehicle_groups

LIMITATIONS = ('One crossing per track ID; a second ID whose box coincides with an already counted vehicle is not counted. '
               'ID switches can duplicate counts; occlusion can cause misses. Flow extrapolates observed duration.')


@dataclass
class Run:
    """What the summary needs from a finished analysis."""
    args: object
    live: bool
    digest: str
    frames: int
    elapsed: float
    fps: float
    time_fps: float
    time_scale: float
    lines: object            # CountingLines
    tracks: object           # TrackState
    frame_stats: list
    motion: object
    video_codec: object
    interval: float
    tracking: dict
    stopped_early: bool
    rules: dict
    calibration: object = None
    speed: object = None
    voted: dict = field(default_factory=dict)
    zone_observations: list = field(default_factory=list)


def build(run):
    args, n, time_fps, lines = run.args, run.frames, run.time_fps, run.lines
    events, stats = lines.events, run.frame_stats
    by_class = Counter(e['vehicle_class'] for e in events)
    groups, heavy_share = vehicle_groups(by_class)
    guard = lines.guards[0]
    summary = dict(tracked_ids=len(run.tracks.observed_ids),frames=n,duration_seconds=n/time_fps,crossings=len(events),by_direction=dict(lines.counts),
                   source_video=str(args.video) if run.live else str(Path(args.video).resolve()),source_sha256=run.digest,
                   mean_visible_tracked_vehicles=sum(s['visible_tracked_vehicles'] for s in stats)/n,
                   peak_visible_tracked_vehicles=max(s['visible_tracked_vehicles'] for s in stats),
                   by_class=dict(by_class),by_group=groups,heavy_vehicle_share=heavy_share,
                   flow_vehicles_per_hour=len(events)*3600/(n/time_fps),processing_fps=n/run.elapsed,
                   line=lines.line,direction_labels=direction_labels(lines.line),weights=str(Path(args.weights).resolve()),confidence=args.conf,imgsz=args.imgsz,
                   tiling=(dict(tile=args.tile,overlap=args.tile_overlap,full_frame=True) if getattr(args,'tile',0) else None),
                   source_fps=run.fps,time_scale=run.time_scale,time_fps=time_fps,motion=run.motion.summary(run.fps,time_fps),
                   video_codec=run.video_codec,interval_seconds=run.interval,tracking=run.tracking,
                   source_description=_describe(args.video),live_source=run.live,stopped_early=run.stopped_early,
                   start_crossings=run.rules['start_crossings'],counting_rules=run.rules,
                   duplicate_guard=dict(enabled=lines.guard_enabled,overlap=guard.overlap,window_frames=guard.window,
                                        suppressed=sum(d['line_id']==0 for d in lines.duplicates),suppressed_all_lines=len(lines.duplicates)),
                   limitations=LIMITATIONS+('' if run.calibration else ' Speed is not calibrated.'))
    summary['lines'] = [dict(line_id=i,coordinates=l,crossings=sum(e['line_id']==i for e in lines.line_events),
                             by_direction=dict(Counter(e['direction'] for e in lines.line_events if e['line_id']==i)),
                             flow_vehicles_per_hour=sum(e['line_id']==i for e in lines.line_events)*3600/(n/time_fps))
                        for i,l in enumerate([lines.line,*lines.extra_lines])]
    if run.calibration is not None:
        _calibrated(summary,run)
    return summary


def lane_counts(events, lanes, duration_seconds):
    """Main-line crossings per lane (from the road position at the crossing) with direction and hourly flow.

    None without a lane count; crossings outside the calibrated region have no lane and are reported apart.
    """
    if not lanes:
        return None
    rows = []
    for lane in range(1,lanes+1):
        own = [e for e in events if e.get('lane') == lane]
        rows.append(dict(lane=lane,crossings=len(own),by_direction=dict(Counter(e['direction'] for e in own)),
                         by_class=dict(Counter(e['vehicle_class'] for e in own)),flow_vehicles_per_hour=len(own)*3600/duration_seconds))
    return dict(lanes=rows,without_lane=sum(e.get('lane') in ('',None) for e in events),
                method='Equal-width lanes across the calibrated width, numbered from world X = 0; position at the crossing frame.')


def _describe(video):
    from .sources import describe
    return describe(video)


def _calibrated(summary, run):
    """Speed, density and LOS, q = k·v and plausibility, which need the road calibration."""
    calibration, speed, n, stats = run.calibration, run.speed, run.frames, run.frame_stats
    events, movements = run.lines.events, run.tracks.movements
    crossing_speeds = [float(e['speed_kmh']) for e in events if e['speed_kmh'] != '']
    track_speeds = [speed.track_speed(i) for i in movements]
    densities = [s['density_per_km'] for s in stats]
    mean_k = sum(densities)/len(densities)
    mean_k_lane = mean_k/calibration.lanes if calibration.lanes else None
    summary['calibration'] = calibration.to_dict()
    summary['speed'] = dict(at_counting_line=speed_statistics(crossing_speeds),all_tracks=speed_statistics(track_speeds),
                            method='Road-plane displacement over a 0.5–1.0 s window, median of recent estimates; flat road assumed.')
    summary['density'] = dict(mean_vehicles_in_zone=sum(s['vehicles_in_zone'] for s in stats)/n,
                              peak_vehicles_in_zone=max(s['vehicles_in_zone'] for s in stats),
                              mean_density_per_km=mean_k,mean_density_per_km_per_lane=mean_k_lane,
                              level_of_service=level_of_service(mean_k_lane),zone_length_m=calibration.length_m,lanes=calibration.lanes)
    # HCM-style LOS: heavy vehicles as passenger-car equivalents, each travel direction on its own lanes.
    # The direction is the side of the counting line the vehicle moves towards over its whole track.
    ax,ay,bx,by = run.lines.line
    heading = {identity:'negative_to_positive' if (bx-ax)*(m['last_point'][1]-m['first_point'][1])-(by-ay)*(m['last_point'][0]-m['first_point'][0]) > 0
               else 'positive_to_negative' for identity,m in movements.items()}
    hcm = directional_los([(frame,heading[identity],run.voted.get(identity)) for frame,identity in run.zone_observations],n,calibration.length_m,calibration.lanes)
    if hcm is not None:
        summary['density'].update(level_of_service_unadjusted=summary['density']['level_of_service'],level_of_service=hcm['level_of_service'],
                                  by_direction=hcm['by_direction'],heavy_vehicle_pce=hcm['heavy_vehicle_pce'],
                                  los_method='HCM density thresholds in passenger cars per km per lane, per travel direction; an indication only (HCM grades 15-minute periods).')
    summary['by_lane'] = lane_counts(events,calibration.lanes,n/run.time_fps)
    typical = summary['speed']['all_tracks']['median_kmh']
    summary['speed']['implausible_measurement_share'] = speed.rejected_share()
    summary['speed']['raw_median_kmh'] = speed.raw_median()
    summary['speed']['crossings_with_speed_share'] = len(crossing_speeds)/len(events) if events else None
    # q = k·v holds for one road section: flow is taken from crossings inside the calibrated zone,
    # where density is measured, not from parts of the line outside it.
    summary['line_share_in_zone'] = calibration.segment_share(run.lines.line)
    if summary['line_share_in_zone'] > 0:
        zone_events = run.lines.zone_events
        zone_flow = len(zone_events)*3600/(n/run.time_fps)
        # v is the space-mean speed of the same zone crossings that give q (not of every crossing on the line).
        zone_speed = speed_statistics([float(e['speed_kmh']) for e in zone_events if e['speed_kmh'] != ''])
        summary['zone_flow'] = dict(crossings=len(zone_events),flow_vehicles_per_hour=zone_flow,
                                    flow_per_lane_per_hour=zone_flow/calibration.lanes if calibration.lanes else None,
                                    speed=zone_speed)
        summary['fundamental_relation'] = fundamental_check(zone_flow,mean_k,zone_speed['space_mean_kmh'])
    else:
        # The line does not cross the calibrated zone: its flow belongs to another road section.
        summary['zone_flow'] = summary['fundamental_relation'] = None
    issues = plausibility_issues(typical,speed.rejected,speed.rejected_share(),(summary['zone_flow'] or {}).get('flow_per_lane_per_hour'),summary['fundamental_relation'])
    summary['plausibility_issues'] = issues
    if issues:
        summary['plausibility_warning'] = ('Implausible measurements ('+', '.join(issues)+'): the video is probably accelerated (time-lapse), '
                                           'the tracker duplicates vehicles or the calibration (size, lane count) is wrong. Speed and flow are not physically valid.')
    summary['limitations'] += ' Speed and density rely on the supplied road calibration (flat road, static camera); calibration error scales the speeds proportionally.'
