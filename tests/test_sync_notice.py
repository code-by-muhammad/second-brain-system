"""An assistant is told in plain words when the notes of its device have stopped reaching the others."""
import ast
from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest

import brain_maintenance as maintenance
import brain_store as store


def record(git, hours, at_hours=0):
    now = datetime.now(store.TZ)
    (store.STATE / 'maintenance-status.json').write_text(json.dumps(
        {'git': git, 'synced_at': (now - timedelta(hours=hours)).isoformat(), 'at': (now - timedelta(hours=at_hours)).isoformat()}))


@pytest.mark.parametrize('git, hours, at_hours, told', [
    ('paused: other local changes or source deletions require review: "a.md"', 4, 0, True),
    ('needs attention: Git fetch failed (exit 128)', 72, 0, True), ('pending', 5, 2, True), ('pending', 5, 0, False),
    ('paused: other local changes or source deletions require review: "a.md"', 1, 0, False),
    ('synced; 1 file stays on this device only: "a.exe" (file type)', 30, 0, False), ('synced', 5, 2, False), ('synced', 30, 30, True), ('off: notes stay on this device', 900, 0, False)])
def test_the_notice_waits_three_hours_and_gives_the_reason(brain, git, hours, at_hours, told):
    record(git, hours, at_hours)
    notice = store.sync_notice()
    reason = 'no sync has run since then' if git == 'synced' else git
    assert (notice is not None) == told and (not told or reason in notice and notice.startswith('Tell the owner: '))


@pytest.mark.parametrize('content', [None, '[]', '{}', 'no json', '{"git": "paused", "synced_at": 5}', '{"git": "paused", "synced_at": "2026-01-01T00:00:00"}'])
def test_a_missing_or_strange_record_is_no_notice(brain, content):
    if content is not None:
        (store.STATE / 'maintenance-status.json').write_text(content)
    assert store.sync_notice() is None


def test_a_reason_with_broken_characters_is_still_told(brain):
    record('paused: ' + chr(0xd800) + ' needs review', 6)
    notice = store.sync_notice()
    assert 'needs review' in notice and notice.encode('utf-8')


def test_a_stopped_sync_is_told_without_the_time_of_the_last_try(brain):
    since = (datetime.now(store.TZ) - timedelta(hours=9)).isoformat()
    for rest in ({}, {'at': 'invalid'}, {'at': 5}, {'at': '2026-12-25T00:00:00'}):
        (store.STATE / 'maintenance-status.json').write_text(json.dumps({'git': 'paused: file conflict', 'synced_at': since, **rest}))
        assert 'file conflict' in store.sync_notice()


def test_context_and_a_saved_milestone_carry_the_notice(brain):
    tree = ast.parse((Path(store.__file__).parent / 'brain_server.py').read_text(encoding='utf-8'))
    nodes = [node for node in tree.body if getattr(node, 'name', None) in ('brain_context', 'brain_capture')]
    for node in nodes:
        node.decorator_list = []
    from types import SimpleNamespace
    scope = {'store': store, 'cfg': store.cfg, 'mcp': SimpleNamespace(instructions='policy')}
    exec(compile(ast.Module(nodes, []), 'brain_server.py', 'exec'), scope)
    save = lambda: scope['brain_capture']('event-1', 'Title', 'Outcome', 'test', 'reference')
    assert 'sync_notice' not in save() and 'sync_notice' not in scope['brain_context']()
    record('paused: conflicting device edits; originals preserved for review', 6)
    again = save()
    assert again['status'] == 'duplicate' and 'conflicting device edits' in again['sync_notice']
    assert 'conflicting device edits' in scope['brain_context']()['sync_notice']


@pytest.mark.parametrize('value', ['never', '2099-01-01T00:00:00+05:00', '2026-01-01T00:00:00', 7])
def test_a_damaged_time_of_the_last_sync_starts_the_clock_again(brain, value):
    (store.STATE / 'maintenance-status.json').write_text(json.dumps({'git': 'paused', 'synced_at': value}))
    now = store.stamp()
    assert maintenance._last_synced(now) == now
    earlier = '2026-12-01T00:00:00+05:00'
    (store.STATE / 'maintenance-status.json').write_text(json.dumps({'git': 'paused', 'synced_at': earlier}))
    assert maintenance._last_synced(now) == earlier


def test_a_pass_keeps_the_time_of_the_last_one_that_worked(brain, monkeypatch):
    import brain_git
    monkeypatch.setattr(brain_git, 'sync', lambda: 'paused: conflicting device edits; originals preserved for review')
    record('synced', 7)
    before = json.loads((store.STATE / 'maintenance-status.json').read_text())['synced_at']
    assert maintenance.maintenance()['synced_at'] == before and store.sync_notice()
    assert maintenance.health_status(store.STATE / 'maintenance-status.json')['synced_at'] == before
    monkeypatch.setattr(brain_git, 'sync', lambda: 'synced')
    assert maintenance.maintenance()['synced_at'] > before and store.sync_notice() is None
