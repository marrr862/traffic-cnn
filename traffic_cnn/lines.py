"""The main counting line and the extra lines of one analysis, with their duplicate guards and events."""
from collections import Counter

from .counting import DuplicateGuard, LineCounter


class CountingLines:
    """One LineCounter and DuplicateGuard per line; collects crossings, rejected duplicates and direction counts.

    events: crossings of the main line (line 0); line_events: crossings of every line (the main-line
    records are the same dicts as in events); zone_events: main-line crossings inside the calibrated zone.
    """
    def __init__(self, line, extra_lines, rules, guard_enabled=True):
        self.line, self.extra_lines = line, extra_lines
        self.counters = [LineCounter(tuple(l[:2]),tuple(l[2:]),**rules) for l in [line,*extra_lines]]
        self.guards = [DuplicateGuard() for _ in self.counters]
        self.guard_enabled = guard_enabled
        self.events, self.line_events, self.zone_events, self.duplicates = [], [], [], []
        self.counts = Counter()

    def update(self, identity, point, box, frame_boxes, frame, t, vehicle_class, kmh, in_zone, lane=None):
        """Feed one observation to every line; returns the main-line event when this observation crosses it."""
        time_seconds, speed_kmh = round(t,4), '' if kmh is None else round(kmh,2)
        lane = '' if lane is None else lane
        main_event = None
        for index,(counter,guard) in enumerate(zip(self.counters,self.guards)):
            direction = counter.update(identity,point,frame,size=box[3]-box[1],t=t)
            if direction and self.guard_enabled:
                original = guard.duplicate_of(identity,box,direction,frame,frame_boxes)
                if original is not None:
                    self.duplicates.append(dict(line_id=index,frame=frame,time_seconds=time_seconds,track_id=identity,
                                                duplicate_of=original,vehicle_class=vehicle_class,direction=direction))
                    direction = None
            if not direction:
                continue
            if index == 0:
                self.counts[direction] += 1
                main_event = dict(frame=frame,time_seconds=time_seconds,track_id=identity,vehicle_class=vehicle_class,
                                  direction=direction,speed_kmh=speed_kmh,lane=lane)
                self.events.append(main_event)
                if in_zone:
                    self.zone_events.append(main_event)
                main_event['line_id'] = 0
                self.line_events.append(main_event)
            else:
                self.line_events.append(dict(line_id=index,frame=frame,time_seconds=time_seconds,track_id=identity,
                                             vehicle_class=vehicle_class,direction=direction,speed_kmh=speed_kmh,lane=lane))
        return main_event

    def forget(self, frame):
        for item in [*self.counters,*self.guards]:
            item.forget(frame)

    def relabel(self, voted):
        """Replace each record's class by the class voted over its whole track."""
        for record in [*self.line_events,*self.duplicates]:
            record['vehicle_class'] = voted.get(record['track_id'],record['vehicle_class'])
