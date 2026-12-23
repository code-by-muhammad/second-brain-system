"""A question about the present must reach the newest note on its subject, not only the best worded one."""
import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
from itertools import zip_longest
import os
from pathlib import Path

import pytest

import brain_store as store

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
                             if (store.VAULT / path).exists() else ''} for path in paths][:request['page_size']]}

    scope = {'store': store, 'json': json, 'search_notes': search_notes, 'zip_longest': zip_longest}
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
    assert set(old[:8]) <= set(paths) and INBOX + 'new2.md' in paths[:3] and len(paths) <= 8 + 6


def test_pages_that_list_every_subject_are_not_the_newest_on_one(brain):
    subject = note('real', '# Harbor kiosk went live', '2026-12-01T09:00:00+05:00', 1_000_000)
    note('2026-12-22-Tuesday', '- Harbor kiosk went live', '2026-12-22', 2_000_000, folder='05-Daily/')
    note('Index', '- Harbor kiosk', '2026-12-22', 2_000_001, folder='02-Areas/AI-Memory/Wiki/')
    note('Harbor', '# Harbor kiosk\n\nSource date: 2026-09-01', '2026-12-22', 2_000_002, folder='02-Areas/AI-Memory/Wiki/Sources/')
    note('AI-Context', '- Harbor kiosk went live', '2026-12-22', 2_000_003, folder='Maps/')
    assert [row['path'] for row in store.fresh_search('Harbor kiosk').recent] == [subject]


def recent(query):
    return [Path(row['path']).stem for row in store.fresh_search(query).recent]


def test_words_shared_with_other_subjects_do_not_hide_the_named_one(brain):
    for i in range(60):
        note(f'other{i:02}', '# Invoice and payment status of another client', f'2026-12-{i % 9 + 10}T09:00:00+05:00', 1_500_000 + i)
    for i in range(400):
        note(f'plain{i:03}', '# Weather', '2026-10-01T09:00:00+05:00', 1_000 + i)
    for i in range(4):
        note(f'acme{i}', '# Acme invoice payment status', f'2026-11-0{i + 1}T09:00:00+05:00', 1_000_000 + i)
    note('acme-new', '# Acme went live and paid in full', '2026-12-05T09:00:00+05:00', 1_400_000)
    assert 'acme-new' in recent('Acme invoice payment status')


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


@pytest.mark.parametrize('said', ['', 'date: 2026-02-31', 'date: 4 March 2026', 'date: 2026-11-02-draft', "date: '2026-11-02", 'date: 2026-11-02"draft', "date: '2999-01-01'", 'created: 2026-11-01'])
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
    assert recent('Harbor kiosk') == ['east'] and store.note_date(path) == said


def test_a_file_kept_in_the_cloud_is_not_opened_for_its_date(brain, monkeypatch):
    path = note('cloud', '# Harbor kiosk', '2026-12-02T09:00:00+05:00', 1_000_000)
    monkeypatch.setattr(store, '_offline', lambda info: True)
    monkeypatch.setattr(store, '_note_bytes', lambda path: pytest.fail('opened a placeholder'))
    assert store.note_date(path) is None and store.fresh_search('Harbor kiosk') == []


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


def test_a_subject_with_only_old_notes_does_not_get_new_notes_of_others(brain, monkeypatch):
    zephyr = note('zephyr', '# Zephyr invoice', '2026-10-01T09:00:00+05:00', 1_000)
    others = [note(f'other{i}', '# Invoice of another client', f'2026-12-0{i + 1}T09:00:00+05:00', 2_000_000 + i) for i in range(5)]
    monkeypatch.setattr(store, 'FRESH_FILES', 5)
    paths = [row['path'] for row in search_function([zephyr])('Zephyr invoice status', '', 1)['results']]
    assert paths[0] == zephyr and len(set(paths) & set(others)) <= 1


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


def test_a_date_may_carry_a_comment(brain):
    assert store.note_date(note('plan', '# Harbor', 'date: 2026-11-02 # planned', 1_000_000)) == '2026-11-02'
    assert store._written('a.md', '---\ndate: 2026-11-02\n---extra\n') == (None, None)


def test_every_file_match_follows_the_same_word_rule(brain):
    """'cat' is not in 'education', but 'HighLevel' is in 'GoHighLevel'."""
    note('Education policy', '# Education', '2026-12-10T09:00:00+05:00', 2_000_000)
    crm = note('crm', '# GoHighLevel sync', '2026-12-01T09:00:00+05:00', 1_000_000)
    assert store.fresh_search('cat status') == []
    assert [row['path'] for row in store.fresh_search('HighLevel sync')] == [crm]


def test_a_question_is_matched_on_forty_words_at_most():
    assert len(store._subject(' '.join(a + b for a in 'bcdfghjklm' for b in 'bcdfghjklm'))) == 40
