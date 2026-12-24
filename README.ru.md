# Анализ транспортного потока по видео с камеры

Дипломная работа «Երթևեկության հոսքի վերլուծության ծրագրային միջոցի մշակում՝ փաթույթային նեյրոնային ցանցերի կիրառմամբ» (Ղազարյան Մարիամ Սարգիսի). Основная документация на армянском: [README.md](README.md). Все результаты на одной странице: https://marrr862.github.io/traffic-cnn/site/results.html

Программа находит машины на видео свёрточной сетью (YOLOv8), отслеживает их (по умолчанию ByteTrack) и вычисляет:

- пересечения одной или нескольких линий по направлениям и классам (car, van, truck, bus, motorcycle);
- интенсивность (машин в час), в том числе по интервалам времени;
- при калибровке дороги: скорость (км/ч), плотность, уровень обслуживания LOS A–F, пересечения по полосам и проверку q = k·v;
- тепловую карту и траектории.

## Установка и запуск

Python 3.10–3.13.

```sh
git clone https://github.com/marrr862/traffic-cnn.git
cd traffic-cnn
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python scripts/download_assets.py
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Откройте http://127.0.0.1:8501. На подготовленном Mac можно запустить `run_app.command`. Подробности: [QUICKSTART.md](QUICKSTART.md).

## Командная строка

```sh
traffic-cnn analyze --video data/video/vehicles.mp4 \
  --weights runs/experiments/vehicle-road-yolov8s-long/weights/best.pt --output outputs/my-run \
  --line 0 1296 3839 1296 --extra-line 0 1700 3839 1700 \
  --calibration configs/calibration-vehicles.json --imgsz 960 --device mps
```

| Параметр | Назначение |
|---|---|
| `--tracker` | один из шести сравненных трекеров, по умолчанию `bytetrack` |
| `--tile 640` | детекция по тайлам для мелких машин; без `botsort-reid` и `deepocsort` |
| `--min-track-age`, `--min-approach-frames` | минимальный возраст трека (10) и подход к линии (12 кадров); ниже 25 кадр/с считаются по времени |
| `--start-crossings` | засчитывать машины, пересёкшие линию до начала записи |
| `--time-scale` | во сколько раз ускорено видео |
| `--video rtsp://… --max-seconds 120` | живой поток; для YouTube нужен `pip install -e '.[live]'` |

Полный список: `traffic-cnn analyze --help`.

## Модели

Рекомендуется **vehicle-road-yolov8s-long**, выбрана по наибольшему val mAP50–95 (47,2%) среди 12 основных обучений.

| Модель | VisDrone, mAP50 (960) | MIO-TCD, mAP50 (640) |
|---|---:|---:|
| vehicle-hires-960 (только VisDrone) | 45,9% | 15,1% |
| vehicle-road-combined (YOLOv8n) | 43,0% | 83,7% |
| vehicle-road-yolov8s | 48,0% | 86,8% |
| **vehicle-road-yolov8s-long** | **51,4%** | **90,2%** |

Обученная позже YOLO26m точнее на картинках (val 52,1%), но считает не лучше (F1 0,913 против 0,920) и медленнее, поэтому рекомендуемая модель не изменена: [DETRAC_MODELS](reports/DETRAC_MODELS.md). Значимой разницы в подсчёте между моделями на 20 видео не обнаружено: [DETRAC_MODELS_CI](reports/DETRAC_MODELS_CI.md).

Все 12 основных обучений: [reports/EXPERIMENT_REPORT.md](reports/EXPERIMENT_REPORT.md). YOLOv8s, YOLO11s и YOLO26s: [reports/MODEL_COMPARISON.md](reports/MODEL_COMPARISON.md).

## Проверка подсчёта

UA-DETRAC не использовался в обучении. На 20 видео выбраны правила, на других 20 (388 пересечений, без мотоциклов) получено: recall 93,6%, F1 0,920, ошибка общего счёта +3,4%. На видео с трассы засчитано 9 машин из 10 без лишних. Подробнее: [COUNTING_RULES](reports/COUNTING_RULES.md), [RAIN_RULES](reports/RAIN_RULES.md), [DETRAC_BY_WEATHER](reports/DETRAC_BY_WEATHER.md).

## Файлы результата

| Файл | Содержимое |
|---|---|
| annotated.mp4 | рамки, номера, траектории, скорость, линии |
| crossings.csv, line_crossings.csv | пересечения основной линии и всех линий |
| tracks.csv, tracks_summary.csv | наблюдения и сводка по трекам |
| frame_stats.csv, flow_windows.csv | статистика по кадрам и интервалам |
| heatmap.png, trajectories.png | тепловая карта и траектории |
| summary.json | все показатели и параметры |

## Тесты

```sh
python -m pytest tests
```

121 тестов проверяют логику программы, но не точность CNN. Тесты, которым нужны веса и видео, без них пропускаются.

## Ограничения

- Оценочные видео UA-DETRAC использовались несколько раз, поэтому F1 может быть немного завышен. Ночь и дождь проверены на 4–6 видео каждое, снег и туман не проверены.
- Скорость и плотность точны настолько, насколько точна калибровка (плоская дорога, неподвижная камера). С радаром скорость не сравнивалась.
- Эталон видео с трассы предварительный.
- В MIO-TCD кадры одной камеры могли попасть и в обучение, и в тест.
- MIO-TCD распространяется по лицензии CC BY-NC-SA 4.0 (некоммерческое использование).
