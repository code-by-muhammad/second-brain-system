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


@pytest.fixture
def held(brain):
    """Another process holds writer.lock until the test calls held(); it is freed and reaped whatever the test does."""
    state = brain[1]
    ready, release = state/'holder-ready', state/'holder-release'
    process = subprocess.Popen([sys.executable, '-c', HOLDER, str(state/'writer.lock'), str(ready), str(release)])

    def free():
        try:release.write_text('go')
        except OSError:pass
        try:return process.wait(30) == 0
        except subprocess.TimeoutExpired:
            process.kill();process.wait();return False
    try:
        deadline = time.monotonic()+30
        while not ready.exists():
            assert process.poll() is None and time.monotonic() < deadline, 'lock holder did not start'
            time.sleep(0.02)
        yield free
    finally:
        free()


@pytest.fixture
def waiting(held, monkeypatch):
    """Runs a write in a thread and returns once that write has found the lock taken and is waiting for it."""
    started, contended, waits, writers = threading.Event(), [], [], []

    class Watched(store.FileLock):
        def acquire(self, timeout=None, *args, **kwargs):
            waits.append(self.timeout if timeout is None else timeout)
            try:
                proxy = super().acquire(0)  # One attempt: it fails only while another process holds the lock.
            except Timeout:
                contended.append(True);started.set()
                return super().acquire(timeout, *args, **kwargs)
            contended.append(False);started.set()
            return proxy
    monkeypatch.setattr(store, 'FileLock', Watched)

    def run(write):
        result = {}
        writer = threading.Thread(target=lambda: result.update(write()), daemon=True)
        writers.append(writer);writer.start()
        assert started.wait(30), 'the write never reached the lock'
        assert contended == [True], 'the write found the lock free'
        return writer, result, waits
    yield run
    held()  # Free the lock before waiting for the writers, so none is left running past the test.
    for writer in writers:writer.join(30)


def capture():
    return store.capture('synthetic-lock-wait', 'Synthetic milestone', 'Explicit synthetic result.',
                         'synthetic-client', 'synthetic://lock-wait')


def captures(vault):
    folder = vault/'00-Inbox/AI-Captures'
    return sorted(folder.glob('*.md')) if folder.exists() else []


def test_the_wait_outlasts_a_measured_maintenance_pass_and_ends_before_the_codex_tool_deadline():
    assert 89 < store.WRITE_WAIT < 120


def test_capture_waits_for_another_process_to_release_the_lock_and_saves_once(brain, held, waiting):
    vault = brain[0]
    writer, result, waits = waiting(capture)
    assert waits == [store.WRITE_WAIT]
    writer.join(1)
    assert writer.is_alive() and captures(vault) == []  # Waiting at the lock, nothing written.
    assert held()
    writer.join(30)
    assert result['status'] == 'saved'
    assert captures(vault) == [vault/result['path']]


def test_capture_that_gives_up_writes_nothing_and_the_same_event_saves_later(brain, held, monkeypatch):
    vault = brain[0]
    monkeypatch.setattr(store, 'WRITE_WAIT', 0.5)
    with pytest.raises(Timeout):
        capture()
    assert captures(vault) == []
    assert held()
    assert capture()['status'] == 'saved'
    assert capture()['status'] == 'duplicate'
    assert len(captures(vault)) == 1


def test_derived_page_update_also_waits_for_the_lock(brain, held, waiting):
    vault = brain[0]
    evidence = vault/'01-Projects/Synthetic.md'
    evidence.parent.mkdir(); evidence.write_text('Explicit synthetic evidence.\n', encoding='utf-8')
    writer, result, waits = waiting(lambda: store.update_current(
        '02-Areas/AI-Memory/Projects/Synthetic.md', 'Synthetic', 'Synthetic derived summary.', ['01-Projects/Synthetic.md']))
    assert waits == [store.WRITE_WAIT]
    writer.join(1)
    assert writer.is_alive()
    assert held()
    writer.join(30)
    assert result['status'] == 'saved'
