"""O PC não pode suspender enquanto a fila roda."""

import os

import pytest

from r6rounds import power


def test_asks_windows_to_stay_awake_and_releases_after(monkeypatch):
    calls = []
    monkeypatch.setattr(power, "_set_state", lambda flags: calls.append(flags) or True)
    logs = []
    with power.stay_awake(logs.append) as active:
        assert active
        assert calls == [power.ES_CONTINUOUS | power.ES_SYSTEM_REQUIRED]
    assert calls[-1] == power.ES_CONTINUOUS            # pedido retirado no fim
    assert any("suspensão" in line for line in logs)


def test_released_even_if_the_queue_fails(monkeypatch):
    calls = []
    monkeypatch.setattr(power, "_set_state", lambda flags: calls.append(flags) or True)
    with pytest.raises(RuntimeError):
        with power.stay_awake():
            raise RuntimeError("erro no meio da fila")
    assert calls[-1] == power.ES_CONTINUOUS


@pytest.mark.skipif(os.name != "nt", reason="só no Windows")
def test_real_windows_call():
    assert power.keep_awake(True) and power.keep_awake(False)


def test_does_nothing_outside_windows(monkeypatch):
    monkeypatch.setattr(power.os, "name", "posix")
    with power.stay_awake() as active:
        assert active is False
