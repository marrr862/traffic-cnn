# Текст диплома

- `DIPLOM.docx` — вариант по образцу кафедры, с официальными формами. Сборка: `python scripts/build_thesis_example.py` (источники `hy/*.md` и `example/*.md`).
- `DIPLOMA.docx` — полный вариант из шести глав. Сборка: `python scripts/build_thesis_hy.py` (источники `hy/*.md`).

```sh
python -m pip install -e '.[thesis]'
python scripts/thesis_figures_hy.py    # рисунки в reports/thesis/
python scripts/build_thesis_example.py
python scripts/build_thesis_hy.py
python scripts/build_results_page.py   # docs/site/results.html
```

После открытия в Word обновите оглавление. Числа главы 5 взяты из `reports/*.json`.

Защита: речь `DEFENSE_SPEECH_hy.md`, вопросы и ответы `DEFENSE_NOTES.md`, слайды `presentation/DEFENSE.pptx` (сборка `scripts/build_defense_hy.js`).

Архив: `archive/`, русский черновик `CHAPTERS.md`.
