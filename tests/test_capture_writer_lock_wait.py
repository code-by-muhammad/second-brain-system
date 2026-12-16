"""A capture made while another process holds writer.lock is saved once the lock is free, or not at all."""
import subprocess
import sys
import textwrap
import time

import pytest
from filelock import Timeout

import brain_settings as cfg
import brain_store as store

HOLDER = textwrap.dedent('''
    import sys, time
    from pathlib import Path
    from filelock import FileLock
    lock, ready, seconds = sys.argv[1], Path(sys.argv[2]), float(sys.argv[3])
    with FileLock(lock, timeout=5):
        ready.write_text('held')
        time.sleep(seconds)
''')


@pytest.fixture
def brain(tmp_path, monkeypatch):
    root, vault = tmp_path/'runtime', tmp_path/'vault'
    state = root/'state'
    state.mkdir(parents=True); vault.mkdir(); (root/'logs').mkdir()
    for module in (cfg, store):
        monkeypatch.setattr(module, 'ROOT', root)
        monkeypatch.setattr(module, 'VAULT', vault)
        monkeypatch.setattr(module, 'STATE', state)
    monkeypatch.setattr(cfg, 'ROLE', 'maintainer')
    monkeypatch.setattr(cfg, 'DEVICE_ID', 'synthetic-lock-wait-host')
    return vault, state


def hold_writer_lock(state, seconds):
    ready = state/'holder-ready'
    holder = subprocess.Popen([sys.executable, '-c', HOLDER, str(state/'writer.lock'), str(ready), str(seconds)])
    deadline = time.monotonic()+30
    while not ready.exists():
        assert holder.poll() is None and time.monotonic() < deadline, 'lock holder did not start'
        time.sleep(0.05)
    return holder


def capture():
    return store.capture('synthetic-lock-wait', 'Synthetic milestone', 'Explicit synthetic result.',
                         'synthetic-client', 'synthetic://lock-wait')


def captures(vault):
    folder = vault/'00-Inbox/AI-Captures'
    return sorted(folder.glob('*.md')) if folder.exists() else []


def test_capture_outwaits_a_maintenance_pass_of_the_measured_length():
    assert store.WRITE_WAIT >= 120


def test_capture_waits_for_another_process_to_release_the_lock_and_saves_once(brain):
    vault, state = brain
    holder = hold_writer_lock(state, 3)
    started = time.monotonic()
    try:
        result = capture()
    finally:
        holder.wait(30)
    assert time.monotonic()-started >= 2
    assert result['status'] == 'saved'
    assert captures(vault) == [vault/result['path']]


def test_capture_that_gives_up_writes_nothing_and_the_same_event_saves_later(brain, monkeypatch):
    vault, state = brain
    monkeypatch.setattr(store, 'WRITE_WAIT', 1)
    holder = hold_writer_lock(state, 4)
    try:
        with pytest.raises(Timeout):
            capture()
        assert captures(vault) == []
    finally:
        holder.wait(30)
    assert capture()['status'] == 'saved'
    assert capture()['status'] == 'duplicate'
    assert len(captures(vault)) == 1
