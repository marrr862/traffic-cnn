"""Confidence intervals for the detector comparison on UA-DETRAC counting.

Paired bootstrap over whole sequences: the 20 evaluation sequences are drawn with replacement and F1 is
recomputed from the summed crossings; every model is scored on the same draws, so the interval of the
difference to the base model accounts for easy and hard videos. The crossings come from the saved tracks
under the rules of compare_detrac_models.py.

Usage: python scripts/bootstrap_detrac_models.py yolov8s-long yolo26s ... (the first model is the base)
Outputs: reports/detrac-models-ci.json, reports/DETRAC_MODELS_CI.md
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
sys.path.insert(0, str(ROOT))

DRAWS = 10_000
SEED = 42
WORKERS = 4


def f1(counts):
    """F1 from (reference, predicted, matched) in the last axis; NaN when there is nothing to count."""
    total = np.asarray(counts[..., 0]+counts[..., 1], dtype=float)
    return 2*counts[..., 2]/np.where(total > 0, total, np.nan)


def intervals(counts, draws=DRAWS, seed=SEED):
    """95% intervals of F1 and of its difference to the first model; counts: {model: [[ref, pred, matched], ...]}."""
    arrays = {model: np.asarray(rows) for model, rows in counts.items()}
    size = len(next(iter(arrays.values())))
    if any(len(a) != size for a in arrays.values()):
        raise ValueError('Every model needs the same sequences')
    index = np.random.default_rng(seed).integers(0, size, (draws, size))
    sampled = {model: f1(a[index].sum(1)) for model, a in arrays.items()}
    base = next(iter(arrays))
    result = {}
    for model, a in arrays.items():
        difference = sampled[model]-sampled[base]
        result[model] = dict(
            f1=float(f1(a.sum(0))), f1_ci=np.nanpercentile(sampled[model], [2.5, 97.5]).tolist(),
            difference=float(f1(a.sum(0))-f1(arrays[base].sum(0))),
            difference_ci=np.nanpercentile(difference, [2.5, 97.5]).tolist())
    return result


def crossings(model):
    from compare_detrac_models import APPROACH, prepare, replay, score, test_sequences
    sequences = test_sequences()[::2]
    folder = ROOT/'outputs/detrac-models'/model/'bytetrack'
    missing = [s for s in sequences if not (folder/s/'tracks.csv').is_file()]
    if missing:
        raise ValueError(f'{model}: no saved tracks for {", ".join(missing)}')
    found = {}
    for sequence, _, rows, frames, first, references, mask in prepare(sequences, folder):
        events, boxes = replay(rows, frames, None, APPROACH)
        r = score(events, boxes, first, references, mask)
        found[sequence] = [r['reference'], r['predicted'], r['matched']]
    return [found[s] for s in sequences]


def markdown(report):
    base = report['base']
    lines = ['# Доверительные интервалы F1 подсчёта на UA-DETRAC', '',
             f"Парный бутстрап по видео: {report['draws']} выборок из 20 оценочных последовательностей, seed {report['seed']}. "
             'Правила подсчёта как в DETRAC_MODELS.md.', '',
             f'| Модель | F1 | 95% интервал | Разница с {base} | 95% интервал разницы |', '|---|---:|---:|---:|---:|']
    for model, r in report['models'].items():
        difference = ['—', '—'] if model == base else [
            f"{r['difference']:+.3f}", '{:+.3f} … {:+.3f}'.format(*r['difference_ci'])]
        lines.append(f"| {model} | {r['f1']:.3f} | " + '{:.3f} … {:.3f}'.format(*r['f1_ci']) + f' | {difference[0]} | {difference[1]} |')
    lines += ['', 'Если интервал разницы включает ноль, на этих видео значимой разницы не обнаружено. Это не доказывает, что модели '
              'равны: видео всего 20, а поправка на число сравнений не делалась.']
    return '\n'.join(lines)+'\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('models', nargs='+', help='Folder names under outputs/detrac-models; the first is the base')
    models = parser.parse_args().models
    with ProcessPoolExecutor(WORKERS) as pool:
        counts = dict(zip(models, pool.map(crossings, models)))
    report = dict(base=models[0], draws=DRAWS, seed=SEED, models=intervals(counts))
    (ROOT/'reports/detrac-models-ci.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    (ROOT/'reports/DETRAC_MODELS_CI.md').write_text(markdown(report), encoding='utf-8')
    print(markdown(report))


if __name__ == '__main__':
    main()
