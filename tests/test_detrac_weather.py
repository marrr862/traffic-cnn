import unittest
from scripts.detrac_by_weather import summarize, weather


class WeatherBreakdownTests(unittest.TestCase):
    def test_weather_label_from_annotation(self):
        xml = b'<sequence name="MVI_1"><sequence_attribute camera_state="stable" sence_weather="night"/></sequence>'
        self.assertEqual(weather(xml), 'night')
        with self.assertRaises(ValueError):
            weather(b'<sequence name="MVI_1"/>')

    def test_summary_adds_up_sequences(self):
        row = dict(reference=10, predicted=12, matched=9, class_agreement=9, frames=1, processing_fps=1, tracked_ids=0,
                   extra=3, missed=1, extra_timing=1, extra_new_track=2)
        total = summarize([row, dict(row, reference=0, predicted=0, matched=0, class_agreement=0, extra=0, missed=0,
                                     extra_timing=0, extra_new_track=0)])
        self.assertEqual((total['reference'], total['predicted'], total['matched']), (10, 12, 9))
        self.assertAlmostEqual(total['f1'], 2*9/22)
        self.assertEqual((total['extra'], total['extra_new_track']), (3, 2))


if __name__ == '__main__':
    unittest.main()
