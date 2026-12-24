# Состояние дипломного проекта

Python-приложение: CNN YOLOv8s / YOLOv8n, ByteTrack, подсчет пересечений по одной или нескольким линиям, скорость в км/ч по гомографической калибровке дороги, плотность и уровень обслуживания (LOS A–F), тепловая карта, экспорт CSV/JSON и локальный интерфейс Streamlit на армянском языке.

Репозиторий: https://github.com/marrr862/traffic-cnn

## Данные

VisDrone2019-DET: train 6469, validation 547, test 1610 изображений; 218242 рамки train. Три точных повтора исключены, архивы проверены по SHA-256. Расширенный набор: +1024 аугментированных изображения.

MIO-TCD Localization (дорожные камеры, CC BY-NC-SA 4.0): разбиение по sha256(image_id) — 85% train (подвыборка 30000), 5% val, 10% test; класс motorized_vehicle маскируется.

UA-DETRAC: только внешняя проверка подсчета, обучение не проводилось.

Пять классов транспорта: car, van, truck, bus, motorcycle.

## Завершенные обучения

Test mAP — на test-части собственного набора данных запуска (поэтому строки с разными наборами не сравниваются напрямую; сравнение моделей на одинаковых данных — в README.md и reports/EXPERIMENT_REPORT.md).

| Запуск | Данные | Вход | Эпох | Test mAP50 | Test mAP50–95 |
|---|---|---:|---:|---:|---:|
| vehicle-augmentation-control | augmentation-control | 640 | 3 | 0.3385 | 0.1978 |
| vehicle-augmentation-expanded | augmentation-expanded | 640 | 3 | 0.3363 | 0.1972 |
| vehicle-expanded-full | visdrone-expanded-full | 640 | 3 | 0.3470 | 0.2050 |
| vehicle-finetune-full | visdrone-vehicles | 640 | 10 | 0.3441 | 0.2029 |
| vehicle-finetune-pilot | visdrone-pilot | 416 | 15 | 0.1384 | 0.0686 |
| vehicle-hires-960 | visdrone-expanded-full | 960 | 15 | 0.4594 | 0.2859 |
| vehicle-road-combined | combined-road | 640 | 8 | 0.4760 | 0.3228 |
| vehicle-road-yolov8s | combined-road | 640 | 8 | 0.5255 | 0.3610 |
| vehicle-road-yolo11s (YOLO11s, тот же рецепт) | combined-road | 640 | 8 | 0.5285 | 0.3631 |
| vehicle-road-yolo26s (YOLO26s, тот же рецепт) | combined-road | 640 | 8 | 0.5421 | 0.3716 |
| **vehicle-road-yolov8s-long** (рекомендуемая; продолжение vehicle-road-yolov8s, lr0 0.0005) | combined-road | 640 | 12 | 0.5565 | 0.3845 |
| vehicle-road-yolo26s-long (дополнительный; продолжение vehicle-road-yolo26s, batch 8) | combined-road | 640 | 12 | 0.5644 | 0.3898 |
| vehicle-road-yolo26s-long-b16 (дополнительный; то же с batch 16; Kaggle, Tesla T4) | combined-road | 640 | 12 | 0.5720 | 0.3940 |
| vehicle-road-yolo26m (дополнительный; Kaggle, Tesla T4) | combined-road | 640 | 20 | 0.6252 | 0.4352 |
| vehicle-scratch-pilot | visdrone-pilot | 416 | 15 | 0.0262 | 0.0087 |

Все запуски: seed 42, Apple M4, 16 ГБ, MPS (кроме vehicle-road-yolo26m и vehicle-road-yolo26s-long-b16). Лучшая эпоха выбирается по validation. Часть операций MPS недетерминирована.

Сравнение архитектур YOLOv8s / YOLO11s / YOLO26s при одинаковом рецепте и подсчёт на UA-DETRAC — reports/MODEL_COMPARISON.md: YOLO26s лучшая из 8-эпоховых (val mAP50–95 45,5%, F1 подсчёта 0,883), но рекомендуемой по правилу выбора на validation остаётся vehicle-road-yolov8s-long (47,2%).

Дополнительные модели, обученные после основных результатов (reports/DETRAC_MODELS.md): YOLO26s-long (batch 8: val 47,9%, F1 подсчёта 0,926; batch 16: val 48,4%, F1 0,916) и YOLO26m (val 52,1%, F1 0,913) против 47,2% и 0,920 у рекомендуемой. Значимой разницы в подсчёте не обнаружено (reports/DETRAC_MODELS_CI.md). Рекомендуемая модель намеренно не изменена: основные опыты сделаны на ней. `scripts/select_model.py` теперь выбрал бы YOLO26m, потому что видит и дополнительные запуски.

Подсчёт на UA-DETRAC по погоде (reports/DETRAC_BY_WEATHER.md, рекомендуемая модель, без мотоциклов): F1 ночью 0,962, в облачную погоду 0,929, в солнечную 0,899, в дождь 0,842. В дождь лишние пересечения дают в основном треки, появившиеся прямо у линии (вторая рамка на той же машине, брызги, отражения).

Лишние пересечения в дождь (reports/RAIN_RULES.md, scripts/tune_rain_rules.py): правило «трек должен подходить к линии не меньше 12 кадров» (`--min-approach-frames 12`, по умолчанию), выбрано на 20 dev-видео. На 20 eval-видео: дождь F1 0,842 → 0,898, ошибка счёта +29,3% → +3,4%; всего F1 0,911 → 0,920, ошибка +8,2% → +3,4%, recall 94,8% → 93,6%. Склейка треков (Tracklets) не помогла.

Обученные веса четырех основных моделей (vehicle-road-yolov8s-long, vehicle-road-yolov8s, vehicle-road-combined, vehicle-hires-960) и демонстрационные видео скачиваются командой `python scripts/download_assets.py` (релиз v1.0 на GitHub).

## Проверки и материалы

121 автоматических проверок (`python -m pytest tests`) охватывают геометрию, калибровку, смену ID, соседние машины, тайлинг, преобразование разметки, сопоставление событий, источники видео, интерфейс и обработку видео. Проверки, требующие локальных весов или результатов, пропускаются при их отсутствии. Точность CNN определяется отдельными экспериментами.

Интерфейс: http://127.0.0.1:8501. Запуск: run_app.command. Инструкции: README.md, QUICKSTART.md. Метрики: reports/EXPERIMENT_REPORT.md, reports/DETRAC_RESULTS.md, reports/DETRAC_COUNTING.md, reports/COUNTING_RULES.md, reports/MODEL_COMPARISON.md, reports/DETRAC_BY_WEATHER.md, reports/RESOLUTION_RESULTS.md. Текст: thesis/DIPLOM.docx (вариант кафедры) и thesis/DIPLOMA.docx. Презентация: thesis/presentation/DEFENSE.pptx. Выступление: thesis/DEFENSE_SPEECH_hy.md, вопросы и ответы: thesis/DEFENSE_NOTES.md.

## Что осталось

- Бланк кафедры: заполнить календарный план и проверить нумерацию (после пункта 2 идёт 4).
- Разметка демонстрационных роликов предварительная и требует независимой проверки человеком.
- Подсчёт в дождь и ночью подтвердить на новых видео: оценочные последовательности UA-DETRAC использовались несколько раз.

## Ограничения

Скорость и плотность корректны настолько, насколько корректна калибровка (плоская дорога, неподвижная камера). Смена ID может давать двойной подсчет. Первый ролик использован при разработке; второй без разметки проверяет исполнение, а не точность. Точные дубликаты удалены, но похожие сцены и независимость камер не проверены полностью. Один seed и ограниченный бюджет эпох не устанавливают надежность или максимальные возможности модели.
