"""A capture made while another process holds writer.lock is saved once the lock is free, or not at all."""
import subprocess
import sys
import textwrap
import threading
import time

import pytest
from filelock import Timeout

import brain_settings as cfg
import brain_store as store

# Holds the lock until the test creates the release file, so no assertion depends on how fast either process runs.
HOLDER = textwrap.dedent('''
    import sys, time
    from pathlib import Path
    from filelock import FileLock
    lock, ready, release = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    with FileLock(lock, timeout=5):
        ready.write_text('held')
        while not release.exists():
            time.sleep(0.02)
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


class Holder:
    def __init__(self, state):
        self.ready, self.release = state/'holder-ready', state/'holder-release'
        self.process = subprocess.Popen([sys.executable, '-c', HOLDER, str(state/'writer.lock'), str(self.ready), str(self.release)])
        deadline = time.monotonic()+30
        while not self.ready.exists():
            assert self.process.poll() is None and time.monotonic() < deadline, 'lock holder did not start'
            time.sleep(0.02)

    def let_go(self):
        self.release.write_text('go')
        assert self.process.wait(30) == 0


def capture():
    return store.capture('synthetic-lock-wait', 'Synthetic milestone', 'Explicit synthetic result.',
                         'synthetic-client', 'synthetic://lock-wait')


def captures(vault):
    folder = vault/'00-Inbox/AI-Captures'
    return sorted(folder.glob('*.md')) if folder.exists() else []


def test_the_wait_outlasts_a_measured_maintenance_pass_and_ends_before_the_codex_tool_deadline():
    assert 89 < store.WRITE_WAIT < 120


def test_capture_waits_for_another_process_to_release_the_lock_and_saves_once(brain):
    vault, state = brain
    holder = Holder(state)
    result = {}
    writer = threading.Thread(target=lambda: result.update(capture()))
    writer.start()
    try:
        writer.join(1)
        assert writer.is_alive() and captures(vault) == []  # Still waiting while the lock is held.
    finally:
        holder.let_go()
    writer.join(30)
    assert result['status'] == 'saved'
    assert captures(vault) == [vault/result['path']]


def test_capture_that_gives_up_writes_nothing_and_the_same_event_saves_later(brain, monkeypatch):
    vault, state = brain
    monkeypatch.setattr(store, 'WRITE_WAIT', 0.5)
    holder = Holder(state)
    try:
        with pytest.raises(Timeout):
            capture()
        assert captures(vault) == []
    finally:
        holder.let_go()
    assert capture()['status'] == 'saved'
    assert capture()['status'] == 'duplicate'
    assert len(captures(vault)) == 1


def test_derived_page_update_also_waits_for_the_lock(brain):
    vault, state = brain
    evidence = vault/'01-Projects/Synthetic.md'
    evidence.parent.mkdir(); evidence.write_text('Explicit synthetic evidence.\n', encoding='utf-8')
    holder = Holder(state)
    result = {}
    writer = threading.Thread(target=lambda: result.update(store.update_current(
        '02-Areas/AI-Memory/Projects/Synthetic.md', 'Synthetic', 'Synthetic derived summary.', ['01-Projects/Synthetic.md'])))
    writer.start()
    try:
        writer.join(1)
        assert writer.is_alive()
    finally:
        holder.let_go()
    writer.join(30)
    assert result['status'] == 'saved'
