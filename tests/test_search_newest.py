"""A question about the present must reach the newest note on its subject, not only the best worded one."""
import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
from itertools import zip_longest
import os
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

import anyio
import pytest

import brain_settings as cfg
import brain_store as store
import brain_wiki as wiki

SERVER = Path(__file__).resolve().parents[1] / 'app' / 'brain_server.py'
INBOX = '00-Inbox/AI-Captures/'


def search_function(indexed, english=()):
    """The shipped brain_search body over a stand-in index; importing the server would start its runtime."""
    tree = ast.parse(SERVER.read_text(encoding='utf-8'))
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'brain_search')
    node.decorator_list = []

    async def search_notes(**request):
        paths = english if request['query'].startswith('english') else indexed
        return {'results': [{'file_path': path, 'title': path, 'score': 1.0, 'content': (store.VAULT / path).read_text(encoding='utf-8')
                             if (store.VAULT / path).exists() else ''} if isinstance(path, str) else path for path in paths][:request['page_size']]}

    scope = {'store': store, 'json': json, 'search_notes': search_notes, 'zip_longest': zip_longest, 'anyio': anyio,
             'cfg': cfg, 'brain_process': SimpleNamespace(start_read_ahead=lambda path: None)}
    exec(compile(ast.Module([node], []), str(SERVER), 'exec'), scope)
    return lambda *args: asyncio.run(scope['brain_search'](*args))


def note(name, body, captured, modified, folder=INBOX):
    path = store.VAULT / folder / f'{name}.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    head = f"---\ntype: work-log\n{captured}\n---\n" if ':' in captured[:12] else f"---\ndate: '{captured[:10]}'\ncaptured_at: '{captured}'\n---\n"
    path.write_text(f'{head}\n{body}\n' if captured else f'{body}\n', encoding='utf-8')
    os.utime(path, (modified, modified))
    return folder + f'{name}.md'


def history(count):
    """Older notes that repeat every word of the question."""
    return [note(f'old{i:02}', '# Harbor kiosk registration phone number status', f'2026-11-{i + 1:02}T09:00:00+05:00', 1_000_000 + i)
            for i in range(count)]


def newest(query):
    """The notes a search adds as the newest, without the one added because the index lacks it."""
    everything = [path.relative_to(store.VAULT).as_posix() for path in store.VAULT.rglob('*.md')]
    return [row['path'] for row in store.fresh_search(query, 6, everything).added]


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


def test_a_page_under_maps_is_one_in_any_letter_case():
    assert store._listed('maps/AI-Context.md') and store._listed('02-areas/AI-Memory/wiki/Index.md') and not store._listed('01-Projects/Maps/a.md')
    assert store._written('02-areas/ai-memory/wiki/Index.md', '---\ndate: 2026-11-02\n---\n') == (None, None)


def test_a_new_note_sharing_only_common_words_is_not_newest_on_the_subject(brain):
    old = history(12)
    for i in range(12):
        note(f'other{i:02}', '# Bakery phone number status', f'2026-12-{i + 1:02}T09:00:00+05:00', 1_500_000 + i)
    stray = note('stray', '# Bakery phone number status', '2026-12-22T09:00:00+05:00', 2_000_000)
    recent = newest('Harbor kiosk registration status')
    assert recent and stray not in recent and set(recent) <= set(old)


def test_a_note_date_beats_the_file_time_a_sync_gave_it(brain):
    older = note('older', '# Harbor kiosk', '2026-11-02T09:00:00+05:00', 9_000_000)
    newer = note('newer', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 1_000_000)
    assert newest('Harbor kiosk') == [newer, older]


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
    assert set(old[:8]) <= set(paths) and INBOX + 'new2.md' in paths[:3] and len(paths) <= 8 + 6


def test_pages_that_list_every_subject_are_not_the_newest_on_one(brain):
    subject = note('real', '# Harbor kiosk went live', '2026-12-01T09:00:00+05:00', 1_000_000)
    note('2026-12-22-Tuesday', '- Harbor kiosk went live', '2026-12-22', 2_000_000, folder='05-Daily/')
    note('Index', '- Harbor kiosk', '2026-12-22', 2_000_001, folder='02-Areas/AI-Memory/Wiki/')
    note('Harbor', '# Harbor kiosk\n\nSource date: 2026-09-01', '2026-12-22', 2_000_002, folder='02-Areas/AI-Memory/Wiki/Sources/')
    note('AI-Context', '- Harbor kiosk went live', '2026-12-22', 2_000_003, folder='Maps/')
    note('Project-Names', '- Harbor kiosk: harbor', '2026-12-22', 2_000_004, folder='02-Areas/AI-Memory/')
    assert newest('Harbor kiosk') == [subject]


def source_page(path, title):
    """The page the wiki compiler writes for a note, by the compiler's own function; the index then lists every note."""
    target, text, _ = wiki._source_note({'path': path, 'title': title, 'date': '2026-11-01', 'sha256': '0' * 64}, [])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding='utf-8')
    with sqlite3.connect(store.STATE / 'memory.db') as db:
        db.execute('CREATE TABLE IF NOT EXISTS entity(file_path TEXT, title TEXT)')
        db.executemany('INSERT INTO entity VALUES(?, ?)', [(p.relative_to(store.VAULT).as_posix(), 'Title of ' + p.stem) for p in store.VAULT.rglob('*') if p.is_file()])
    db.close()
    return target.relative_to(store.VAULT).as_posix()


@pytest.mark.parametrize('name', ['old', '2026-11-01 Call with Dana & Lee, 40% done', 'C# [draft]', 'Ü note.md'])
def test_a_source_page_in_the_index_gives_the_note_it_stands_for(brain, name):
    """The page has only the note's title and links, so it is worded better than the note and says less."""
    path = note(name, '# Harbor kiosk registration\n\nThe number is 555.', '2026-11-01T09:00:00+05:00', 1_000_000)
    other = note('other', '# Bakery', '2026-11-02T09:00:00+05:00', 1_000_001)
    page = source_page(path, 'Harbor kiosk registration')
    both = search_function([page, other, path])('Harbor kiosk registration', '', 8)['results']
    assert [row['path'] for row in both] == [path, other]
    assert '555' in both[0]['snippet'] and both[0]['date'] == '2026-11-01T09:00:00+05:00'
    alone = search_function([other, page])('Harbor kiosk registration', '', 8)['results']
    assert [row['path'] for row in alone] == [other, path] and alone[1]['date'] == '2026-11-01T09:00:00+05:00'
    assert not alone[1]['snippet'] and not alone[1]['updated_at'], "the page's text and time are not the note's"
    assert alone[1]['title'] == f'Title of {name}', "the page's own title is the code in its file name"


def test_a_source_page_and_its_note_count_together_over_two_queries(brain):
    first = [note(f'n{i}', '# Bakery', '2026-11-02T09:00:00+05:00', 1_000_000 + i) for i in range(2)]
    path = note('kiosk', '# Harbor kiosk 555', '2026-11-01T09:00:00+05:00', 1_000_000)
    page = source_page(path, 'Harbor kiosk')
    best = search_function([first[0], page], [first[1], path])('kiosk ka number', 'english kiosk number', 8)['results'][0]
    assert best['path'] == path and '555' in best['snippet']
    bare = {'file_path': path, 'title': 'Kiosk', 'score': 1.0, 'content': None, 'updated_at': '2026-11-01'}
    best = search_function([bare], [page])('kiosk ka number', 'english kiosk number', 8)['results'][0]
    assert best['path'] == path and best['updated_at'] == '2026-11-01', 'the page says less than any hit on the note'
    best = search_function([page], [bare])('kiosk ka number', 'english kiosk number', 8)['results'][0]
    assert best['path'] == path and best['updated_at'] == '2026-11-01'


def test_only_the_page_of_a_note_that_is_still_there_gives_its_place(brain, monkeypatch):
    path = note('kiosk', '# Harbor kiosk', '2026-11-01T09:00:00+05:00', 1_000_000)
    code = Path(source_page(path, 'Harbor kiosk')).stem
    own = note(f'copy-{code}', '# Bakery', '2026-11-01T09:00:00+05:00', 1_000_000, folder='02-Areas/AI-Memory/Wiki/Sources/Archived/')
    page = source_page(path, 'Harbor kiosk')
    search = lambda hit: search_function([hit])('unrelated', '', 1)['results'][0]['path']
    assert search(page) == path and search(own) == own
    refuse = store.safe_path
    monkeypatch.setattr(store, 'safe_path', lambda rel, *rest: refuse('../x') if rel == path else refuse(rel, *rest))
    assert search(page) == page, 'a note that may not be opened, such as a link, keeps its page'
    monkeypatch.setattr(store, 'safe_path', refuse)
    (store.VAULT / path).unlink()
    assert search(page) == page, 'the index still lists a note for some minutes after it is gone'


def test_a_hit_in_a_folder_that_may_not_be_opened_does_not_end_the_search(brain, monkeypatch):
    closed = note('closed', '# Bakery', '2026-11-01T09:00:00+05:00', 1_000_000)
    path = note('kiosk', '# Harbor kiosk', '2026-11-02T09:00:00+05:00', 1_000_001)
    checked = store.safe_path

    def safe_path(rel, *rest):
        if rel == closed:
            raise PermissionError('denied')
        return checked(rel, *rest)
    monkeypatch.setattr(store, 'safe_path', safe_path)
    assert [row['path'] for row in search_function([closed, path])('Harbor kiosk', '', 1)['results']][0] == path


def test_the_files_that_fill_the_answer_are_not_a_page_and_its_note(brain):
    note('Zebracorn ledger summary', '# Zebracorn ledger overview', '', 1_000_002)
    path = note('plain', '# Zebracorn ledger\n\nZebracorn ledger detail', '', 1_000_000)
    other = note('other', '# Bakery', '2026-11-02T09:00:00+05:00', 1_000_001)
    page = source_page(path, 'Zebracorn ledger')
    paths = [row['path'] for row in search_function([other])('Zebracorn ledger', '', 8)['results']]
    assert path in paths and page not in paths


def test_a_source_page_is_kept_when_its_note_or_the_index_is_missing(brain):
    path = note('gone', '# Harbor kiosk', '2026-11-01T09:00:00+05:00', 1_000_000)
    page = source_page(path, 'Harbor kiosk')
    search = lambda: [row['path'] for row in search_function([page])('Harbor kiosk', '', 1)['results']]
    assert search()[0] == path
    with sqlite3.connect(store.STATE / 'memory.db') as db:
        db.execute('DELETE FROM entity WHERE file_path=?', (path,))
        db.execute('INSERT INTO entity VALUES(NULL, NULL)')
        db.execute('INSERT INTO entity VALUES(?, ?)', (path, b'damaged'))
    db.close()
    assert page in search()
    (store.STATE / 'memory.db').write_bytes(b'not a database' * 100)
    assert page in search()
    (store.STATE / 'memory.db').unlink()
    try:
        (store.STATE / 'memory.db').symlink_to('memory.db')
    except OSError:
        pytest.skip('This account may not create links')
    assert page in search(), 'a link that leads to itself'


def date_of(path):
    """The date a search shows for an index hit."""
    return store.fresh_search('unrelated', 6, [path]).dates.get(path)


def recent(query):
    return [Path(path).stem for path in newest(query)]


def test_words_shared_with_other_subjects_do_not_hide_the_named_one(brain):
    for i in range(60):
        note(f'other{i:02}', '# Invoice and payment status of another client', f'2026-12-{i % 9 + 10}T09:00:00+05:00', 1_500_000 + i)
    for i in range(400):
        note(f'plain{i:03}', '# Weather', '2026-10-01T09:00:00+05:00', 1_000 + i)
    for i in range(4):
        note(f'acme{i}', '# Acme invoice payment status', f'2026-11-0{i + 1}T09:00:00+05:00', 1_000_000 + i)
    note('acme-new', '# Acme went live and paid in full', '2026-12-05T09:00:00+05:00', 1_400_000)
    assert 'acme-new' in recent('Acme invoice payment status')


def test_notes_with_all_words_but_the_name_do_not_hide_the_named_one(brain):
    for i in range(60):
        note(f'other{i:02}', '# Invoice payment reminder of another client', f'2026-12-{i % 9 + 10}T09:00:00+05:00', 1_500_000 + i)
    for i in range(400):
        note(f'plain{i:03}', '# Weather', '2026-10-01T09:00:00+05:00', 1_000 + i)
    note('acme-new', '# Acme went live and paid in full', '2026-12-05T09:00:00+05:00', 1_400_000)
    assert 'acme-new' in recent('Acme invoice payment reminder')


@pytest.mark.parametrize('query', ['Harbor sitrep pls', 'Harbor onboarding rollout timeline', 'latest status of Harbor'])
def test_words_no_note_uses_do_not_switch_the_newest_notes_off(brain, query):
    history(5)
    note('new', '# Harbor went live', '2026-12-21T09:00:00+05:00', 2_000_000)
    assert recent(query)[0] == 'new'


def test_a_short_name_counts_and_a_word_inside_another_does_not(brain):
    note('qa', '# QA passed', '2026-12-01T09:00:00+05:00', 1_000_000)
    note('cat', '# The cat arrived', '2026-12-02T09:00:00+05:00', 1_000_001)
    for i in range(3):
        note(f'policy{i}', '# Education policy status', f'2026-12-1{i}T09:00:00+05:00', 2_000_000 + i)
    assert recent('current status of QA') == ['qa'] and recent('cat') == ['cat']


@pytest.mark.parametrize('said', ['', 'date: 2026-02-31', 'date: 4 March 2026', 'date: 2026-11-02-draft', "date: '2026-11-02", 'date: 2026-11-02"draft', 'date: 2026-11-02#archive', 'date: 2026-11-02X23:59:59', "date: '2999-01-01'", 'created: 2026-11-01',
                                  'date: 2026-11-02\n  draft', 'date: 2026-11-02\n\n  draft', "date: 2026-11-02\ndate: 'unknown'", 'date: 2026-11-02T23:59:59+05:99', 'date: 2026-11-02T23:59:59+15:00',
                                  'date:2026-11-02', 'date: 2026-11-02\n"date": unknown', 'date: 2026-11-02\n# planned\n  draft',
                                  '\'"date"\': 2026-11-02', '" date ": 2026-11-02', '"date: 2026-11-02',
                                  '\u00a0date: 2026-11-02', 'date: 2026-11-02\u00a0# archived', 'date: 2026-11-02\n  \u00a0# archived'])
def test_a_note_without_a_usable_date_has_none_and_is_never_the_newest(brain, said):
    dated = note('dated', '# Harbor kiosk', '2026-11-02T09:00:00+05:00', 1_000_000)
    bare = note('bare', '# Harbor kiosk', said, 4_000_000_000)
    dates = {row['path']: row['date'] for row in search_function([bare])('Harbor kiosk', '', 8)['results']}
    assert dates[bare] is None and dates[dated] == '2026-11-02T09:00:00+05:00' and recent('Harbor kiosk') == ['dated']


def test_newest_is_decided_in_time_and_the_date_is_shown_as_written(brain):
    said = ['2026-12-01T23:00:00+05:00', '2026-12-02T02:00:00+09:00', '2026-12-01 16:30:00.250000+00:00', '2026-12-01T16:00:00Z']
    paths = [note(f'n{i}', '# Harbor kiosk', f"captured_at: '{value}'", 1_000_000 + i) for i, value in enumerate(said)]
    assert recent('Harbor kiosk')[:2] == ['n0', 'n1']
    assert {row['path']: row['date'] for row in search_function(paths)('Harbor kiosk', '', 8)['results']} == dict(zip(paths, said))


def test_an_hour_ago_in_an_eastern_zone_is_not_the_future(brain):
    said = (datetime.now(store.TZ) - timedelta(hours=1)).astimezone(timezone(timedelta(hours=14))).isoformat(timespec='seconds')
    path = note('east', '# Harbor kiosk', f"captured_at: '{said}'", 1_000_000)
    assert recent('Harbor kiosk') == ['east'] and date_of(path) == said


def test_a_file_kept_in_the_cloud_is_not_opened_for_its_date(brain, monkeypatch):
    path = note('cloud', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 1_000_000)
    monkeypatch.setattr(store, '_offline', lambda info: True)
    monkeypatch.setattr(store, '_note_bytes', lambda path: pytest.fail('opened a placeholder'))
    assert date_of(path) is None and store.fresh_search('Harbor kiosk') == []


def test_a_walk_that_hits_its_limit_still_reads_what_it_found(brain, monkeypatch):
    found = note('new', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 1_000_000)
    whole = store.walk

    def cut(*args, **options):
        yield from whole(*args, **options)
        raise store.WalkLimit('inventory_entry_limit')
    monkeypatch.setattr(store, 'walk', cut)
    result = store.fresh_search('Harbor kiosk')
    assert [row['path'] for row in result] == [found]
    assert result.scope['status'] == 'partial' and result.scope['reason'] == 'inventory_entry_limit'


def test_hidden_files_do_not_use_up_the_file_limit(brain, monkeypatch):
    seen = note('seen', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 1_000_000)
    for i in range(3):
        note(f'.hidden{i}', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 2_000_000 + i)
    monkeypatch.setattr(store, 'FRESH_FILES', 3)
    assert [row['path'] for row in store.fresh_search('Harbor kiosk')] == [seen]


def test_the_index_order_stands_in_both_languages(brain):
    a, b, c, d = history(4)
    os.unlink(store.VAULT / a), os.unlink(store.VAULT / c), os.unlink(store.VAULT / d)
    paths = [row['path'] for row in search_function([a, b], [c, d])('query', 'english Harbor kiosk registration', 2)['results']]
    assert {a, c} <= set(paths) and paths[0] == a


def test_the_best_match_the_index_does_not_know_is_added(brain):
    old = history(15)
    best = note('Harbor kiosk phone number', '# Harbor kiosk phone number is 555', '2026-11-20T09:00:00+05:00', 1_900_000)
    for i in range(4):
        note(f'later{i}', '# Harbor kiosk phone number asked', f'2026-12-0{i + 1}T09:00:00+05:00', 2_000_000 + i)
    for path in old:
        (store.VAULT / path).write_text('# Harbor kiosk\n', encoding='utf-8')
    answer = search_function(old)('Harbor kiosk phone number', '', 15)['results']
    assert best in [row['path'] for row in answer] and set(old) <= {row['path'] for row in answer}
    assert all('fusion_score' in row for row in answer)


@pytest.mark.parametrize('query', ['status of PR 21', 'what is left on PR #21'])
def test_a_number_belongs_to_the_word_before_it(brain, query):
    """Every note of the 21st has '21' in its date."""
    for i in range(6):
        note(f'bakery{i}', '# Bakery PR opened', f'2026-12-21T0{i}:00:00+05:00', 2_000_000 + i)
    note('review', '# PR #21 review round', '2026-12-03T09:00:00+05:00', 1_000_000)
    assert recent(query)[-1] == 'review'
    assert recent('PR 21 review') == ['review'] and recent('status of 21') == []


def test_a_word_only_old_notes_use_does_not_hide_the_newest_note(brain, monkeypatch):
    old = [note(f'port{i}', '# Harbor kiosk Twilio porting', f'2026-09-0{i + 1}T09:00:00+05:00', 1_000 + i) for i in range(8)]
    for i in range(20):
        note(f'kiosk{i:02}', '# Harbor kiosk visit', f'2026-11-{i + 1:02}T09:00:00+05:00', 1_000_000 + i)
    for i in range(80):
        note(f'plain{i}', '# Weather', '2026-11-01T09:00:00+05:00', 500_000 + i)
    newest = note('new', '# Harbor kiosk went live', '2026-12-20T09:00:00+05:00', 2_000_000)
    monkeypatch.setattr(store, 'FRESH_FILES', 108)
    assert newest in [row['path'] for row in search_function(old)('Harbor kiosk Twilio porting status', '', 8)['results']]


@pytest.mark.parametrize('query,body', [('invoice 1042', '# Invoice no. 1042 sent'), ('status of v0.2.14', '# Release v0.2.14 is out'),
                                        ('v0.2.13rc1 status', '# v0.2.13rc1 released'), ('why 3.2GB', '# Backup is now 3.2GB'),
                                        ('status of Acme', '# AcmeCorp went live'), ('GHL status', '# myGHLSync works'), ('注文状況', '# 本日の注文状況は良好')])
def test_a_long_number_and_a_version_are_found_as_they_are(brain, query, body):
    for i in range(5):
        note(f'near{i}', f'# Invoice 104{i + 5} sent, v0.2.2{i}', f'2026-12-1{i}T09:00:00+05:00', 2_000_000 + i)
    note('asked', body, '2026-12-01T09:00:00+05:00', 1_000_000)
    assert 'asked' in recent(query)


@pytest.mark.parametrize('query,name', [('current status of acme.com', 'Acme website live'), ('latest HANDOFF.md', 'HANDOFF')])
def test_a_domain_or_file_name_finds_its_subject(brain, query, name):
    note(name, '# Notes', '2026-12-20T09:00:00+05:00', 2_000_000)
    assert recent(query) == [name]


@pytest.mark.parametrize('query,body', [('current status of Acme', 'AcmeHQ moved'), ('tax status', 'Taxes were filed'), ('VPS status', 'VPS2 rebooted'),
                                        ('GPT', 'GPT5'), ('CRM', 'myCRM2'), ('PR status', 'PR21 merged'), ('plan', 'Planning'), ('box', 'Boxes'), ('invoice 1042', 'INV1042'),
                                        ('ticket 4821', 'JIRA4821'), ('2026 status', 'Goals for 2026 agreed'),
                                        ('.NET status', '.NET 9 installed'), ('ship', 'Shipping'), ('fix', 'Fixed'), ('move status', 'Moved to the new office'), ('class status', 'Classes start Monday'), ('dress order', 'Dresses arrived'), ('invoice 1042', 'inv1042.pdf was paid'), ('invoice 2041', 'INV-2041 was paid')])
def test_a_short_word_or_number_is_found_with_an_ending_or_in_a_name(brain, query, body):
    note('new', f'# {body}', '2026-12-20T09:00:00+05:00', 2_000_000)
    assert recent(query) == ['new']


@pytest.mark.parametrize('query,body', [('cat', 'Education'), ('cat', 'CATEGORY'), ('port status', 'Report'), ('status of the app', 'Invoice approved, webapp applied'), ('tax status', 'Taxi booked'), ('US status', 'Used and aimed'), ('AI status', 'Aimed at May'), ('PR status', 'Product price'), ('invoice 1042', '21042 and a1042f'), ('PR 21', 'Issue 212 on 2026-12-21')])
def test_a_short_word_or_number_inside_another_is_not_found(brain, query, body):
    note('other', f'# {body}', '2026-12-20T09:00:00+05:00', 2_000_000)
    assert recent(query) == []


def test_a_short_version_does_not_match_a_longer_one(brain):
    for i in (10, 14, 19):
        note(f'long{i}', f'# Release v0.2.{i}', '2026-12-10T09:00:00+05:00', 2_000_000 + i)
    note('longer', '# Release v0.2.1.5 on 10.0.2.1', '2026-12-10T09:00:00+05:00', 2_000_000)
    note('short', '# Release v0.2.1.', '2026-10-01T09:00:00+05:00', 1_000_000)
    assert recent('v0.2.1 status') == ['short'] and recent('0.2.1') == ['short']


def test_a_question_without_a_subject_still_finds_files(brain):
    note('today', '# Done today', '2026-12-20T09:00:00+05:00', 1_000_000)
    assert recent('what was done today') == ['today']


def test_the_slot_is_chosen_from_all_files_read(brain):
    known = [note(f'Harbor kiosk phone number {i}', '# Harbor kiosk phone number', '2026-10-01T09:00:00+05:00', 1_500_000 + i) for i in range(8)]
    for i in range(8):
        note(f'Harbor kiosk phone number {i}', '# Harbor kiosk phone number', '2026-12-22', 1_600_000 + i, folder='02-Areas/AI-Memory/Wiki/Sources/')
    answer = note('answer', '# Harbor kiosk phone number is 555', '2026-11-20T09:00:00+05:00', 1_400_000)
    for i in range(5):
        note(f'later{i}', '# Harbor kiosk phone call', f'2026-12-0{i + 1}T09:00:00+05:00', 1_800_000 + i)
    assert answer in [row['path'] for row in search_function(known)('Harbor kiosk phone number', '', 8)['results']]


def test_the_slot_for_an_unindexed_file_is_not_spent_on_a_list_or_a_known_note(brain):
    old = history(15)
    note('Log', '# Harbor kiosk phone number', '2026-12-22', 3_000_000, folder='02-Areas/AI-Memory/Wiki/')
    answer = note('answer', '# Harbor kiosk phone number is 555', '2026-11-20T09:00:00+05:00', 1_900_000)
    for i in range(6):
        note(f'later{i}', '# Harbor kiosk phone call', f'2026-12-0{i + 1}T09:00:00+05:00', 1_800_000 + i)
    assert answer in [row['path'] for row in search_function(old)('Harbor kiosk phone number', '', 8)['results']]


def test_a_note_is_read_once_when_the_scan_already_has_it(brain, monkeypatch):
    old = history(5); reads = []; whole = store._note_bytes
    monkeypatch.setattr(store, '_note_bytes', lambda path: reads.append(path) or whole(path))
    search_function(old)('Harbor kiosk', '', 8)
    assert len(reads) == len(old)


def test_a_newer_index_hit_keeps_its_place(brain):
    old = history(5)
    added = note('new', '# Harbor kiosk went live', '2026-12-20T09:00:00+05:00', 2_000_000)
    for limit in (2, 5):
        paths = [row['path'] for row in search_function(old)('Harbor kiosk', '', limit)['results']]
        assert added in paths[:3] and [path for path in paths if path in old[:limit]] == old[:limit]


def test_the_ending_of_a_domain_is_not_a_subject(brain):
    note('site', '# Acme site is live', '2026-12-01T09:00:00+05:00', 1_000_000)
    for i in range(3):
        note(f'blog{i}', '# Other blog on https://www.example.com and example.org', '2026-12-10T09:00:00+05:00', 2_000_000 + i)
    for query in ('current status of acme.com', 'https://www.acme.com', 'www.acme.com', 'is acme.org live'):
        assert recent(query)[0] == 'site', query
    note('http', '# HTTP is enabled', '2026-12-12T09:00:00+05:00', 1_000_000)
    assert recent('HTTP gateway status')[0] == 'http'


def test_an_index_hit_that_cannot_be_read_counts_as_a_file(brain, monkeypatch):
    broken = note('broken', '# Harbor kiosk', '2026-12-01T09:00:00+05:00', 3_000_000)
    (store.VAULT / broken).write_bytes(b'\xff'); os.utime(store.VAULT / broken, (1, 1))
    for i in range(5):
        note(f'new{i}', '# Harbor kiosk went live', '2026-12-20T09:00:00+05:00', 2_000_000 + i)
    reads = []; whole = store._note_bytes
    monkeypatch.setattr(store, 'FRESH_FILES', 3)
    monkeypatch.setattr(store, '_note_bytes', lambda path: reads.append(path.stem) or whole(path))
    assert store.fresh_search('Harbor kiosk', 6, [broken]).scope['files_examined'] == 3 and reads == ['broken', 'new4', 'new3']


def test_the_dates_of_index_hits_are_read_first_and_inside_the_limits(brain, monkeypatch):
    old = history(3); reads = []; whole = store._note_bytes
    for i in range(4):
        note(f'new{i}', '# Harbor kiosk went live', '2026-12-20T09:00:00+05:00', 2_000_000 + i)
    monkeypatch.setattr(store, 'FRESH_FILES', 5)
    monkeypatch.setattr(store, '_note_bytes', lambda path: reads.append((path.stem, len(whole(path)))) or whole(path))
    answer = search_function(old)('Harbor kiosk', '', 8)
    assert [name for name, _ in reads] == ['old00', 'old01', 'old02', 'new3', 'new2']
    assert answer['fresh_file_scope']['bytes_read'] == sum(size for _, size in reads) and answer['fresh_file_scope']['files_examined'] == 5
    assert all(row['date'] for row in answer['results'])
    clock = iter(range(0, 1000, 11)); reads.clear()
    monkeypatch.setattr(store.time, 'monotonic', lambda: next(clock))
    assert len(search_function(old)('Harbor kiosk', '', 8)['results']) == 3 and reads == []


@pytest.mark.parametrize('query', ['warehouse scanner Quartz status', 'Harbor warehouse barcode scanner Quartz status',
                                   'Harbor warehouse barcode scanner Quartz quote status'])
def test_a_note_with_two_thirds_of_the_words_is_on_the_subject(brain, query):
    """One word that only an old quote has must not outweigh the others, which name the subject."""
    for i in range(500):
        note(f'log{i:03}', '# Harbor warehouse barcode scanner', f'2026-0{i % 6 + 2}-01T09:00:00+05:00', 1_000_000 + i)
    note('quote', '# Harbor warehouse barcode scanner Quartz quote', '2026-01-10T09:00:00+05:00', 1_000)
    note('new', '# Harbor warehouse barcode scanner is live', '2026-12-20T09:00:00+05:00', 2_000_000)
    assert recent(query)[0] == 'new'


def test_a_date_may_carry_a_comment(brain):
    assert date_of(note('plan', '# Harbor', 'date: 2026-11-02 # planned', 1_000_000)) == '2026-11-02'
    assert store._written('a.md', '---\ndate: 2026-11-02 # ' + 'a' * 300 + '\n---\n')[1] == '2026-11-02'
    assert store._written('a.md', '---\ncaptured_at: 2026-12-01\n  # c\ndate: 2026-10-01\n---\n')[1] == '2026-12-01'
    assert store._written('a.md', '---\ndate: 2026-11-02\n---extra\n') == (None, None)
    assert store._written('a.md', '---\n---\nbody\ndate: 2026-11-02\n\n---\n') == (None, None)


def test_every_file_match_follows_the_same_word_rule(brain):
    """'cat' is not in 'education', but 'HighLevel' is in 'GoHighLevel'."""
    note('Education policy', '# Education', '2026-12-10T09:00:00+05:00', 2_000_000)
    crm = note('crm', '# GoHighLevel sync', '2026-12-01T09:00:00+05:00', 1_000_000)
    assert store.fresh_search('cat status') == []
    assert [row['path'] for row in store.fresh_search('HighLevel sync')] == [crm]


@pytest.mark.parametrize('line', ['date:' + ' ' * 200_000 + "x'", "date: '" + ' ' * 200_000, 'date: 2026-11-02' + ' ' * 200_000 + 'x'],
                         ids=['open', 'quoted', 'trailing'])
def test_a_long_date_line_is_refused_at_once(line):
    started = time.monotonic()
    assert store._written('a.md', f'---\n{line}\n---\n') == (None, None) and time.monotonic() - started < 1


def test_a_question_is_matched_on_forty_words_at_most():
    assert len(store._subject(' '.join(a + b for a in 'bcdfghjklm' for b in 'bcdfghjklm'))) == 40


def test_a_slow_disk_leaves_time_to_read_notes(brain, monkeypatch):
    for i in range(50):
        note(f'n{i:02}', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 1_000_000 + i)
    clock = [0.0]; real = os.lstat

    def slow(path, *args, **options):
        if str(path).endswith('.md'):
            clock[0] += .25
        return real(path, *args, **options)
    monkeypatch.setattr(store.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(store.os, 'lstat', slow)
    result = store.fresh_search('Harbor kiosk', 15)
    assert result and result.scope['reason'] == 'fresh_search_time_limit' and clock[0] < 11
