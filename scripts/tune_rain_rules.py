"""Why rain over-counts on UA-DETRAC, and the counting rule chosen against it.

In rain most extra crossings come from tracks that appear right at the counting line: a second box on
a vehicle that is already tracked, spray or a reflection, or a vehicle picked up again under a new ID.
Two remedies are compared on the saved ByteTrack tracks (tracks.csv; nothing is detected or tracked
again), replayed through Tracklets (optional) and the same LineCounter and DuplicateGuard as
traffic_cnn.cli with the counting rules chosen earlier (reports/counting-rules.json):
- track stitching (traffic_cnn.tracklets.Tracklets): link a new ID to a recently lost track whose box,
  moved on with its last velocity, overlaps the new box (IoU >= overlap) within max_gap frames;
- a minimum approach (LineCounter min_approach): count a crossing only when the track was seen on the
  side it came from for at least that many frames (tracks present from the first frame are exempt).

Selection: best development F1 over all 20 development sequences (not only rain); ties to the variant
without stitching and the shorter approach. The 20 evaluation sequences are scored once, overall and by
weather. Motorcycles are left out as in tune_counting_rules.py (UA-DETRAC does not annotate them).

Usage: python scripts/tune_rain_rules.py
Outputs: reports/rain-rules.json, reports/RAIN_RULES.md
"""
from collections import Counter
import itertools
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
sys.path.insert(0, str(ROOT))
from detrac_by_weather import CONDITIONS, weather  # noqa: E402
from evaluate_detrac_counting import ANNOTATIONS, LINE, aggregate, test_sequences  # noqa: E402
from tune_counting_rules import prepare, score  # noqa: E402
from traffic_cnn.counting import DuplicateGuard, LineCounter  # noqa: E402
from traffic_cnn.tracklets import Tracklets  # noqa: E402

RULES = json.loads((ROOT/'reports/counting-rules.json').read_text())['chosen']
STITCH = [dict(max_gap=g, overlap=o) for g, o in itertools.product((10, 20, 30, 50, 75), (0.5, 0.3, 0.2, 0.1))]
GRID = [dict(stitch=None, approach=a) for a in (0, 3, 5, 8, 10, 12, 15, 20, 25)] + [dict(stitch=s, approach=0) for s in STITCH]
KEYS = ('reference', 'predicted', 'matched', 'precision', 'recall', 'f1', 'total_count_error', 'mape', 'class_accuracy')


def replay(rows, frames, stitch, approach=0):
    """Crossings of the main line as traffic_cnn.cli produces them, after optional track stitching."""
    counter, guard = LineCounter(tuple(LINE[:2]), tuple(LINE[2:]), **RULES, min_approach=approach), DuplicateGuard()
    tracklets = Tracklets(**stitch) if stitch else None
    votes, events, boxes = {}, [], {}
    for n in range(frames):
        observed = []
        for row in rows.get(n, []):
            x, y, w, h = (float(row[k]) for k in ('x', 'y', 'box_width', 'box_height'))
            observed.append((row['raw_track_id'], [x-w/2, y-h, x+w/2, y], row['vehicle_class'], float(row['confidence'])))
        linked = tracklets.update(observed, n) if tracklets else [(raw, raw, box, cls, c) for raw, box, cls, c in observed]
        frame_boxes = {}
        for identity, _, box, _, _ in linked:
            frame_boxes[identity] = boxes[(n, identity)] = box
        for identity, _, box, cls, confidence in linked:
            votes.setdefault(identity, Counter())[cls] += confidence
            point = ((box[0]+box[2])/2, box[3])
            direction = counter.update(identity, point, n, size=box[3]-box[1])
            if direction and guard.duplicate_of(identity, box, direction, n, frame_boxes) is not None:
                direction = None
            if direction:
                events.append(dict(frame=str(n), track_id=identity, direction=direction))
        if n % 100 == 0:
            counter.forget(n)
            guard.forget(n)
    for event in events:
        event['vehicle_class'] = votes[event['track_id']].most_common(1)[0][0]
    return events, boxes


def evaluate(data, conditions, variant):
    by = {c: [] for c in CONDITIONS}
    every = []
    for sequence, _, rows, frames, first, references, mask in data:
        events, boxes = replay(rows, frames, variant['stitch'], variant['approach'])
        result = score(events, boxes, first, references, mask)
        every.append(result)
        by[conditions[sequence]].append(result)
    out = {'all': {k: aggregate(every)[k] for k in KEYS}}
    out.update({c: {k: aggregate(r)[k] for k in KEYS} for c, r in by.items() if r})
    return out


def label(variant):
    stitch, approach = variant['stitch'], variant['approach']
    if stitch is None:
        return 'как сейчас' if approach == 0 else f'подход к линии ≥ {approach} кадров'
    return f"склейка: max_gap {stitch['max_gap']}, IoU ≥ {stitch['overlap']}"


def main():
    archive = zipfile.ZipFile(ANNOTATIONS)
    conditions = {s: weather(archive.read(f'DETRAC-Test-Annotations-XML/{s}.xml')) for s in test_sequences()}
    development = prepare(test_sequences()[1::2], 'bytetrack')
    grid = []
    for variant in GRID:
        grid.append(dict(variant=variant, development=evaluate(development, conditions, variant)))
        print(label(variant), round(grid[-1]['development']['all']['f1'], 4), round(grid[-1]['development']['rainy']['f1'], 4), flush=True)
    # Best development F1 over all sequences; ties to the simpler variant (no stitching, shorter approach).
    best = max(grid, key=lambda g: (round(g['development']['all']['f1'], 4), g['variant']['stitch'] is None, -g['variant']['approach']))
    evaluation_data = prepare(test_sequences()[::2], 'bytetrack')
    evaluation = {'none': evaluate(evaluation_data, conditions, GRID[0]), 'chosen': evaluate(evaluation_data, conditions, best['variant'])}
    report = dict(rules=RULES, chosen=best['variant'], grid=grid, evaluation=evaluation,
                  development_conditions={c: sum(conditions[s] == c for s in test_sequences()[1::2]) for c in CONDITIONS},
                  evaluation_conditions={c: sum(conditions[s] == c for s in test_sequences()[::2]) for c in CONDITIONS},
                  protocol=__doc__.split('Usage')[0].strip())
    (ROOT/'reports/rain-rules.json').write_text(json.dumps(report, indent=1))
    lines = ['# Лишние пересечения в дождь: выбор правила на UA-DETRAC', '',
             f"Выбрано на 20 последовательностях для настройки (ByteTrack, текущие правила подсчёта): **{label(best['variant'])}**. "
             'Мотоциклы исключены (в UA-DETRAC не размечены).', '',
             '## Настройка (development), лучшие варианты', '',
             '| Вариант | F1 всего | F1 дождь | Ошибка счёта всего | Ошибка счёта дождь | Recall всего |', '|---|---:|---:|---:|---:|---:|']
    shown = sorted(grid, key=lambda g: -g['development']['all']['f1'])[:8]
    shown += [g for g in grid if g['variant']['stitch'] is None and g not in shown]
    for g in shown:
        d = g['development']
        rain = d.get('rainy', {})
        lines.append(f"| {label(g['variant'])} | {d['all']['f1']:.3f} | {rain.get('f1', float('nan')):.3f} | "
                     f"{100*d['all']['total_count_error']:+.1f}% | {100*rain.get('total_count_error', float('nan')):+.1f}% | {d['all']['recall']:.3f} |")
    lines += ['', '## Итог на 20 оценочных последовательностях (один раз)', '',
              '| Условие | Вариант | Эталон | Найдено | Совпало | Precision | Recall | F1 | Ошибка счёта |', '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for condition in ('all',) + CONDITIONS:
        for name in ('none', 'chosen'):
            r = evaluation[name].get(condition)
            if r:
                lines.append(f"| {condition} | {'как сейчас' if name == 'none' else 'выбранный'} | {r['reference']} | {r['predicted']} | {r['matched']} | "
                             f"{r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} | {100*r['total_count_error']:+.1f}% |")
    (ROOT/'reports/RAIN_RULES.md').write_text('\n'.join(lines)+'\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
