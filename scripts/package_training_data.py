"""Pack the prepared training data and starting checkpoints into one zip for a cloud GPU (Kaggle, Colab).

The zip holds data/visdrone-vehicles and data/mio-tcd-yolo (images and labels for train, val and test),
the training lists rewritten with paths relative to the list file (./images/...), which Ultralytics
resolves wherever the data is unpacked, and the 8-epoch checkpoints that the longer runs start from.
Images are stored without recompression (they are JPEGs already).

Usage: python scripts/package_training_data.py [--out deliverables/kaggle/traffic-cnn-data.zip]
Upload the zip as a private Kaggle dataset; Kaggle unpacks it. See notebooks/train_kaggle.ipynb.
"""
import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'data'
FOLDERS = ['visdrone-vehicles/images/train', 'visdrone-vehicles/images/train-expanded',
           'visdrone-vehicles/images/val', 'visdrone-vehicles/images/test',
           'visdrone-vehicles/labels', 'mio-tcd-yolo/images', 'mio-tcd-yolo/labels']
LISTS = ['visdrone-vehicles/augmentation-full-train.txt', 'mio-tcd-yolo/train-subset.txt']
WEIGHTS = ['vehicle-road-yolov8s', 'vehicle-road-yolo26s', 'vehicle-road-yolo11s']


def portable(list_path):
    """Rewrite absolute image paths as ./relative to the list's folder, checking every file exists."""
    base = (DATA/list_path).parent  # MIO-TCD images are symlinks: compare paths as written, not resolved
    lines = []
    for line in (DATA/list_path).read_text().split():
        image = Path(line)
        if not image.is_file():
            raise FileNotFoundError(image)
        lines.append('./'+image.relative_to(base).as_posix())
    return '\n'.join(lines)+'\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', default='deliverables/kaggle/traffic-cnn-data.zip')
    args = parser.parse_args()
    out = ROOT/args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_suffix('.partial')
    lists = {list_path: portable(list_path) for list_path in LISTS}
    count = 0
    with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_STORED, allowZip64=True) as archive:
        for folder in FOLDERS:
            for path in sorted((DATA/folder).rglob('*')):
                if path.is_file() and path.suffix in ('.jpg', '.jpeg', '.png', '.txt'):
                    archive.write(path, 'data/'+path.relative_to(DATA).as_posix())
                    count += 1
        for list_path, text in lists.items():
            archive.writestr('data/'+list_path, text)
        for name in WEIGHTS:
            archive.write(ROOT/f'runs/experiments/{name}/weights/best.pt', f'weights/{name}.pt')
    temporary.replace(out)
    print(f'{out.relative_to(ROOT)}: {count} data files, {out.stat().st_size/1e9:.2f} GB', flush=True)


if __name__ == '__main__':
    main()
