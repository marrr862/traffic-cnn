"""Per-track state collected during an analysis: movement, class votes, recent and full trajectories."""
import math
from collections import Counter, deque


class TrackState:
    """Everything known about each tracked vehicle so far.

    movements: first/last frame and point, path length and observation count (tracks_summary.csv);
    class_votes: confidence-weighted class histogram (one class per vehicle at the end);
    paths: the last 30 points of the tracks seen in the last 30 frames (drawn on the video);
    full_paths: every second point of each track, thinned to at most 600 (trajectories.png).
    """
    def __init__(self, names, max_gap):
        self.names, self.max_gap = names, max_gap
        self.movements, self.class_votes = {}, {}
        self.paths, self.last_seen, self.observed_ids = {}, {}, set()
        self.full_paths = {}

    def observe(self, identity, point, cls, confidence, frame):
        name = self.names[cls]
        self.class_votes.setdefault(identity,Counter())[cls] += confidence
        movement = self.movements.setdefault(identity,dict(first_frame=frame,last_frame=frame,first_point=point,last_point=point,
                                                           distance_pixels=0,vehicle_class=name,observations=0))
        if frame-movement['last_frame'] <= self.max_gap:
            movement['distance_pixels'] += math.dist(point,movement['last_point'])
        movement.update(last_frame=frame,last_point=point,vehicle_class=name,observations=movement['observations']+1)
        self.paths.setdefault(identity,deque(maxlen=30)).append(point)
        self.last_seen[identity] = frame
        self.observed_ids.add(identity)
        if frame % 2 == 0:
            trail = self.full_paths.setdefault(identity,[name,[]])[1]
            if len(trail) >= 600:
                del trail[::2]  # keep the trajectory shape with bounded memory
            trail.append(point)
            self.full_paths[identity][0] = name

    def drop_old_paths(self, frame):
        for identity in list(self.paths):
            if frame-self.last_seen[identity] > 30:
                del self.paths[identity], self.last_seen[identity]

    def voted_classes(self):
        """One class per vehicle: the confidence-weighted vote over its whole track, not the label of a single frame
        (a truck seen head-on at the line is often labelled bus for a few frames)."""
        return {identity:self.names[votes.most_common(1)[0][0]] for identity,votes in self.class_votes.items()}

    def relabel(self, voted):
        for identity,movement in self.movements.items():
            movement['vehicle_class'] = voted.get(identity,movement['vehicle_class'])
        for identity,trail in self.full_paths.items():
            trail[0] = voted.get(identity,trail[0])
