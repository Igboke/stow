from __future__ import annotations


def clamp_percent(value: float) -> float:
    return min(max(value, 0.0), 100.0)


def playlist_progress(
    current_index: int | None,
    total_items: int | None,
    item_fraction: float | None,
) -> float | None:
    """Aggregate per-item progress into an overall percentage.

    Returns ``None`` when the total or current position is unknown; the UI then
    shows an indeterminate bar rather than inventing a number. The result is
    clamped to 0-100 and the caller (``Job.apply_progress``) enforces monotonicity.
    """
    if current_index is None or total_items is None:
        return None
    if total_items < 1 or current_index < 1 or current_index > total_items:
        return None
    fraction = 0.0 if item_fraction is None else min(max(item_fraction, 0.0), 1.0)
    overall = ((current_index - 1) + fraction) / total_items * 100.0
    return clamp_percent(overall)


def completed_progress(total_items: int | None) -> float:
    if total_items is None or total_items < 1:
        return 0.0
    return 100.0
