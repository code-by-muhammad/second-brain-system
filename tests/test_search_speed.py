"""What kept a search slow: an abandoned call that never ended, files read again, no statistics, a low priority, a cold file cache."""
import ast
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
from types import SimpleNamespace

import anyio
import pytest

import brain_index_reconcile as reconcile
import brain_process
import brain_settings as cfg
import brain_store as store

APP = Path(__file__).resolve().parents[1] / 'app'


def shipped_search(search_notes, read_ahead=lambda path: None):
    """brain_search with its own guard, as brain_server registers it; importing the server would start its runtime."""
    import functools
    from itertools import zip_longest
    tree = ast.parse((APP / 'brain_server.py').read_text(encoding='utf-8'))
    nodes = [n for n in tree.body if getattr(n, 'name', None) in ('uncancelled', 'brain_search')]
    scope = {'store': store, 'json': json, 'functools': functools, 'zip_longest': zip_longest, 'anyio': anyio,
             'threading': threading, 'cfg': cfg, 'brain_process': SimpleNamespace(read_ahead=read_ahead),
             'search_notes': search_notes, 'mcp': SimpleNamespace(tool=lambda **_: lambda tool: tool)}
    exec(compile(ast.Module(nodes, []), 'brain_server.py', 'exec'), scope)
    return scope['brain_search']


def test_a_search_its_client_gave_up_on_ends_its_database_step(brain):
    ended = []

    async def search_notes(**_):
        try:
            await anyio.sleep(0.2)
            ended.append('finished')
        except BaseException:
            ended.append('cut off')
            raise
        return {'results': []}

    async def give_up():
        with anyio.move_on_after(0.05):
            await shipped_search(search_notes)('harbor kiosk')

    anyio.run(give_up)
    assert ended == ['finished']


@pytest.fixture
def counted(brain, monkeypatch):
    monkeypatch.setattr(store, '_KEPT', {})
    read = []
    original = store._note_bytes
    monkeypatch.setattr(store, '_note_bytes', lambda path, *rest: (read.append(path.name), original(path, *rest))[1])
    folder = store.VAULT / '01-Projects'
    folder.mkdir(parents=True, exist_ok=True)
    for name in ('one', 'two'):
        (folder / f'{name}.md').write_text(f'# Harbor kiosk {name}\n', encoding='utf-8')
    store.fresh_search('harbor kiosk')
    read.clear()
    return folder, read


def found(query):
    return [row['path'] for row in store.fresh_search(query, 6)]


def test_an_unchanged_note_is_read_once(counted):
    folder, read = counted
    assert len(found('harbor kiosk')) == 2 and not {'one.md', 'two.md'} & set(read)


def test_a_changed_note_is_read_again(counted):
    folder, read = counted
    before = os.stat(folder / 'one.md')
    (folder / 'one.md').write_text('# Harbor lagoon one\n', encoding='utf-8')
    os.utime(folder / 'one.md', ns=(before.st_atime_ns, before.st_mtime_ns))  # Same time, another size.
    assert '01-Projects/one.md' in found('lagoon') and 'one.md' in read and 'two.md' not in read


def test_a_removed_note_is_forgotten(counted):
    folder, _ = counted
    os.unlink(folder / 'one.md')
    assert found('harbor kiosk') == ['01-Projects/two.md']
    assert [path.name for path in store._KEPT if path.parent == folder] == ['two.md']


def test_a_note_replaced_by_a_link_is_not_answered_from_the_kept_text(counted, tmp_path):
    folder, _ = counted
    outside = tmp_path / 'outside.md'
    outside.write_text('# Harbor kiosk outside\n', encoding='utf-8')
    os.unlink(folder / 'one.md')
    try:
        os.symlink(outside, folder / 'one.md')
    except OSError:
        pytest.skip('this account may not make symbolic links')
    assert found('harbor kiosk') == ['01-Projects/two.md']


def test_a_repair_pass_leaves_the_statistics_a_search_needs(monkeypatch, tmp_path):
    monkeypatch.setattr(cfg, 'STATE', tmp_path)
    reconcile._measure_chunks()
    assert not list(tmp_path.iterdir()), 'an index that is not there yet is not made'
    with closing(sqlite3.connect(tmp_path / 'memory.db')) as index:
        index.execute('CREATE TABLE search_vector_chunks (id INTEGER PRIMARY KEY, project_id INTEGER, entity_id INTEGER, chunk_key TEXT)')
        index.execute('CREATE INDEX by_project ON search_vector_chunks (project_id, entity_id)')
        index.execute('CREATE UNIQUE INDEX by_key ON search_vector_chunks (project_id, chunk_key)')
        index.executemany('INSERT INTO search_vector_chunks (project_id, entity_id, chunk_key) VALUES (1, ?, ?)',
                          [(i % 50, f'key{i}') for i in range(2000)])
        index.commit()
    reconcile._measure_chunks()
    with closing(sqlite3.connect(tmp_path / 'memory.db')) as index:
        assert {row[0] for row in index.execute('SELECT idx FROM sqlite_stat1')} == {'by_project', 'by_key'}


def test_a_damaged_index_does_not_stop_the_pass(monkeypatch, tmp_path):
    monkeypatch.setattr(cfg, 'STATE', tmp_path)
    (tmp_path / 'memory.db').write_bytes(b'not a database' * 100)
    reconcile._measure_chunks()


@pytest.mark.skipif(os.name != 'nt', reason='only Task Scheduler starts the service at low priority')
def test_the_server_leaves_the_low_priority_of_its_task():
    import psutil
    program = ('import sys; sys.path.insert(0, sys.argv[1]); import psutil, brain_process; me = psutil.Process(); '
               'me.ionice(psutil.IOPRIO_LOW); before = int(me.nice()), int(me.ionice()); '
               'brain_process.answer_at_normal_priority(); print(before, (int(me.nice()), int(me.ionice())))')
    child = subprocess.run([sys.executable, '-B', '-c', program, str(APP)], capture_output=True, text=True, timeout=60,
                           creationflags=psutil.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW)
    low, normal = (int(psutil.BELOW_NORMAL_PRIORITY_CLASS), 1), (int(psutil.NORMAL_PRIORITY_CLASS), 2)
    assert child.stdout.strip() == f'{low} {normal}', child.stderr


def test_a_search_does_not_wait_for_the_read_ahead(brain):
    asked, go = [], threading.Event()

    async def search_notes(**_):
        return {'results': []}

    try:
        answer = anyio.run(shipped_search(search_notes, lambda path: (asked.append(path), go.wait(30))), 'harbor kiosk')
    finally:
        go.set()
    assert asked == [cfg.STATE / 'memory.db'] and answer['indexed'][0]['results'] == []


@pytest.fixture
def index_file(monkeypatch, tmp_path):
    """A file of nine megabytes and the number of bytes read of it."""
    path, read = tmp_path / 'memory.db', []
    path.write_bytes(bytes(9 * 1024 * 1024))

    def counting(*args, **kwargs):
        handle = open(*args, **kwargs)

        class Counted:
            __enter__ = lambda self: self
            __exit__ = lambda self, *_: handle.close()

            def readinto(self, block):
                read.append(handle.readinto(block))
                return read[-1]
        return Counted()
    monkeypatch.setattr(brain_process, 'open', counting, raising=False)
    return path, read


@pytest.mark.skipif(os.name != 'nt', reason='the read-ahead is for Windows')
def test_the_read_ahead_reads_the_whole_index(index_file):
    path, read = index_file
    brain_process.read_ahead(path)
    assert sum(read) == path.stat().st_size and not brain_process._AHEAD.locked()


@pytest.mark.skipif(os.name != 'nt', reason='the read-ahead is for Windows')
def test_the_read_ahead_leaves_a_small_computer_alone(index_file, monkeypatch):
    path, read = index_file
    monkeypatch.setattr(brain_process.psutil, 'virtual_memory', lambda: SimpleNamespace(available=path.stat().st_size - 1))
    brain_process.read_ahead(path)
    assert read == [] and not brain_process._AHEAD.locked()


@pytest.mark.skipif(os.name != 'nt', reason='the read-ahead is for Windows')
def test_one_read_ahead_runs_at_a_time_and_a_missing_index_is_no_error(index_file):
    path, read = index_file
    with brain_process._AHEAD:
        brain_process.read_ahead(path)
    assert read == []
    brain_process.read_ahead(path.with_name('none.db'))
    assert not brain_process._AHEAD.locked()


@pytest.mark.skipif(os.name == 'nt', reason='the locks of SQLite end with a second handle on macOS and Linux')
def test_the_index_is_not_opened_a_second_time_on_macos_and_linux(index_file):
    brain_process.read_ahead(index_file[0])
    assert index_file[1] == []
