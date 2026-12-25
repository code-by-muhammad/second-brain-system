"""Which notes the wiki compiler takes first, and the hourly run the owner can switch on."""
import json
import subprocess
from types import SimpleNamespace

import pytest

import brain_settings as cfg
import brain_store as store
import brain_supervisor as supervisor
import brain_wiki as wiki


def capture(name, day, decision='- None recorded.', project='Example'):
    folder = store.VAULT / '00-Inbox/AI-Captures'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f'{name}.md').write_text(f"---\ndate: '{day}'\ntags:\n- ai-capture\nproject: {project}\ncaptured_at: '{day}T10:00:00+05:00'\n---\n"
                                       f'# {name}\n\n## Outcome\nSomething happened.\n\n## Decisions\n{decision}\n\n## Next steps\n- None recorded.\n', encoding='utf-8')


def test_decisions_and_kept_notes_come_first_and_the_newest_leads(brain):
    vault = store.VAULT
    capture('a-old-decision', '2026-10-01', '- Use one maintainer.')
    capture('b-new-progress', '2026-12-24')
    capture('c-new-decision', '2026-12-23', '- Keep the sync.')
    capture('d-old-progress', '2026-10-02')
    for relative, day in (('07-Meetings/Team.md', '2026-12-20'), ('01-Projects/Brief.md', '2026-05-01'), ('03-Resources/Undated.md', None)):
        (vault / relative).parent.mkdir(parents=True, exist_ok=True)
        (vault / relative).write_text((f'---\ndate: {day}\n---\n' if day else '') + '# Kept\nA person wrote this note.\n', encoding='utf-8')
    order = [row['path'].rsplit('/', 1)[-1] for row in wiki.inventory() if 'Example' not in row['path']]
    assert order == ['c-new-decision.md', 'Team.md', 'a-old-decision.md', 'Brief.md', 'Undated.md', 'b-new-progress.md', 'd-old-progress.md']


def test_the_parts_of_a_long_note_stay_in_order(brain):
    path = store.VAULT / '01-Projects/Long.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('---\ndate: 2026-12-20\n---\n# Long\n' + 'word ' * 12000, encoding='utf-8')
    assert [row['part'] for row in wiki.inventory() if row['path'].endswith('Long.md')] == [1, 2, 3]


@pytest.fixture
def hourly(brain, monkeypatch, tmp_path):
    clock = SimpleNamespace(now=1000.0)
    started = []

    def popen(command, **options):
        process = SimpleNamespace(command=command, options=options, code=None)
        process.poll = lambda: process.code
        started.append(process)
        return process

    (cfg.ROOT / 'logs').mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(supervisor, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(supervisor, 'subprocess', SimpleNamespace(Popen=popen, DEVNULL=subprocess.DEVNULL))
    monkeypatch.setattr(cfg, 'ROLE', 'maintainer')
    monkeypatch.setattr(cfg.sys, 'platform', 'win32' if cfg.os.name == 'nt' else 'darwin')
    monkeypatch.setattr(cfg, 'STATE', store.STATE)
    return clock, started


def test_the_service_runs_the_compiler_once_an_hour_only_after_the_owner_chose_it(hourly):
    clock, started = hourly
    owned = {}
    for clock.now in (1000, 2000, 9000):
        supervisor._hourly_wiki(owned)
    assert not started
    (cfg.STATE / 'wiki-schedule.json').write_text('{"format": 1, "limit": 3}')
    supervisor._hourly_wiki(owned)
    assert started[0].command[2:] == ['wiki', 'run', '--limit', '3'] and started[0].options['stdin'] == subprocess.DEVNULL
    clock.now += 7200
    supervisor._hourly_wiki(owned)
    assert len(started) == 1, 'a run that is still going is not doubled'
    started[0].code = 1
    supervisor._hourly_wiki(owned)
    supervisor._hourly_wiki(owned)
    assert len(started) == 2


def test_the_first_run_waits_until_the_service_has_settled(hourly):
    clock, started = hourly
    (cfg.STATE / 'wiki-schedule.json').write_text('{"format": 1, "limit": 3}')
    owned = {}
    for clock.now, count in ((1000, 0), (1590, 0), (1601, 1)):
        supervisor._hourly_wiki(owned)
        assert len(started) == count


@pytest.mark.parametrize('content', ['', '[]', '{"format": 2, "limit": 3}', '{"format": 1, "limit": true}', '{"format": 1, "limit": 99}', '{"format": 1}'])
def test_a_strange_schedule_file_is_no_schedule(hourly, content):
    (cfg.STATE / 'wiki-schedule.json').write_text(content)
    assert cfg.wiki_schedule() == 0


def test_only_the_maintainer_has_a_schedule_and_it_can_be_switched_off(hourly, monkeypatch):
    monkeypatch.setattr(cfg, 'require_maintainer', lambda: None)
    monkeypatch.setattr(wiki, '_model_executable', lambda: {'path': 'codex'})
    assert wiki.schedule(4) == {'status': 'scheduled', 'notes_an_hour': 4}
    monkeypatch.setattr(cfg, 'ROLE', 'capture')
    assert cfg.wiki_schedule() == 0
    monkeypatch.setattr(cfg, 'ROLE', 'maintainer')
    assert wiki.schedule(0) == {'status': 'off', 'notes_an_hour': 0}
    for limit in (-1, 9, True):
        with pytest.raises(ValueError):
            wiki.schedule(limit)
    assert json.loads((cfg.STATE / 'wiki-schedule.json').read_text()) == {'format': 1, 'limit': 0}
