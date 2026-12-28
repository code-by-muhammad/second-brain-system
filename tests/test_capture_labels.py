"""A saved milestone carries its title, the owner's project name and links to the earlier notes that it replaces or closes."""
import sqlite3

import pytest

import brain_store as store

NAMES = '---\ntags:\n- ai-memory\n---\n# Project names\n\n## Names\n- Harbor Kiosk: kiosk, harbor-kiosk app\n- Reports\n\n## Sources\n- [[a.md]]\n- Not a name\n'


def names(text=NAMES):
    path = store.VAULT / store.PROJECT_NAMES
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def save(event='event-1', project='', **extra):
    receipt = store.capture(event, 'Kiosk: "live" now', 'It went live.', 'test', 'reference', project, **extra)
    text = (store.VAULT / receipt['path']).read_text(encoding='utf-8')
    return receipt, store.frontmatter(text), text


def test_the_note_has_its_title_and_next_steps_that_no_task_list_collects(brain):
    receipt, meta, text = save(next_steps=['Check the printer'])
    assert meta['title'] == 'Kiosk: "live" now' and '\n- Check the printer\n' in text and '[ ]' not in text
    assert 'project_notice' not in receipt


@pytest.mark.parametrize('given', ['Harbor Kiosk', 'harbor kiosk', 'HARBOR_KIOSK', 'kiosk', 'Harbor-Kiosk App'])
def test_every_spelling_on_the_list_becomes_the_one_name(brain, given):
    names()
    receipt, meta, _ = save(project=given)
    assert meta['project'] == 'Harbor Kiosk' and 'project_notice' not in receipt


def test_a_projects_own_name_counts_before_another_projects_spelling_of_it(brain):
    names('## Names\n- Harbor: Reports, Pier\n- Reports: Pier\n')
    assert store.project_names() == {'harbor': 'Harbor', 'reports': 'Reports', 'pier': 'Harbor'}
    assert list(store.project_names().values()) == ['Harbor', 'Reports', 'Harbor']


def test_a_credential_in_the_list_reaches_no_context_and_no_capture(brain):
    names('## Names\n- ghp_' + 'a' * 24 + ': Harbor\n')
    assert store.project_names() == {} and save(project='Harbor')[1]['project'] == 'Harbor'


def test_a_list_of_any_length_stays_small_in_the_context(brain):
    names('## Names\n' + ''.join(f'- Project {n}: p{n}\n' for n in range(5000)))
    assert len(set(store.project_names().values())) == 100
    receipt, _, _ = save(project='Garden')
    assert len(receipt['project_notice']) < 2000


@pytest.mark.parametrize('given', ['', 'Garden', '!!!'])
def test_an_unknown_name_is_saved_as_given_and_the_receipt_lists_the_names(brain, given):
    names()
    receipt, meta, _ = save(project=given)
    assert receipt['status'] == 'saved' and meta['project'] == given
    assert receipt['project_notice'].endswith('Harbor Kiosk, Reports') and given in receipt['project_notice']


def test_a_retry_after_the_owner_changed_the_list_is_still_the_same_milestone(brain):
    first, _, _ = save(project='kiosk')
    names()
    again = store.capture('event-1', 'Kiosk: "live" now', 'It went live.', 'test', 'reference', 'kiosk')
    assert again['status'] == 'duplicate' and again['sha256'] == first['sha256']


@pytest.mark.parametrize('text', ['', '- Not a name\n', '---\ntags:\n- ai-memory\n---\n', '\n## Names\n- [[a.md]]\n\n## Sources\n- Not a name\n'])
def test_a_page_without_names_changes_nothing(brain, text):
    names(text)
    receipt, meta, _ = save(project='Garden')
    assert store.project_names() == {} and meta['project'] == 'Garden' and 'project_notice' not in receipt


def test_earlier_notes_are_linked_with_the_kind_of_the_link(brain):
    old, _, _ = save('event-0')
    _, _, text = save(supersedes=[old['path']], closes=[old['path']])
    target = old['path'].removesuffix('.md')
    assert f'\n- supersedes [[{target}' in text and f'\n- closes [[{target}' in text


@pytest.mark.parametrize('kind', ['supersedes', 'closes'])
@pytest.mark.parametrize('paths', [['00-Inbox/AI-Captures/missing.md'], ['../outside.md'], ['a.md'] * 31])
def test_an_earlier_note_that_does_not_exist_is_refused_before_anything_is_saved(brain, kind, paths):
    with pytest.raises(ValueError):
        save(**{kind: paths})
    assert not list((store.VAULT / '00-Inbox/AI-Captures').glob('*.md'))


CAPTURE = '00-Inbox/AI-Captures/'


def index(*links):
    notes = ['old.md', CAPTURE + 'new.md', CAPTURE + 'newer.md', 'other.md', CAPTURE + 'gone.md', None, '../outside.md']
    for name in notes[:4]:
        (store.VAULT / name).parent.mkdir(parents=True, exist_ok=True)
        (store.VAULT / name).write_text('# Note\n', encoding='utf-8')
    for later, earlier, kind in links:
        if notes[later] and earlier < 4 and later < 4:
            with (store.VAULT / notes[later]).open('a', encoding='utf-8') as note:
                note.write(f'- {kind} [[{notes[earlier][:-3]}]]\n')
    with sqlite3.connect(store.STATE / 'memory.db') as db:
        db.execute('CREATE TABLE entity(id INTEGER, file_path TEXT)')
        db.execute('CREATE TABLE relation(from_id INTEGER, to_id INTEGER, relation_type TEXT)')
        db.executemany('INSERT INTO entity VALUES(?,?)', enumerate(notes))
        db.executemany('INSERT INTO relation VALUES(?,?,?)', links)
    db.close()


def test_a_result_names_the_later_captures_that_replace_or_close_it(brain):
    index((1, 0, 'supersedes'), (2, 0, 'supersedes'), (2, 1, 'closes'), (3, 0, 'links_to'), (0, 3, 'relates_to'),
          (4, 3, 'supersedes'), (5, 3, 'closes'), (6, 3, 'closes'), (3, 1, 'supersedes'))
    assert store.replacements(['old.md', CAPTURE + 'new.md', 'other.md', 'not indexed.md']) == {
        'old.md': {'superseded_by': [CAPTURE + 'new.md', CAPTURE + 'newer.md']}, CAPTURE + 'new.md': {'closed_by': [CAPTURE + 'newer.md']}}
    assert store.replacements([]) == {}


@pytest.mark.parametrize('link', ['Old', 'old', '01-Projects/old', '04-Archive/old|The old one', '04-Archive/old.md', '04-Archive/old#Decisions'])
def test_an_earlier_note_that_was_moved_keeps_its_mark(brain, link):
    index((1, 0, 'supersedes'))
    (store.VAULT / CAPTURE / 'new.md').write_text(f'# New\n\n## Links\n- [[Maps/AI-Context]]\n- supersedes [[{link}]]\n', encoding='utf-8')
    assert store.replacements(['old.md']) == {'old.md': {'superseded_by': [CAPTURE + 'new.md']}}


def test_a_note_with_an_upper_case_ending_keeps_its_mark(brain):
    index((1, 0, 'supersedes'))
    with sqlite3.connect(store.STATE / 'memory.db') as db:
        db.execute("UPDATE entity SET file_path='old.MD' WHERE id=0")
    db.close()
    assert store.replacements(['old.MD']) == {'old.MD': {'superseded_by': [CAPTURE + 'new.md']}}


def test_the_index_alone_does_not_mark_a_note(brain):
    index((1, 0, 'supersedes'))
    for text in ('# Says nothing about the old one\n', 'The guide says: never write supersedes [[old]] by hand.\n', '- supersedes [[older]]\n', '- closes [[old]]\n'):
        (store.VAULT / CAPTURE / 'new.md').write_text(text, encoding='utf-8')
        assert store.replacements(['old.md']) == {}


def test_a_missing_or_strange_index_leaves_the_results_as_they_are(brain):
    assert store.replacements(['old.md']) == {} and not (store.STATE / 'memory.db').exists()
    (store.STATE / 'memory.db').write_bytes(b'not a database' * 100)
    assert store.replacements(['old.md']) == {}


def test_the_search_shows_the_later_note(brain):
    from test_search_newest import note, search_function
    old = note('old', '# Harbor kiosk opens at eight', '2026-11-01T09:00:00+05:00', 1_000_000)
    later = store.VAULT / CAPTURE / 'later.md'
    later.parent.mkdir(parents=True, exist_ok=True)
    later.write_text(f"# Later\n- supersedes [[{old.removesuffix('.md')}]]\n", encoding='utf-8')
    with sqlite3.connect(store.STATE / 'memory.db') as db:
        db.executescript(f"""CREATE TABLE entity(id INTEGER, file_path TEXT); CREATE TABLE relation(from_id INTEGER, to_id INTEGER, relation_type TEXT);
            INSERT INTO entity VALUES(1,'{old}'),(2,'{CAPTURE}later.md'); INSERT INTO relation VALUES(2,1,'supersedes')""")
    db.close()
    answer = search_function([old])('Harbor kiosk opens', '', 8)
    assert answer['results'][0]['superseded_by'] == [CAPTURE + 'later.md'] and 'superseded_by' in answer['guidance']
