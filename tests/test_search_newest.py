"""A question about the present must reach the newest note on its subject, not only the best worded one."""
import ast
import asyncio
import json
from itertools import zip_longest
import os
from pathlib import Path

import brain_store as store

SERVER = Path(__file__).resolve().parents[1] / 'app' / 'brain_server.py'
INBOX = '00-Inbox/AI-Captures/'


def search_function(indexed):
    """The shipped brain_search body over a stand-in index; importing the server would start its runtime."""
    tree = ast.parse(SERVER.read_text(encoding='utf-8'))
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'brain_search')
    node.decorator_list = []

    async def search_notes(**request):
        return {'results': [{'file_path': path, 'title': path, 'score': 1.0} for path in indexed][:request['page_size']]}

    scope = {'store': store, 'json': json, 'search_notes': search_notes, 'zip_longest': zip_longest}
    exec(compile(ast.Module([node], []), str(SERVER), 'exec'), scope)
    return lambda *args: asyncio.run(scope['brain_search'](*args))


def note(name, body, captured, modified, folder=INBOX):
    path = store.VAULT / folder / f'{name}.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\ndate: '{captured[:10]}'\nstatus: captured\ncaptured_at: '{captured}'\n---\n\n{body}\n", encoding='utf-8')
    os.utime(path, (modified, modified))
    return folder + f'{name}.md'


def history(count):
    """Older notes that repeat every word of the question."""
    return [note(f'old{i:02}', '# Harbor kiosk registration phone number status', f'2026-11-{i + 1:02}T09:00:00+05:00', 1_000_000 + i)
            for i in range(count)]


def test_the_newest_note_on_the_subject_is_near_the_top(brain):
    old = history(20)
    newest = note('new', '# Harbor kiosk went live, delivery untested', '2026-12-21T11:34:27+05:00', 2_000_000)
    answer = search_function(old)('Harbor kiosk registration phone number status', '', 8)
    paths = [row['path'] for row in answer['results']]
    assert newest in paths[:3], paths
    assert old[0] in paths[:3], 'the best index hit keeps its place'


def test_every_result_says_when_its_note_was_written(brain):
    old = history(3)
    newest = note('new', '# Harbor kiosk went live', '2026-12-21T11:34:27+05:00', 2_000_000)
    dates = {row['path']: row['date'] for row in search_function(old)('Harbor kiosk status', '', 8)['results']}
    assert dates[newest] == '2026-12-21T11:34:27+05:00' and dates[old[0]] == '2026-11-01T09:00:00+05:00'


def test_a_new_note_sharing_only_common_words_is_not_newest_on_the_subject(brain):
    old = history(12)
    for i in range(12):
        note(f'other{i:02}', '# Bakery phone number status', f'2026-12-{i + 1:02}T09:00:00+05:00', 1_500_000 + i)
    stray = note('stray', '# Bakery phone number status', '2026-12-22T09:00:00+05:00', 2_000_000)
    recent = [row['path'] for row in store.fresh_search('Harbor kiosk registration status').recent]
    assert recent and stray not in recent and set(recent) <= set(old)


def test_a_note_date_beats_the_file_time_a_sync_gave_it(brain):
    older = note('older', '# Harbor kiosk', '2026-11-02T09:00:00+05:00', 9_000_000)
    newer = note('newer', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 1_000_000)
    assert [row['path'] for row in store.fresh_search('Harbor kiosk').recent] == [newer, older]


def test_a_short_budget_is_spent_on_the_newest_files(brain, monkeypatch):
    history(10)
    newest = note('new', '# Harbor kiosk went live', '2026-12-21T11:34:27+05:00', 2_000_000, folder='07-Meetings/')
    monkeypatch.setattr(store, 'FRESH_FILES', 3, raising=False)
    found = store.fresh_search('Harbor kiosk')
    assert found.scope['files_examined'] == 3 and newest in [row['path'] for row in found]


def test_newest_notes_are_added_and_no_index_answer_is_dropped_for_them(brain):
    old = history(20)
    for i in range(3):
        note(f'new{i}', '# Harbor kiosk went live', f'2026-12-2{i}T09:00:00+05:00', 2_000_000 + i)
    paths = [row['path'] for row in search_function(old)('Harbor kiosk registration phone number status', '', 8)['results']]
    assert set(old[:8]) <= set(paths) and len(paths) == 11


def test_pages_that_list_every_subject_are_not_the_newest_on_one(brain):
    subject = note('real', '# Harbor kiosk went live', '2026-12-01T09:00:00+05:00', 1_000_000)
    note('2026-12-22-Tuesday', '- Harbor kiosk went live', '2026-12-22', 2_000_000, folder='05-Daily/')
    note('Index', '- Harbor kiosk', '2026-12-22', 2_000_001, folder='02-Areas/AI-Memory/Wiki/')
    note('Log', '- Harbor kiosk', '2026-12-22', 2_000_002, folder='02-Areas/AI-Memory/Wiki/')
    assert [row['path'] for row in store.fresh_search('Harbor kiosk').recent] == [subject]
