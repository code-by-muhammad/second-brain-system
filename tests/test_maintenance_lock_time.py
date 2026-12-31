"""A maintenance pass keeps saves waiting only while it writes, never while it reads the notes."""
import os
import subprocess
import sys
import time
from datetime import datetime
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
    # Everything is read without the lock. What has to be written is read again under it, just before.
    assert [free for folder, free in reads if folder == CAPTURES] == [True, True, False, False]
    assert (DAILY, False) in reads and (PAGES, True) in reads and (PAGES, False) not in reads

    reads.clear()
    assert m.maintenance(sync=False)['captures_linked'] == 0
    assert {folder for folder, _ in reads} == {CAPTURES, DAILY, PAGES} and all(free for _, free in reads)


@pytest.mark.parametrize('case', ['no template', 'unreadable daily note', 'edited entry'])
def test_captures_that_only_need_the_owner_do_not_keep_a_save_waiting(brain, reads, case):
    vault, _ = brain; saved = [capture(f'event-{number}') for number in range(3)]; daily = daily_for(saved[0])
    if case == 'edited entry':
        template(vault); m.maintenance(sync=False)
        daily.write_text(daily.read_text(encoding='utf-8').replace('Saved milestone and evidence', 'Mine'), encoding='utf-8')
    elif case == 'unreadable daily note':
        template(vault); daily.parent.mkdir(); daily.write_bytes(b'\xff')
    reads.clear(); result = m.maintenance(sync=False)
    assert len(result['review']) == 3 and result['captures_linked'] == 0
    assert all(free for _, free in reads)
    assert len([folder for folder, _ in reads if folder != CAPTURES]) == 1


def test_a_daily_note_is_read_once_when_nothing_is_new(brain, reads):
    template(brain[0])
    for number in range(4): capture(f'event-{number}')
    m.maintenance(sync=False); reads.clear()
    m.maintenance(sync=False)
    assert [folder for folder, _ in reads].count(DAILY) == 1


@pytest.fixture
def during(monkeypatch):
    """Do something once, right after the pass has read this file for the first time."""
    def install(path, action):
        original, done = m._read_derived, []

        def reading(target):
            result = original(target)
            if target == path and not done: done.append(target); action()
            return result
        monkeypatch.setattr(m, '_read_derived', reading)
    return install


def test_an_entry_added_during_the_scan_is_not_added_twice(brain, during):
    path = template(brain[0]); saved = capture('raced-event'); p = s.safe_path(saved['path'])

    def another_program():
        raw = p.read_text(encoding='utf-8'); meta = m.parse_meta(raw)
        assert m._daily_link(p, raw, meta, m.bounded_capture_datetime(meta['captured_at']))
    during(path, another_program); result = m.maintenance(sync=False)
    assert result['captures_linked'] == 0 and not result['review']
    assert daily_for(saved).read_text(encoding='utf-8').count('<!-- brain-capture:raced-event -->') == 1


@pytest.mark.parametrize('new', [True, False], ids=['a new capture', 'nothing new'])
def test_a_device_that_loses_ownership_during_the_scan_links_and_reports_nothing(brain, during, monkeypatch, new):
    vault, _ = brain; template(vault); saved = capture('handed-over'); calls = git_recorder(monkeypatch)
    if not new: m.maintenance(sync=False)
    before = daily_for(saved).exists(); (vault / CAPTURES / 'zz.md').write_text('# No metadata\n', encoding='utf-8')

    def handed_over():
        control = vault / PAGES / 'Wiki/Control.md'; control.parent.mkdir(parents=True)
        control.write_text('maintainer_device_id: another-device\n', encoding='utf-8')
    during(s.safe_path(saved['path']), handed_over); result = m.maintenance()
    assert result['captures_linked'] == 0 and result['aggregation'].startswith('skipped: shared ownership')
    assert not result['review']  # They are for the owner of the device that links.
    assert daily_for(saved).exists() == before and calls == ['sync']


def test_a_title_that_the_owner_corrects_during_the_scan_is_the_one_that_is_linked(brain, during):
    path = template(brain[0]); saved = capture('corrected', title='Before'); p = s.safe_path(saved['path'])
    during(path, lambda: p.write_text(p.read_text(encoding='utf-8').replace('# Before', '# After'), encoding='utf-8'))
    assert m.maintenance(sync=False)['captures_linked'] == 1
    assert '— After\n' in daily_for(saved).read_text(encoding='utf-8')


def test_a_capture_that_is_moved_during_the_scan_gets_no_entry(brain, during):
    path = template(brain[0]); saved = capture('moved'); p = s.safe_path(saved['path'])
    during(path, lambda: p.rename(brain[0] / 'moved.md')); result = m.maintenance(sync=False)
    assert result['captures_linked'] == 0 and [row['path'] for row in result['review']] == [saved['path']]
    assert not (brain[0] / DAILY).exists()


def test_an_owner_text_below_a_marker_is_not_kept_for_the_whole_pass(brain):
    marker, identity = '<!-- brain-capture:long -->', '- **What**'
    entries = m._daily_entries('\n'.join([marker, 'x' * 1_000_000, marker[:-4] + 'y' * 1_000_000, '<!-- brain-capture:b -->', identity]))
    assert entries == {marker: None, '<!-- brain-capture:b -->': identity}


@pytest.mark.parametrize('day', ['0001-01-01', '9999-12-31'])
def test_a_date_without_a_day_before_or_after_does_not_end_the_pass(brain, monkeypatch, day):
    vault, _ = brain; template(vault); saved = capture('valid'); calls = git_recorder(monkeypatch)
    (vault / CAPTURES / 'zz.md').write_text(f'---\ncaptured_at: "{day}T00:00:00+00:00"\nevent_id: edge\nsource_app: test\n---\n# Edge\n', encoding='utf-8')
    result = m.maintenance()
    assert result['captures_linked'] == 1 and daily_for(saved).exists() and calls == ['sync']
    assert [row['path'] for row in result['review']] == [CAPTURES + '/zz.md']
    # Only a new daily note needs the other two days.
    name = datetime.fromisoformat(day).strftime('%Y-%m-%d-%A.md')
    (vault / DAILY / name).write_text('## Work Log\n', encoding='utf-8')
    result = m.maintenance()
    assert result['captures_linked'] == 1 and not result['review']


@pytest.mark.parametrize('call', range(1, 5))
def test_a_capture_that_becomes_a_link_at_any_moment_is_reviewed_and_git_still_runs(brain, monkeypatch, call):
    template(brain[0]); saved = capture('becomes-a-link'); calls = git_recorder(monkeypatch)
    asked, original = [], m._capture_link

    def linked(path):
        asked.append(path)
        if len(asked) >= call: raise ValueError('synthetic linked path')
        return original(path)
    monkeypatch.setattr(m, '_capture_link', linked); result = m.maintenance()
    assert len(asked) >= call and [row['path'] for row in result['review']] == [saved['path']]
    assert not daily_for(saved).exists() and calls == ['sync']


def test_the_reviews_keep_the_order_of_the_captures_and_survive_a_failed_cleanup(brain, monkeypatch):
    vault, _ = brain; folder = vault / CAPTURES; folder.mkdir(parents=True)
    (folder / 'a.md').write_text('---\ncaptured_at: "2026-12-30T09:00:00+05:00"\nevent_id: a\nsource_app: test\n---\n# A\n', encoding='utf-8')
    (folder / 'b.md').write_text('# No metadata\n', encoding='utf-8')
    page = vault / PAGES / 'Synthetic.md'; page.parent.mkdir(parents=True)
    page.write_text(s.note_text({'sources': ['missing.md']}, '# Synthetic\n'), encoding='utf-8')

    def failing(): raise OSError('synthetic cleanup failure')
    monkeypatch.setattr(w, 'cleanup', failing)
    with pytest.raises(OSError): m.maintenance(sync=False)
    status = s.bounded_json_file(s.STATE / 'maintenance-status.json', 1_000_000)
    assert [Path(row['path']).name for row in status['review']] == ['a.md', 'b.md', 'Synthetic.md']


@pytest.mark.skipif(os.name != 'nt', reason='only Windows refuses to replace an open file')
def test_a_note_that_is_being_read_is_still_written(brain, monkeypatch):
    """The pass now reads notes while others are saved, and on a busy disk one read takes most of a second."""
    note = brain[0] / PAGES / 'Synthetic.md'; note.parent.mkdir(parents=True); note.write_bytes(b'before\n'); waited = []
    with note.open('rb') as reader:
        def wait(seconds):
            waited.append(seconds)
            if sum(waited) >= 1.5: reader.close()
        monkeypatch.setattr(time, 'sleep', wait)
        s._write(note, 'after\n', 'synthetic')
    assert waited and note.read_text(encoding='utf-8') == 'after\n'


@pytest.fixture
def busy(brain, monkeypatch):
    """A note that cannot be replaced at once; what is given to it happens while the save waits."""
    note = brain[0] / PAGES / 'Synthetic.md'; note.parent.mkdir(parents=True); note.write_bytes(b'before\n')
    refused, replace = [], os.replace

    def refuse_once(source, target):
        if Path(target) == note and not refused:
            refused.append(target); raise PermissionError('synthetic: an editor has the file open')
        return replace(source, target)

    def meanwhile(action):
        monkeypatch.setattr(os, 'replace', refuse_once); monkeypatch.setattr(time, 'sleep', lambda _: action(note))
        return note
    return meanwhile


def test_a_save_gives_up_two_seconds_after_it_began_however_long_a_look_at_the_note_takes(monkeypatch):
    import brain_settings as cfg
    clock = [100.0]

    def later(seconds): clock[0] += seconds

    def refused(*_): raise PermissionError('synthetic')
    monkeypatch.setattr(time, 'monotonic', lambda: clock[0]); monkeypatch.setattr(time, 'sleep', later)
    monkeypatch.setattr(os, 'replace', refused)
    with pytest.raises(PermissionError): cfg.replace('new', 'note', lambda: later(.3))
    assert 102 <= clock[0] < 102.4


def test_an_edit_made_while_a_save_waits_for_the_file_is_kept(busy):
    note = busy(lambda note: note.write_bytes(b'owner edit\n'))
    with pytest.raises(ValueError): s._write(note, 'after\n', 'synthetic')
    assert note.read_bytes() == b'owner edit\n' and not list(note.parent.glob('.brain-*'))


def test_a_new_spelling_of_the_name_given_while_a_save_waits_is_kept(busy):
    def renamed(note): note.rename(note.with_name('between.md')).rename(note.with_name('SYNTHETIC.md'))
    note = busy(renamed)
    with pytest.raises(ValueError): s._write(note, 'after\n', 'synthetic')
    assert [path.name for path in note.parent.iterdir()] == ['SYNTHETIC.md'] and note.with_name('SYNTHETIC.md').read_bytes() == b'before\n'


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


@only_windows
def test_a_refused_priority_does_not_stop_the_service_or_the_other_priorities(monkeypatch):
    import ctypes
    import psutil
    import brain_process
    asked = []

    def refuse(name, error):
        def refused(*_, **__): asked.append(name); raise error
        return refused
    monkeypatch.setattr(ctypes, 'WinDLL', refuse('memory', OSError('synthetic')))
    monkeypatch.setattr(psutil.Process, 'ionice', refuse('disk', psutil.AccessDenied()))
    monkeypatch.setattr(psutil.Process, 'nice', refuse('processor', OSError('synthetic')))
    brain_process.leave_low_priority(cpu=True)
    assert asked == ['memory', 'disk', 'processor']
