from math import hypot, isfinite

REFERENCE_FPS = 25  # frame rate at which min_age and min_approach were chosen (UA-DETRAC)

class LineCounter:
    """Finite counting segment with hysteresis; one event per track ID.

    A track that is first seen already just past the line (closer than ``start_fraction`` of its
    box height, e.g. at the start of the video or after a late detection) is counted once it moves
    away from the line by ``away_fraction`` of its height within ``confirm_frames``. It is not counted
    when a vehicle counted in the same direction disappeared nearby just before: that is most likely
    the same vehicle under a new tracker ID.

    Two optional guards (off by default): ``jump_fraction`` ignores a side change made by a jump of
    the point between neighbouring frames larger than that fraction of the box height (the tracker
    moved the ID onto another vehicle); ``min_age`` counts a track only after it has been observed in
    that many frames (a crossing made while younger is counted when it matures, from its first side).
    A third, ``min_approach``, counts a crossing only when the track was seen on the side it came from
    for at least that many frames: a box that appears right at the line (a second box on a vehicle that
    is already tracked, or spray and reflections in rain) is not counted. Tracks present from the first
    frame the counter sees are exempt: at the start of a video nothing could have been seen approaching.

    ``min_age`` and ``min_approach`` are frames at REFERENCE_FPS. When observation times are passed to
    ``update`` and frames come more slowly (a live stream processed at a few frames per second, a low-rate or
    accelerated video), each frame counts for the reference frames it spans, so 12 frames stay about 0.5 s.
    At REFERENCE_FPS and above, or without times, plain frames are counted.
    """
    def __init__(self, a, b, margin=4, max_gap=30, start_fraction=0.5, away_fraction=0.25, confirm_frames=15,
                 jump_fraction=None, min_age=1, start_crossings=True, min_approach=0):
        if not all(isfinite(v) for v in (*a,*b,margin,max_gap,start_fraction,away_fraction,confirm_frames,min_age,min_approach)):
            raise ValueError('Line and parameters must be finite')
        self.a, self.b = a, b
        self.length = hypot(b[0]-a[0], b[1]-a[1])
        if (self.length == 0 or margin < 0 or max_gap < 1 or start_fraction < 0 or away_fraction <= 0 or confirm_frames < 1
                or min_age < 1 or min_approach < 0 or (jump_fraction is not None and not jump_fraction > 0)):
            raise ValueError('Invalid line or parameters')
        self.margin, self.max_gap = margin, max_gap
        self.start_fraction, self.away_fraction, self.confirm_frames = start_fraction, away_fraction, confirm_frames
        self.jump_fraction, self.min_age, self.start_crossings = jump_fraction, min_age, start_crossings
        self.min_approach, self.since, self.first_clock = min_approach, {}, None
        self.previous, self.counted, self.directions, self.started = {}, set(), {}, {}
        self.last, self.age = {}, {}
        self.clock, self.clock_frame, self.clock_time, self.frame_weight = 0.0, None, None, 1.0

    def _tick(self, frame, t):
        """Advance the clock (in frames at REFERENCE_FPS, never slower than the real frames) to this frame."""
        if self.clock_frame is not None and frame > self.clock_frame:
            frames = frame-self.clock_frame
            self.frame_weight = 1.0
            if t is not None and self.clock_time is not None:
                self.frame_weight = max(1.0, (t-self.clock_time)*REFERENCE_FPS/frames)
            self.clock += frames*self.frame_weight
        if self.clock_frame is None or frame > self.clock_frame:
            self.clock_frame, self.clock_time = frame, t

    def update(self, identity, point, frame, size=None, t=None):
        """Feed one observation (``t``: its time in seconds); returns the crossing direction or None."""
        self._tick(frame, t)
        ax, ay = self.a
        dx, dy = self.b[0]-ax, self.b[1]-ay
        distance = (dx*(point[1]-ay)-dy*(point[0]-ax))/self.length
        side = 1 if distance > self.margin else -1 if distance < -self.margin else 0
        last = self.last.get(identity)
        self.last[identity] = (point, frame)
        self.age[identity] = self.age[identity]+self.frame_weight if identity in self.age else 1
        if self.first_clock is None:
            self.first_clock = self.clock
        if identity not in self.since and side:
            self.since[identity] = self.clock
        if (self.jump_fraction and size and last is not None and frame-last[1] <= 2
                and hypot(point[0]-last[0][0], point[1]-last[0][1]) > self.jump_fraction*size):
            # The ID moved onto another vehicle: restart its side history from here instead of counting the jump.
            self.started.pop(identity, None)
            if side:
                self.previous[identity] = (point, distance, side, frame)
            else:
                self.previous.pop(identity, None)
            return None
        if (self.start_crossings and identity not in self.previous and identity not in self.started and identity not in self.counted
                and size and abs(distance) <= self.start_fraction*size and self._on_segment(point)):
            self.started[identity] = (frame, distance, point, size)
        if not side:
            # Inside the hysteresis band: keep the last side but refresh its time, so a slow or queued
            # vehicle that lingers at the line for longer than max_gap is still counted when it leaves.
            old = self.previous.get(identity)
            if old is not None:
                self.previous[identity] = (*old[:3], frame)
            return None
        young = self.age[identity] < self.min_age
        if identity in self.started and not young:
            direction = self._started_crossing(identity, distance, side, frame)
            if direction:
                self.previous[identity] = (point, distance, side, frame)
                return direction
        old = self.previous.get(identity)
        if young and old is not None:
            self.previous[identity] = (*old[:3], frame)  # keep the first side until the track is old enough
            return None
        self.previous[identity] = (point, distance, side, frame)
        if old is None or side != old[2]:
            since = self.since.get(identity, self.clock)
            approach = self.clock-since
            from_start = since-self.first_clock < self.min_approach
            self.since[identity] = self.clock  # first seen on the new side
        if old is None or identity in self.counted or side == old[2] or frame-old[3] > self.max_gap:
            return None
        if approach < self.min_approach and not from_start:
            return None  # appeared right at the line: not seen approaching it
        t = old[1]/(old[1]-distance)
        cross = tuple(old[0][i]+t*(point[i]-old[0][i]) for i in range(2))
        if not self._on_segment(cross):
            return None
        self.started.pop(identity, None)
        return self._count(identity, 'negative_to_positive' if side == 1 else 'positive_to_negative')

    def _on_segment(self, point):
        ax, ay = self.a
        dx, dy = self.b[0]-ax, self.b[1]-ay
        return 0 <= ((point[0]-ax)*dx+(point[1]-ay)*dy)/(self.length**2) <= 1

    def _count(self, identity, direction):
        self.counted.add(identity)
        self.directions[identity] = direction
        return direction

    def _started_crossing(self, identity, distance, side, frame):
        """Direction when a track first seen at the line has moved away from it, else None."""
        start_frame, start_distance, start_point, size = self.started[identity]
        if frame-start_frame > self.confirm_frames or start_distance*side < -self.margin:
            del self.started[identity]  # stayed at the line, or crossed it normally (handled below)
            return None
        if abs(distance)-max(start_distance*side,0) < self.away_fraction*size:
            return None
        del self.started[identity]
        direction = 'negative_to_positive' if side == 1 else 'positive_to_negative'
        for other in self.counted:
            last_point, _, _, last_frame = self.previous.get(other, (None,0,0,-10**9))
            if (self.directions.get(other) == direction and 0 < start_frame-last_frame <= self.max_gap
                    and hypot(last_point[0]-start_point[0], last_point[1]-start_point[1]) <= 2*size):
                return None
        return self._count(identity, direction)

    def forget(self, frame):
        """Drop side states older than max_gap: they can no longer produce an event (bounded memory on live streams)."""
        for identity in [i for i,old in self.previous.items() if frame-old[3] > self.max_gap]:
            del self.previous[identity]
            self.since.pop(identity, None)
        for identity in [i for i,started in self.started.items() if frame-started[0] > self.confirm_frames]:
            del self.started[identity]
        for identity in [i for i,(_,seen) in self.last.items() if frame-seen > self.max_gap]:
            del self.last[identity]
            self.age.pop(identity, None)


def overlap_ratio(a, b):
    """Intersection over the smaller box: near 1 when one box lies inside the other."""
    w = min(a[2],b[2])-max(a[0],b[0])
    h = min(a[3],b[3])-max(a[1],b[1])
    if w <= 0 or h <= 0:
        return 0.0
    smaller = min((a[2]-a[0])*(a[3]-a[1]),(b[2]-b[0])*(b[3]-b[1]))
    return w*h/smaller if smaller > 0 else 0.0


class DuplicateGuard:
    """Rejects a crossing made by a second tracker ID of a vehicle that was already counted.

    A crossing is a duplicate when, in the same frame, its box largely coincides with the box
    of another visible ID that crossed in the same direction shortly before (for example the
    cab and the whole box of one truck). Closeness in time or position alone is not used:
    consecutive vehicles in one lane cross a few frames apart at almost the same point.
    """
    def __init__(self, overlap=0.7, window=50):
        if not 0 < overlap <= 1 or window < 1:
            raise ValueError('Invalid duplicate guard parameters')
        self.overlap, self.window = overlap, window
        self.crossed = {}

    def duplicate_of(self, identity, box, direction, frame, boxes):
        """ID of the counted vehicle this crossing duplicates, or None (then it is registered)."""
        for other,(crossed_frame,crossed_direction) in self.crossed.items():
            if (other != identity and crossed_direction == direction and frame-crossed_frame <= self.window
                    and other in boxes and overlap_ratio(box,boxes[other]) >= self.overlap):
                return other
        self.crossed[identity] = (frame,direction)
        return None

    def forget(self, frame):
        for identity in [i for i,(f,_) in self.crossed.items() if frame-f > self.window]:
            del self.crossed[identity]
