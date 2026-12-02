"""Unit tests for the parts of the analysis pipeline that need no model or video."""
import csv
import tempfile
import unittest
from pathlib import Path

from traffic_cnn import outputs
from traffic_cnn.calibration import Calibration
from traffic_cnn.lines import CountingLines
from traffic_cnn.summary import lane_counts
from traffic_cnn.tracks import TrackState

RULES = dict(start_crossings=False, jump_fraction=None, min_age=1, min_approach=0)


def box_at(x, y, size=20):
    return [x-size/2, y-size, x+size/2, y]


class CountingLinesTests(unittest.TestCase):
    def drive(self, lines, identity, ys, x=50, start=0, in_zone=False):
        events = []
        for i, y in enumerate(ys):
            box = box_at(x, y)
            event = lines.update(identity, (x, y), box, {identity: box}, start+i, (start+i)/25, 'car', 90.0, in_zone)
            if event:
                events.append(event)
        return events

    def test_main_line_event_is_shared_with_line_events(self):
        lines = CountingLines([0, 50, 100, 50], [], RULES)
        events = self.drive(lines, 1, [30, 40, 60, 70])
        self.assertEqual(len(events), 1)
        self.assertIs(lines.events[0], lines.line_events[0])
        self.assertEqual(lines.events[0]['line_id'], 0)
        self.assertEqual(lines.counts['negative_to_positive'], 1)
        self.assertEqual(lines.events[0]['speed_kmh'], 90.0)

    def test_extra_line_counts_separately(self):
        lines = CountingLines([0, 50, 100, 50], [[0, 80, 100, 80]], RULES)
        self.drive(lines, 1, [30, 40, 60, 70, 90, 100])
        self.assertEqual([e['line_id'] for e in lines.line_events], [0, 1])
        self.assertEqual(len(lines.events), 1)

    def test_zone_events_only_inside_zone(self):
        lines = CountingLines([0, 50, 100, 50], [], RULES)
        self.drive(lines, 1, [30, 40, 60, 70], in_zone=False)
        self.drive(lines, 2, [30, 40, 60, 70], start=10, in_zone=True)
        self.assertEqual([e['track_id'] for e in lines.zone_events], [2])

    def test_duplicate_box_is_rejected(self):
        lines = CountingLines([0, 50, 100, 50], [], RULES)
        for frame, y in enumerate([30, 40, 60, 70]):
            box = box_at(50, y)
            boxes = {1: box, 2: box_at(50, y, 19)}
            lines.update(1, (50, y), box, boxes, frame, frame/25, 'truck', None, False)
            lines.update(2, (50, y), boxes[2], boxes, frame, frame/25, 'truck', None, False)
        self.assertEqual(len(lines.events), 1)
        self.assertEqual(len(lines.duplicates), 1)
        self.assertEqual(lines.events[0]['speed_kmh'], '')

    def test_relabel_uses_voted_class(self):
        lines = CountingLines([0, 50, 100, 50], [], RULES)
        self.drive(lines, 1, [30, 40, 60, 70])
        lines.relabel({1: 'truck'})
        self.assertEqual(lines.events[0]['vehicle_class'], 'truck')


    def test_lane_is_stored_on_every_line(self):
        lines = CountingLines([0, 50, 100, 50], [[0, 80, 100, 80]], RULES)
        for frame, y in enumerate([30, 40, 60, 70, 90]):
            lines.update(1, (50, y), box_at(50, y), {1: box_at(50, y)}, frame, frame/25, 'car', None, True, lane=2)
        self.assertEqual([e['lane'] for e in lines.line_events], [2, 2])
        lines = CountingLines([0, 50, 100, 50], [], RULES)
        self.drive(lines, 1, [30, 40, 60, 70])
        self.assertEqual(lines.events[0]['lane'], '')


class LaneTests(unittest.TestCase):
    # Image square 0..400 maps to a road 12 m wide (X) and 40 m long (Y): 3 lanes of 4 m.
    calibration = Calibration.from_rectangle([[0, 0], [400, 0], [400, 400], [0, 400]], 12, 40, lanes=3)

    def test_lane_from_world_x(self):
        self.assertEqual([self.calibration.lane_of((x, 200)) for x in (10, 130, 140, 390)], [1, 1, 2, 3])

    def test_no_lane_outside_or_without_count(self):
        self.assertIsNone(self.calibration.lane_of((500, 200)))
        plain = Calibration.from_rectangle([[0, 0], [400, 0], [400, 400], [0, 400]], 12, 40)
        self.assertIsNone(plain.lane_of((10, 200)))

    def test_lane_counts(self):
        events = [dict(lane=1, direction='a', vehicle_class='car'), dict(lane=1, direction='b', vehicle_class='truck'),
                  dict(lane=3, direction='a', vehicle_class='car'), dict(lane='', direction='a', vehicle_class='car')]
        result = lane_counts(events, 3, 3600)
        self.assertEqual([r['crossings'] for r in result['lanes']], [2, 0, 1])
        self.assertEqual(result['lanes'][0]['by_direction'], {'a': 1, 'b': 1})
        self.assertEqual(result['lanes'][2]['flow_vehicles_per_hour'], 1)
        self.assertEqual(result['without_lane'], 1)
        self.assertIsNone(lane_counts(events, None, 3600))


class TrackStateTests(unittest.TestCase):
    def test_vote_and_movement(self):
        tracks = TrackState({0: 'car', 2: 'truck'}, max_gap=10)
        for frame, (cls, conf) in enumerate([(0, 0.4), (2, 0.9), (2, 0.8)]):
            tracks.observe(7, (10, 10+frame*3), cls, conf, frame)
        self.assertEqual(tracks.voted_classes(), {7: 'truck'})
        movement = tracks.movements[7]
        self.assertEqual((movement['observations'], movement['distance_pixels']), (3, 6))
        tracks.relabel({7: 'bus'})
        self.assertEqual(tracks.movements[7]['vehicle_class'], 'bus')

    def test_old_paths_are_dropped(self):
        tracks = TrackState({0: 'car'}, max_gap=10)
        tracks.observe(1, (0, 0), 0, 1.0, 0)
        tracks.drop_old_paths(31)
        self.assertNotIn(1, tracks.paths)
        self.assertIn(1, tracks.movements)


class OutputsTests(unittest.TestCase):
    def test_existing_results_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            outputs.prepare(out)
            (out/'summary.json').write_text('{}')
            with self.assertRaises(ValueError):
                outputs.prepare(out)

    def test_crossings_ignore_extra_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'crossings.csv'
            outputs.write_csv(path, outputs.CROSSING_FIELDS, [dict(frame=1, time_seconds=0.04, track_id=3, vehicle_class='car',
                                                                    direction='negative_to_positive', speed_kmh='', line_id=0)], ignore_extra=True)
            rows = list(csv.DictReader(path.open()))
            self.assertEqual(list(rows[0]), outputs.CROSSING_FIELDS)

    def test_track_table_row(self):
        with tempfile.TemporaryDirectory() as folder:
            table = outputs.TrackTable(Path(folder)/'tracks.csv')
            table.write(5, 0.2, 1, 1, 'car', 0.9, (50.0, 80.0), [40.0, 60.0, 60.0, 80.0], (None, None), None)
            table.close()
            row = next(csv.DictReader((Path(folder)/'tracks.csv').open()))
            self.assertEqual((row['box_height'], row['world_x_m'], row['speed_kmh']), ('20.0', '', ''))


if __name__ == '__main__':
    unittest.main()
