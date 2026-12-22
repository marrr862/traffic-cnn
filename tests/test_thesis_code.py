"""The source code printed in the thesis appendix must be the current code."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ThesisCodeTests(unittest.TestCase):
    def test_appendix_code_matches_the_program(self):
        appendix = (ROOT/'thesis/hy/06-manual.md').read_text(encoding='utf-8').split('# Հավելված Բ')[1]
        listings = re.findall(r'^```\n(.*?)\n```', appendix, flags=re.S | re.M)
        self.assertEqual(len(listings), 2)
        for listing, module in zip(listings, ('counting.py', 'calibration.py')):
            source = (ROOT/'traffic_cnn'/module).read_text(encoding='utf-8')
            source = re.sub(r'\n {8}"""Add an observation.*?"""', '', source, flags=re.S)  # docstring left out of the thesis
            for method in re.split(r'\n\n(?=def )', listing):
                with self.subTest(method=method.split('(')[0]):
                    indented = '\n'.join('    '+line if line.strip() else '' for line in method.split('\n'))
                    self.assertIn(indented, source)


if __name__ == '__main__':
    unittest.main()
