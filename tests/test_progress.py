from __future__ import annotations

import pytest

from stow.domain.progress import clamp_percent, completed_progress, playlist_progress


@pytest.mark.parametrize(
    ("index", "total", "fraction", "expected"),
    [
        (1, 1, 0.0, 0.0),
        (1, 1, 0.5, 50.0),
        (1, 1, 1.0, 100.0),
        (1, 5, 0.5, 10.0),
        (3, 5, 1.0, 60.0),
        (5, 5, 1.0, 100.0),
        (2, 4, 0.25, 31.25),
        (1, 5, -1.0, 0.0),
        (5, 5, 2.0, 100.0),
    ],
)
def test_playlist_progress(index: int, total: int, fraction: float, expected: float) -> None:
    assert playlist_progress(index, total, fraction) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("index", "total", "fraction"),
    [
        (None, 5, 0.5),
        (1, None, 0.5),
        (0, 5, 0.5),
        (6, 5, 0.5),
        (1, 0, 0.5),
    ],
)
def test_playlist_progress_unknowns(index: int | None, total: int | None, fraction: float) -> None:
    assert playlist_progress(index, total, fraction) is None


def test_missing_fraction_treated_as_item_start() -> None:
    assert playlist_progress(2, 5, None) == 20.0


def test_clamp_percent() -> None:
    assert clamp_percent(-5) == 0.0
    assert clamp_percent(42) == 42.0
    assert clamp_percent(105) == 100.0


def test_completed_progress() -> None:
    assert completed_progress(None) == 0.0
    assert completed_progress(0) == 0.0
    assert completed_progress(3) == 100.0
