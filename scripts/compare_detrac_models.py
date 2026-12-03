"""Detectors compared on UA-DETRAC counting under identical counting rules.

Each model's saved ByteTrack tracks (outputs/detrac-models/<model>/bytetrack/<sequence>/tracks.csv,
written by evaluate_detrac_counting.py --outputs ...) are replayed through the counting rules chosen
in tune_rain_rules.py (min approach 12 frames; nothing is detected or tracked again) and scored as in
tune_counting_rules.py: motorcycles left out (UA-DETRAC does not annotate them), crossings in ignored
regions and at the sequence start dropped. Only the evaluation sequences (even positions) are scored,
overall and by weather. Processing speed comes from the model's own run (reports/detrac-model-<model>.json).

Usage: python scripts/compare_detrac_models.py yolov8s-long yolo26s yolo26m-coco ...
Outputs: reports/detrac-models.json, reports/DETRAC_MODELS.md
"""
import argparse
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
sys.path.insert(0, str(ROOT))
from detrac_by_weather import CONDITIONS, NAMES, weather  # noqa: E402
from evaluate_detrac_counting import ANNOTATIONS, aggregate, test_sequences  # noqa: E402
from tune_counting_rules import prepare, score  # noqa: E402
from tune_rain_rules import replay  # noqa: E402

APPROACH = 12
KEYS = ('reference', 'predicted', 'matched', 'precision', 'recall', 'f1', 'total_count_error', 'mape', 'class_accuracy')


def compare(model, sequences, conditions):
    folder = ROOT/'outputs/detrac-models'/model/'bytetrack'
    missing = [s for s in sequences if not (folder/s/'tracks.csv').is_file()]
    if missing:
        raise ValueError(f'{model}: no saved tracks for {", ".join(missing)}')
    results = {}
    for sequence, _, rows, frames, first, references, mask in prepare(sequences, folder):
        events, boxes = replay(rows, frames, None, APPROACH)
        results[sequence] = score(events, boxes, first, references, mask)
    out = {'all': {k: aggregate(list(results.values()))[k] for k in KEYS}}
    for condition in CONDITIONS:
        part = [results[s] for s in sequences if conditions[s] == condition]
        if part:
            out[condition] = {k: aggregate(part)[k] for k in KEYS}
    run = ROOT/'reports'/f'detrac-model-{model}.json'
    if run.is_file():
        report = json.loads(run.read_text())
        out['processing_fps'] = report['aggregate']['bytetrack']['processing_fps']
        out['weights'] = report['weights']
    return out


def markdown(report):
    lines = ['# Детекторы на UA-DETRAC при одинаковых правилах подсчёта', '',
             f"{len(report['sequences'])} оценочных последовательностей, ByteTrack, минимальный подход {APPROACH} кадров; "
             'мотоциклы исключены (не размечены). Сохранённые треки каждой модели проигрываются через одни и те же правила.', '',
             '| Модель | Precision | Recall | F1 | Ошибка счёта | MAPE | Точность класса | Кадр/с | '
             + ' | '.join(f'F1 {NAMES[c]}' for c in CONDITIONS) + ' |',
             '|---|' + '---:|'*(7 + len(CONDITIONS))]
    for model, r in report['models'].items():
        a = r['all']
        fps = f"{r['processing_fps']:.1f}" if r.get('processing_fps') else '—'
        weather_f1 = ' | '.join(f"{r[c]['f1']:.3f}" if c in r else '—' for c in CONDITIONS)
        lines.append(f"| {model} | {a['precision']:.3f} | {a['recall']:.3f} | {a['f1']:.3f} | {a['total_count_error']:+.1%} | "
                     f"{a['mape']:.1%} | {a['class_accuracy']:.1%} | {fps} | {weather_f1} |")
    lines += ['', 'Модели с суффиксом -coco обучены только на COCO (нет класса van: фургоны считаются как car или truck); '
              'скорость измерена на Apple M4 (MPS), вход 960 px, и зависит от загрузки машины во время прогона.']
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('models', nargs='+', help='Folder names under outputs/detrac-models')
    args = parser.parse_args()
    archive = zipfile.ZipFile(ANNOTATIONS)
    sequences = test_sequences()[::2]
    conditions = {s: weather(archive.read(f'DETRAC-Test-Annotations-XML/{s}.xml')) for s in sequences}
    report = dict(sequences=sequences, approach=APPROACH, models={})
    for model in args.models:
        report['models'][model] = compare(model, sequences, conditions)
        a = report['models'][model]['all']
        print(f"{model}: F1 {a['f1']:.3f}, count error {a['total_count_error']:+.1%}", flush=True)
    (ROOT/'reports/detrac-models.json').write_text(json.dumps(report, indent=1))
    (ROOT/'reports/DETRAC_MODELS.md').write_text(markdown(report))


if __name__ == '__main__':
    main()
