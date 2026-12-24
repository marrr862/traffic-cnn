from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from bootstrap_detrac_models import intervals  # noqa: E402

BASE = [[10, 11, 10], [20, 22, 19], [0, 0, 0], [5, 5, 4]]


def test_identical_models_have_zero_difference():
    result = intervals({'base': BASE, 'same': BASE}, draws=500)
    assert result['same']['difference'] == 0
    assert result['same']['difference_ci'] == [0, 0]


def test_model_better_on_every_video_has_a_positive_interval():
    better = [[10, 10, 10], [20, 20, 20], [0, 0, 0], [5, 5, 5]]
    result = intervals({'base': BASE, 'better': better}, draws=500)
    assert result['better']['f1'] == 1
    assert result['better']['difference_ci'][0] >= 0
    low, high = result['base']['f1_ci']
    assert low <= result['base']['f1'] <= high


def test_models_with_different_videos_are_rejected():
    with pytest.raises(ValueError):
        intervals({'base': BASE, 'short': BASE[:2]}, draws=10)
