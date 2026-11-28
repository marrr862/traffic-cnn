"""Split the UA-DETRAC counting results by weather / time of day.

UA-DETRAC labels every sequence as sunny, cloudy, rainy or night (sequence_attribute sence_weather
in the annotation XML). This script reuses the finished runs of scripts/evaluate_detrac_counting.py
(the same 20 evaluation sequences, ByteTrack, current counting rules); nothing is re-run. Each run's
saved crossings are scored as in that script, once with every predicted crossing and once without
motorcycles, which UA-DETRAC does not annotate.

Usage: python scripts/detrac_by_weather.py [--models yolov8s-long,yolo11s,yolo26s]
Outputs: reports/detrac-by-weather.json, reports/DETRAC_BY_WEATHER.md
"""
import argparse
import csv
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from evaluate_detrac_counting import ANNOTATIONS, LINE, aggregate, ignore_mask, ignored_share, parse, reference_events  # noqa: E402
from traffic_cnn.evaluation import match_events  # noqa: E402

CONDITIONS = ('sunny', 'cloudy', 'rainy', 'night')
LATE, YOUNG = 25, 15  # frames
NAMES = {'sunny': 'Солнечно', 'cloudy': 'Облачно', 'rainy': 'Дождь', 'night': 'Ночь'}


def weather(xml_text):
    found = re.search(rb'sence_weather="(\w+)"', xml_text)
    if not found:
        raise ValueError('No weather label in the annotation')
    return found.group(1).decode()


def score(folder, references, mask, motorcycles):
    """Scored like evaluate_detrac_counting.score, optionally without motorcycle crossings."""
    with (folder/'crossings.csv').open() as handle:
        predicted = list(csv.DictReader(handle))
    boxes, first = {}, {}
    with (folder/'tracks.csv').open() as handle:
        for row in csv.DictReader(handle):
            x, y, w, h = (float(row[k]) for k in ('x', 'y', 'box_width', 'box_height'))
            boxes[(row['frame'], row['track_id'])] = [x-w/2, y-h, x+w/2, y]
            first.setdefault(row['track_id'], (int(row['frame']), y))
    kept = [e for e in predicted
            if (motorcycles or e['vehicle_class'] != 'motorcycle')
            and ignored_share(boxes[(e['frame'], e['track_id'])], mask) < 0.5
            and not (first[e['track_id']][0] < 5 and (first[e['track_id']][1] > LINE[1]) == (e['direction'] == 'negative_to_positive'))]
    match = match_events(references, kept, tolerance=6)
    extra, missed = match['unmatched_predicted_events'], match['unmatched_reference_events']
    # An extra crossing within LATE frames of a missed one in the same direction is the same vehicle counted
    # outside the +-6 frame window; an extra crossing by a track born just before it is a new ID after a lost track.
    late = [e for e in extra if any(r['direction'] == e['direction'] and abs(r['frame_interval'][0]-int(e['frame'])) <= LATE for r in missed)]
    young = [e for e in extra if e not in late and int(e['frame'])-first[e['track_id']][0] <= YOUNG]
    return dict(reference=len(references), predicted=len(kept), matched=match['matched_events'],
                class_agreement=sum(p['reference']['class'] == p['predicted']['vehicle_class'] for p in match['matched_pairs']),
                frames=1, processing_fps=1, tracked_ids=0, extra=len(extra), missed=len(missed),
                extra_timing=len(late), extra_new_track=len(young))


def summarize(rows):
    total = aggregate(rows)
    result = {k: total[k] for k in ('reference', 'predicted', 'matched', 'precision', 'recall', 'f1', 'total_count_error', 'mape', 'class_accuracy')}
    result.update({k: sum(r[k] for r in rows) for k in ('extra', 'missed', 'extra_timing', 'extra_new_track')})
    return result


def percent(value, signed=False):
    return '—' if value is None else (f'{100*value:+.1f}%' if signed else f'{100*value:.1f}%')


def markdown(report):
    lines = ['# Подсчёт на UA-DETRAC по погоде и времени суток', '',
             f"20 оценочных последовательностей UA-DETRAC, ByteTrack, текущие правила подсчёта; результаты прогонов scripts/evaluate_detrac_counting.py "
             f"(outputs/detrac-models/<модель>/bytetrack), ничего не пересчитывалось. Условие — метка sence_weather из разметки UA-DETRAC.", '']
    counts = report['sequences_by_condition']
    lines += ['| Условие | Последовательностей | Эталонных пересечений |', '|---|---:|---:|']
    for c in CONDITIONS:
        lines.append(f"| {NAMES[c]} | {len(counts[c])} | {report['models'][report['main_model']]['without_motorcycles'][c]['reference']} |")
    for variant, title in (('without_motorcycles', 'без мотоциклов (не размечены в UA-DETRAC)'), ('all', 'со всеми пересечениями')):
        lines += ['', f'## Рекомендуемая модель {report["main_model"]}, {title}', '',
                  '| Условие | Эталон | Найдено | Совпало | Precision | Recall | F1 | Ошибка общего счёта | Точность класса |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        for c in (*CONDITIONS, 'total'):
            r = report['models'][report['main_model']][variant][c]
            name = '**Всего**' if c == 'total' else NAMES[c]
            lines.append(f"| {name} | {r['reference']} | {r['predicted']} | {r['matched']} | {r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} | "
                         f"{percent(r['total_count_error'], True)} | {percent(r['class_accuracy'])} |")
    lines += ['', '## Откуда ошибки (рекомендуемая модель, без мотоциклов)', '',
              f'«Не в окне»: лишнее пересечение, рядом с которым (до {LATE} кадров, то же направление) есть пропущенное эталонное — это та же машина, '
              f'засчитанная раньше или позже допуска ±6 кадров. «Новый номер»: лишнее пересечение траектории, появившейся не более чем за {YOUNG} кадров '
              'до линии, — обычно машина, которую трекер потерял и завёл заново.', '',
              '| Условие | Лишних | «не в окне» | «новый номер» | прочие | Пропущено | Пропущено на самом деле (≈) |', '|---|---:|---:|---:|---:|---:|---:|']
    for c in (*CONDITIONS, 'total'):
        r = report['models'][report['main_model']]['without_motorcycles'][c]
        name = '**Всего**' if c == 'total' else NAMES[c]
        lines.append(f"| {name} | {r['extra']} | {r['extra_timing']} | {r['extra_new_track']} | {r['extra']-r['extra_timing']-r['extra_new_track']} | {r['missed']} | {max(r['missed']-r['extra_timing'],0)} |")
    lines += ['', '## F1 по моделям (без мотоциклов)', '', '| Модель | ' + ' | '.join(NAMES[c] for c in CONDITIONS) + ' | Всего |',
              '|---|' + '---:|'*(len(CONDITIONS)+1)]
    for model, data in report['models'].items():
        cells = [f"{data['without_motorcycles'][c]['f1']:.3f}" for c in (*CONDITIONS, 'total')]
        lines.append(f"| {model} | " + ' | '.join(cells) + ' |')
    m = report['models'][report['main_model']]['without_motorcycles']
    lines += ['', '## Выводы', '',
              f"- Хуже всего дождь: F1 {m['rainy']['f1']:.3f}, ошибка счёта {percent(m['rainy']['total_count_error'], True)}. Пропусков почти нет "
              f"(recall {m['rainy']['recall']:.3f}), а из {m['rainy']['extra']} лишних пересечений {m['rainy']['extra_new_track']} — машины, получившие новый номер "
              "прямо перед линией: трекер теряет машину (вероятно, из-за неустойчивых детекций в дождь) и заводит её заново, и она считается второй раз.",
              f"- Ночь — неожиданно лучшая группа (F1 {m['night']['f1']:.3f}); возможно, потому что в ночных сценах меньше машин ({m['night']['reference']} пересечений на {len(counts['night'])} видео) и меньше перекрытий.",
              f"- Низкая полнота в солнечную погоду (recall {m['sunny']['recall']:.3f}) почти целиком объясняется временем: {m['sunny']['extra_timing']} из "
              f"{m['sunny']['missed']} «пропущенных» машин засчитаны, но раньше или позже окна ±6 кадров; по-настоящему пропущено около "
              f"{max(m['sunny']['missed']-m['sunny']['extra_timing'], 0)}.",
              "- Порядок условий одинаков для всех трёх моделей; YOLO26s лучше остальных именно в дождь, где важнее всего устойчивая детекция.",
              "- Возможное улучшение для дождя: склеивать новую траекторию с недавно потерянной поблизости (повторная идентификация) или требовать "
              "больший возраст траектории у самой линии."]
    lines += ['', 'Ограничения: в каждой группе 4–6 последовательностей и 58–140 эталонных пересечений, поэтому различия в несколько пунктов F1 '
              'находятся в пределах случайного разброса. Погода и камера (место съёмки) в UA-DETRAC связаны, поэтому разница между '
              'группами отражает и условия съёмки, и конкретные сцены.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--models', default='yolov8s-long,yolo11s,yolo26s')
    args = parser.parse_args()
    models = args.models.split(',')
    runs = {m: json.loads((ROOT/'reports'/f'detrac-model-{m}.json').read_text()) for m in models}
    sequences = runs[models[0]]['sequences']
    archive = zipfile.ZipFile(ANNOTATIONS)
    data = {}
    for sequence in sequences:
        xml_text = archive.read(f'DETRAC-Test-Annotations-XML/{sequence}.xml')
        ignored, frames = parse(xml_text)
        data[sequence] = (weather(xml_text), reference_events(frames), ignore_mask(ignored))
    by_condition = {c: [s for s in sequences if data[s][0] == c] for c in CONDITIONS}
    report = dict(main_model=models[0], sequences_by_condition=by_condition, models={})
    for model in models:
        if runs[model]['sequences'] != sequences:
            raise ValueError(f'{model} was evaluated on other sequences')
        result = {}
        for variant, motorcycles in (('all', True), ('without_motorcycles', False)):
            rows = {s: score(ROOT/f'outputs/detrac-models/{model}/bytetrack/{s}', data[s][1], data[s][2], motorcycles) for s in sequences}
            if motorcycles:
                saved = runs[model]['per_sequence']['bytetrack']
                if any((rows[s]['predicted'], rows[s]['matched']) != (saved[s]['predicted'], saved[s]['matched']) for s in sequences):
                    raise ValueError(f'Rescoring {model} does not reproduce its saved report')
            result[variant] = {c: summarize([rows[s] for s in by_condition[c]]) for c in CONDITIONS}
            result[variant]['total'] = summarize(list(rows.values()))
        report['models'][model] = result
    (ROOT/'reports/detrac-by-weather.json').write_text(json.dumps(report, indent=1))
    (ROOT/'reports/DETRAC_BY_WEATHER.md').write_text(markdown(report))
    print(markdown(report))


if __name__ == '__main__':
    main()
