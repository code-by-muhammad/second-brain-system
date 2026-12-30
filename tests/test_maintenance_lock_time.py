"""A maintenance pass keeps saves waiting only while it writes, never while it reads the notes."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from filelock import FileLock, Timeout

import brain_maintenance as m
import brain_store as s
import brain_wiki as w
from test_maintenance_daily_portability import capture, daily_for, git_recorder, template

APP = Path(m.__file__).resolve().parent


@pytest.fixture
def reads(brain, monkeypatch):
    """Every note the pass reads, in order: its folder, and whether another program could take the writer lock then."""
    seen, original = [], m._read_derived

    def reading(path, *args, **kwargs):
        try:
            with FileLock(str(s.STATE / 'writer.lock'), timeout=0): free = True
        except Timeout: free = False
        seen.append((path.relative_to(s.VAULT).as_posix().rsplit('/', 1)[0], free))
        return original(path, *args, **kwargs)
    monkeypatch.setattr(m, '_read_derived', reading)
    return seen


CAPTURES, DAILY, PAGES = '00-Inbox/AI-Captures', '05-Daily', '02-Areas/AI-Memory'


def test_a_save_can_be_made_while_the_pass_reads(brain, reads):
    vault, _ = brain; template(vault); capture('first'); capture('second')
    page = vault / PAGES / 'Synthetic.md'; page.parent.mkdir(parents=True)
    page.write_text('---\ntype: note\n---\n# Synthetic\n', encoding='utf-8')

    assert m.maintenance(sync=False)['captures_linked'] == 2
    assert {free for folder, free in reads if folder in (CAPTURES, PAGES)} == {True}
    assert (DAILY, False) in reads  # The daily note that is about to change is read again under the lock.

    reads.clear()
    assert m.maintenance(sync=False)['captures_linked'] == 0
    assert {folder for folder, _ in reads} == {CAPTURES, DAILY, PAGES} and all(free for _, free in reads)


def test_a_daily_note_is_read_once_when_nothing_is_new(brain, reads):
    template(brain[0])
    for number in range(4): capture(f'event-{number}')
    m.maintenance(sync=False); reads.clear()
    m.maintenance(sync=False)
    assert [folder for folder, _ in reads].count(DAILY) == 1


def test_an_entry_added_during_the_scan_is_not_added_twice(brain, monkeypatch):
    template(brain[0]); saved = capture('raced-event'); asked = m._already_linked

    def linked_meanwhile(p, meta, when, seen):
        answer = asked(p, meta, when, seen)
        assert m._daily_link(p, p.read_text(encoding='utf-8'), meta, when)
        return answer
    monkeypatch.setattr(m, '_already_linked', linked_meanwhile)
    result = m.maintenance(sync=False)
    assert result['captures_linked'] == 0 and not result['review']
    assert daily_for(saved).read_text(encoding='utf-8').count('<!-- brain-capture:raced-event -->') == 1


def test_a_device_that_loses_ownership_during_the_scan_links_nothing(brain, monkeypatch):
    vault, _ = brain; template(vault); saved = capture('handed-over'); asked = m._already_linked; calls = git_recorder(monkeypatch)

    def handed_over(*args):
        control = vault / PAGES / 'Wiki/Control.md'; control.parent.mkdir(parents=True)
        control.write_text('maintainer_device_id: another-device\n', encoding='utf-8')
        return asked(*args)
    monkeypatch.setattr(m, '_already_linked', handed_over)
    result = m.maintenance()
    assert result['captures_linked'] == 0 and result['aggregation'].startswith('skipped: shared ownership')
    assert not daily_for(saved).exists() and calls == ['sync']


def published(note):
    w._stream_publish({'path': note.relative_to(s.VAULT).as_posix(), 'before': s.digest(b'before\n'), 'after': s.digest(b'after\n'),
                       'kind': 'wiki_log', 'text': 'after\n'})


either_write = pytest.mark.parametrize('write', [lambda note: s._write(note, 'after\n', 'synthetic'), published], ids=['save', 'wiki log'])


@either_write
def test_a_note_that_is_being_read_is_still_written(brain, monkeypatch, write):
    """Windows refuses to replace an open file, and the pass now reads notes while others are saved."""
    note = brain[0] / PAGES / 'Wiki/Log.md'; note.parent.mkdir(parents=True); note.write_bytes(b'before\n')
    with note.open('rb') as reader:
        monkeypatch.setattr(time, 'sleep', lambda _: reader.close())
        write(note)
    assert note.read_text(encoding='utf-8') == 'after\n'


@either_write
def test_an_edit_made_while_a_save_waits_for_the_file_is_kept(brain, monkeypatch, write):
    note = brain[0] / PAGES / 'Wiki/Log.md'; note.parent.mkdir(parents=True); note.write_bytes(b'before\n')
    refused, replace = [], os.replace

    def busy(source, target):
        if Path(target) == note and not refused:
            refused.append(target); raise PermissionError('synthetic: an editor has the file open')
        return replace(source, target)
    monkeypatch.setattr(os, 'replace', busy)
    monkeypatch.setattr(time, 'sleep', lambda _: note.write_bytes(b'owner edit\n'))
    with pytest.raises((ValueError, w.WikiTransientError)): write(note)
    assert refused and note.read_bytes() == b'owner edit\n' and not list(note.parent.glob('.brain-*'))


only_windows = pytest.mark.skipif(os.name != 'nt', reason='only Task Scheduler starts the service at low priority')


@only_windows
def test_the_passes_get_normal_disk_and_memory_priority_and_keep_the_low_cpu_priority():
    import psutil
    show = ('import ctypes, psutil; from ctypes import wintypes as w; k = ctypes.WinDLL("kernel32"); '
            'k.GetCurrentProcess.restype = w.HANDLE; v = w.ULONG(); me = psutil.Process(); '
            'k.GetProcessInformation(w.HANDLE(k.GetCurrentProcess()), 0, ctypes.byref(v), 4); '
            'print(int(me.nice()), int(me.ionice()), v.value, flush=True); ')
    # The supervisor's process as Task Scheduler starts it, then a pass it starts before and one after the change.
    program = ('import sys, subprocess; sys.path.insert(0, sys.argv[1]); import brain_process; ' + show +
               'me.ionice(psutil.IOPRIO_LOW); k.SetProcessInformation(w.HANDLE(k.GetCurrentProcess()), 0, ctypes.byref(w.ULONG(4)), 4); '
               'start = lambda: subprocess.run([sys.executable, "-c", sys.argv[2]], timeout=60); '
               'start(); brain_process.leave_low_priority(); start()')
    child = subprocess.run([sys.executable, '-B', '-c', program, str(APP), show], capture_output=True, text=True, timeout=180,
                           creationflags=psutil.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW)
    below = int(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    assert child.stdout.splitlines()[1:] == [f'{below} 1 4', f'{below} 2 5'], child.stdout + child.stderr


@only_windows
def test_the_supervisor_leaves_the_low_disk_priority_before_it_starts_anything(brain, monkeypatch):
    import runpy
    import filelock
    import brain_supervisor as supervisor
    from supervisor_fixture import install
    install(monkeypatch, supervisor); steps = []

    class EndObservation(BaseException): pass

    def started(*args, **kwargs): raise EndObservation
    monkeypatch.setattr(supervisor.processes, 'process_memory_limit', lambda *args: 1)
    monkeypatch.setattr(supervisor.processes, 'leave_low_priority', lambda *args, **kwargs: steps.append((args, kwargs)))
    monkeypatch.setattr(filelock, 'FileLock', started)
    with pytest.raises(EndObservation): runpy.run_path(supervisor.__file__, run_name='__main__')
    assert steps == [((), {})]
