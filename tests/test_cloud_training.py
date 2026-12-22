"""Pausing long trainings before a cloud session ends, and the Kaggle notebook that relies on it."""
import ast
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts import run_experiment

ROOT = Path(__file__).resolve().parents[1]


class CloudTrainingTests(unittest.TestCase):
    def test_pause_only_when_the_next_epoch_might_not_fit(self):
        with mock.patch.object(run_experiment, 'perf_counter', side_effect=[3600, 7200, 10800]):
            after_save = run_experiment.stop_before(4, 0)  # one hour per epoch, four-hour limit
            after_save(SimpleNamespace(epoch=0, epochs=20, stop=False))
            after_save(SimpleNamespace(epoch=1, epochs=20, stop=False))
            with self.assertRaises(run_experiment.SessionLimit):
                after_save(SimpleNamespace(epoch=2, epochs=20, stop=False))
        with mock.patch.object(run_experiment, 'perf_counter', side_effect=[99999]):
            run_experiment.stop_before(4, 0)(SimpleNamespace(epoch=19, epochs=20, stop=False))  # the last epoch always finishes

    def test_notebook_code_is_valid_and_uses_existing_options(self):
        notebook = json.loads((ROOT/'notebooks/train_kaggle.ipynb').read_text(encoding='utf-8'))
        script = (ROOT/'scripts/run_experiment.py').read_text(encoding='utf-8')
        code = ''
        for cell in notebook['cells']:
            if cell['cell_type'] == 'code':
                code += '\n'.join(line for line in ''.join(cell['source']).split('\n') if not line.startswith(('!', '%')))+'\n'
        options = {node.value for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Constant)
                   and isinstance(node.value, str) and node.value.startswith('--') and ' ' not in node.value}
        self.assertIn('--max-hours', options)
        for option in options:
            self.assertIn(f"'{option}'", script)


if __name__ == '__main__':
    unittest.main()
