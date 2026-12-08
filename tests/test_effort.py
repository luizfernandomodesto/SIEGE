"""Uso do computador: o modo leve usa menos do PC, o rápido é o de antes."""

from __future__ import annotations

import pytest

from r6rounds import effort


@pytest.fixture
def restore_mode():
    before = effort.mode()
    yield
    effort.set_mode(before)


def test_light_mode_uses_one_video_and_few_cores(restore_mode):
    from r6rounds.analyze import ocr_helpers
    from r6rounds.job import analysis_workers
    from r6rounds.video import decode_threads

    effort.set_mode(effort.LIGHT)
    assert effort.light()
    assert [analysis_workers(n) for n in (4, 6, 12, 32)] == [1, 1, 1, 1]
    assert [ocr_helpers(n) for n in (4, 6, 12, 32)] == [0, 0, 0, 0]
    assert decode_threads() == 2


def test_fast_mode_is_what_the_queue_did_before(restore_mode):
    from r6rounds.analyze import ocr_helpers
    from r6rounds.job import analysis_workers

    effort.set_mode(effort.FAST)
    assert not effort.light()
    assert [analysis_workers(n) for n in (4, 6, 12)] == [1, 2, 2]
    assert [ocr_helpers(n) for n in (1, 2, 4, 6, 8, 12, 16, 32)] == [0, 0, 1, 0, 1, 2, 3, 3]


def test_labels_map_back_to_modes_and_unknown_is_light(restore_mode):
    assert effort.mode_from_label(effort.LABELS[effort.FAST]) == effort.FAST
    assert effort.mode_from_label(effort.LABELS[effort.LIGHT]) == effort.LIGHT
    assert effort.mode_from_label("qualquer coisa") == effort.LIGHT
    assert effort.set_mode("outro") == effort.LIGHT


def test_command_line_and_tests_keep_the_fast_mode_by_default():
    import importlib

    fresh = importlib.reload(effort)
    assert fresh.mode() == fresh.FAST


def test_light_mode_keeps_to_a_third_of_the_cores(restore_mode):
    """12 núcleos: 4 (um sim, um não: núcleos de verdade diferentes); no mínimo 2."""
    import os

    assert effort.pick_cpus(list(range(12))) == [0, 2, 4, 6]
    assert effort.pick_cpus(list(range(16))) == [0, 2, 4, 6, 8]
    assert effort.pick_cpus([0, 1]) == [0, 1] and effort.pick_cpus([3]) == [3]
    if not hasattr(os, "sched_getaffinity"):
        return
    everything = os.sched_getaffinity(0)
    effort.set_mode(effort.LIGHT)
    assert os.sched_getaffinity(0) == set(effort.pick_cpus(sorted(everything)))
    effort.set_mode(effort.FAST)
    assert os.sched_getaffinity(0) == everything
