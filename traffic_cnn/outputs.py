"""Result files of an analysis: the CSV tables, progress.json and the output folder check."""
import csv
import json

RESULT_FILES = ('annotated.mp4','crossings.csv','tracks.csv','summary.json','frame_stats.csv','tracks_summary.csv','flow_windows.csv')
TRACK_FIELDS = ['frame','time_seconds','track_id','raw_track_id','vehicle_class','confidence','x','y','box_width','box_height',
                'world_x_m','world_y_m','speed_kmh']
CROSSING_FIELDS = ['frame','time_seconds','track_id','vehicle_class','direction','speed_kmh','lane']
LINE_CROSSING_FIELDS = ['line_id','frame','time_seconds','track_id','vehicle_class','direction','speed_kmh','lane']
DUPLICATE_FIELDS = ['line_id','frame','time_seconds','track_id','duplicate_of','vehicle_class','direction']
TRACK_SUMMARY_FIELDS = ['track_id','vehicle_class','first_frame','last_frame','observations','observed_duration_seconds','distance_pixels',
                        'mean_path_pixels_per_second','displacement_x_pixels','displacement_y_pixels','median_speed_kmh']


def prepare(out):
    out.mkdir(parents=True,exist_ok=True)
    if any((out/name).exists() for name in RESULT_FILES):
        raise ValueError('Choose a new output directory: results already exist')


def write_csv(path, fields, rows, ignore_extra=False):
    with path.open('w',newline='',encoding='utf-8') as handle:
        table = csv.DictWriter(handle,fieldnames=fields,**({'extrasaction':'ignore'} if ignore_extra else {}))
        table.writeheader()
        table.writerows(rows)


def write_progress(out, progress):
    """progress.json for the interface, replaced atomically."""
    temporary = out/'progress.tmp'
    temporary.write_text(json.dumps(progress),encoding='utf-8')
    temporary.replace(out/'progress.json')


class TrackTable:
    """tracks.csv, written row by row while the video is processed."""
    def __init__(self, path):
        self.handle = path.open('w',newline='',encoding='utf-8')
        self.table = csv.DictWriter(self.handle,fieldnames=TRACK_FIELDS)
        self.table.writeheader()

    def write(self, frame, t, identity, raw, vehicle_class, confidence, point, box, world, kmh):
        self.table.writerow(dict(frame=frame,time_seconds=round(t,4),track_id=identity,raw_track_id=raw,vehicle_class=vehicle_class,
                                 confidence=confidence,x=point[0],y=point[1],box_width=round(box[2]-box[0],1),box_height=round(box[3]-box[1],1),
                                 world_x_m='' if world[0] is None else round(world[0],3),world_y_m='' if world[1] is None else round(world[1],3),
                                 speed_kmh='' if kmh is None else round(kmh,2)))

    def close(self):
        self.handle.close()


def track_summary_rows(movements, time_fps, speed):
    for identity,m in movements.items():
        duration = (m['last_frame']-m['first_frame'])/time_fps
        median = None if speed is None else speed.track_speed(identity)
        yield dict(track_id=identity,vehicle_class=m['vehicle_class'],first_frame=m['first_frame'],last_frame=m['last_frame'],
                   observations=m['observations'],observed_duration_seconds=duration,distance_pixels=m['distance_pixels'],
                   mean_path_pixels_per_second=m['distance_pixels']/duration if duration else 0,
                   displacement_x_pixels=m['last_point'][0]-m['first_point'][0],displacement_y_pixels=m['last_point'][1]-m['first_point'][1],
                   median_speed_kmh='' if median is None else round(median,2))
