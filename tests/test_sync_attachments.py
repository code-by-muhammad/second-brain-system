"""Pictures, canvases and bases travel with the notes; a file that cannot travel no longer stops them."""
import json
import os
from pathlib import Path

import pytest

import brain_git
from test_sync import git, pair

PICTURE = bytes(range(256)) * 8


def put(repo, relative, content=PICTURE):
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_attachments_reach_the_other_device_unchanged(brain, tmp_path):
    a, b = pair(tmp_path)
    files = {'Attachments/Pasted image 20261225.png': PICTURE, '01-Projects/Plan.canvas': b'{"nodes":[],"edges":[]}\n',
             '02-Areas/Open work.base': b'filters:\n  and: []\n', '03-Resources/Book.PDF': b'%PDF-1.7\n' + PICTURE}
    for relative, content in files.items():
        put(a, relative, content)
    assert brain_git.sync(a) == 'synced'
    assert brain_git.sync(b) == 'synced'
    assert {relative: (b / relative).read_bytes() for relative in files} == files


@pytest.mark.parametrize('relative, content, reason', [
    ('01-Projects/Tool.exe', PICTURE, 'file type'), ('New folder/Picture.png', PICTURE, 'outside the shared folders'),
    ('Untitled.md', b'A note outside the shared folders.\n', 'outside the shared folders'),
    ('Attachments/Large.png', b'x' * 3001, 'too large'),
    ('01-Projects/Keys.canvas', ('{"text":"ghp_' + 'a' * 24 + '"}').encode(), 'possible credential')])
def test_a_file_that_cannot_travel_stays_and_the_notes_go_on(brain, tmp_path, monkeypatch, relative, content, reason):
    monkeypatch.setattr(brain_git, 'ATTACHMENT_BYTES', 3000)
    a, b = pair(tmp_path)
    kept = put(a, relative, content)
    put(a, '00-Inbox/Note.md', b'A new note.\n')
    put(b, '00-Inbox/Other.md', b'A note from the other device.\n')
    outcome = brain_git.sync(a)
    assert outcome.startswith('synced; 1 file stays on this device only: ') and reason in outcome and 'ghp_' not in outcome
    assert brain_git.sync(b) == 'synced' and (b / '00-Inbox/Note.md').is_file() and not (b / relative).exists()
    # A merge with the file still lying there.
    assert brain_git.sync(a).startswith('synced; 1 file') and (a / '00-Inbox/Other.md').is_file()
    assert kept.read_bytes() == content


def test_a_known_file_that_grew_too_large_stays_as_it_is_and_the_notes_go_on(brain, tmp_path, monkeypatch):
    monkeypatch.setattr(brain_git, 'ATTACHMENT_BYTES', 3000)
    a, b = pair(tmp_path)
    put(a, 'Attachments/Clip.mp4')
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b)
    grown = put(a, 'Attachments/Clip.mp4', b'x' * 3001)
    put(a, '00-Inbox/Note.md', b'A new note.\n')
    put(b, '00-Inbox/Other.md', b'A note from the other device.\n')
    assert brain_git.sync(b) == 'synced'
    for _ in '12':
        assert brain_git.sync(a) == 'synced; 1 file stays on this device only: "Attachments/Clip.mp4" (too large)'
    assert grown.read_bytes() == b'x' * 3001 and (a / '00-Inbox/Other.md').is_file()
    assert brain_git.sync(b) == 'synced' and (b / '00-Inbox/Note.md').is_file() and (b / 'Attachments/Clip.mp4').read_bytes() == PICTURE
    # The other device changes the same file: nothing is merged over the large one, and no review hold is left behind.
    put(b, 'Attachments/Clip.mp4', PICTURE[::-1])
    assert brain_git.sync(b) == 'synced'
    for _ in '12':
        assert brain_git.sync(a) == 'paused: conflicting device edits; originals preserved for review: "Attachments/Clip.mp4" (too large)'
    assert grown.read_bytes() == b'x' * 3001 and not brain_git._hold_path().exists()


@pytest.mark.parametrize('relative, content', [
    ('01-Projects/Board.canvas', json.dumps({'nodes': [{'text': 'Server\npassword: ' + 'Hunter2' + '!xyz'}]})),
    ('01-Projects/Board.canvas', json.dumps({'nodes': [{'text': 'api_key: "' + 'AbCdEf01' * 3 + '"'}]})),
    ('01-Projects/Drawing.svg', '<svg><text>api_key: &quot;' + 'AbCdEf01' * 3 + '&quot;</text></svg>'),
    ('01-Projects/Open.base', 'note: "Server\\npassword: ' + 'Hunter2' + '!xyz"\n')])
def test_a_credential_is_found_behind_the_escapes_of_a_canvas_and_a_drawing(brain, tmp_path, relative, content):
    a, b = pair(tmp_path)
    put(a, relative, content.encode())
    assert 'possible credential' in brain_git.sync(a)
    assert brain_git.sync(b) == 'synced' and not (b / relative).exists()


@pytest.mark.parametrize('start, piece, end', [('', '"', ''), ('"', '\\"', ''), ('{"t":"x', '\\"', '\\'), ('', 'x"', ''), ('', '&', ''), ('', '"a\\', '')])
def test_a_long_hostile_canvas_is_screened_in_linear_time(start, piece, end):
    import time
    started = time.monotonic()
    brain_git._screen_text_file(start + piece * (1_000_000 // len(piece)) + end)
    assert time.monotonic() - started < 10


def test_a_changed_file_outside_the_note_folders_still_waits_for_the_owner(brain, tmp_path):
    a, b = pair(tmp_path)
    put(a, '.gitignore', b'Attachments/**\n')
    git(a, 'add', '.')
    git(a, 'commit', '-m', 'rules')
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b)
    put(a, '.gitignore', b'')
    assert brain_git.sync(a).startswith('paused: ') and '".gitignore"' in brain_git.sync(a)
    git(a, 'commit', '-am', 'the owner allows attachments')
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b) and (b / '.gitignore').read_bytes() == b''


TEXT_PDF = b'%PDF-1.4\n' + b''.join(b'%d 0 obj\n' % n for n in range(30)) + b'%%EOF\n'


def test_two_versions_of_a_media_file_are_never_merged_into_a_third(brain, tmp_path):
    a, b = pair(tmp_path)
    put(a, 'Attachments/Form.pdf', TEXT_PDF)
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b)
    ours = put(a, 'Attachments/Form.pdf', TEXT_PDF.replace(b'2 0 obj', b'2 0 OBJ', 1))
    theirs = put(b, 'Attachments/Form.pdf', TEXT_PDF.replace(b'27 0 obj', b'27 0 OBJ', 1))
    kept = ours.read_bytes(), theirs.read_bytes()
    assert brain_git.sync(b) == 'synced'
    for _ in '12':
        assert brain_git.sync(a) == 'paused: conflicting device edits; originals preserved for review: "Attachments/Form.pdf"'
    assert (ours.read_bytes(), theirs.read_bytes()) == kept and not brain_git._hold_path().exists()


@pytest.mark.parametrize('autocrlf', ['true', 'false'])
def test_a_copy_in_which_only_the_line_ends_differ_is_neither_sent_nor_touched(brain, tmp_path, autocrlf):
    a, b = pair(tmp_path)
    put(a, 'Attachments/Form.pdf', TEXT_PDF)
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b)
    new = tmp_path / 'new device'
    git(tmp_path, 'clone', '--no-checkout', str(tmp_path / 'remote.git'), str(new))
    git(new, 'config', 'core.autocrlf', autocrlf)
    git(new, 'checkout')
    git(new, 'config', 'user.name', 'Test')
    git(new, 'config', 'user.email', 'test@example.invalid')
    changed = new / 'Attachments/Form.pdf'
    changed.write_bytes(TEXT_PDF.replace(b'\n', b'\r\n'))
    put(new, '00-Inbox/Note.md', b'A new note.\n')
    for _ in '12':
        assert brain_git.sync(new) == 'synced; 1 file stays on this device only: "Attachments/Form.pdf" (only its line ends differ from the shared file)'
    assert brain_git.sync(b) == 'synced' and (b / '00-Inbox/Note.md').is_file()
    assert (b / 'Attachments/Form.pdf').read_bytes() == TEXT_PDF and changed.read_bytes() == TEXT_PDF.replace(b'\n', b'\r\n')
    # A real change travels, whatever its line ends are.
    changed.write_bytes(changed.read_bytes() + b'more\r\n')
    assert brain_git.sync(new) == 'synced' == brain_git.sync(b) and (b / 'Attachments/Form.pdf').read_bytes() == changed.read_bytes()


def test_a_file_that_grows_after_its_check_waits_for_the_next_pass(brain, tmp_path, monkeypatch):
    monkeypatch.setattr(brain_git, 'ATTACHMENT_BYTES', 3000)
    a, b = pair(tmp_path)
    growing = put(a, 'Attachments/Voice.m4a')
    run = brain_git._run_git

    def grown(command, **options):
        if 'add' in command:
            growing.write_bytes(b'x' * 5000)
        return run(command, **options)
    with monkeypatch.context() as patch:
        patch.setattr(brain_git, '_run_git', grown)
        with pytest.raises(brain_git.GitSyncError, match='changed during sync'):
            brain_git.sync(a)
    assert 'too large' in brain_git.sync(a) and brain_git.sync(b) == 'synced' and not (b / 'Attachments/Voice.m4a').exists()


def test_a_file_that_grows_between_its_check_and_its_hash_is_not_committed(brain, tmp_path, monkeypatch):
    monkeypatch.setattr(brain_git, 'ATTACHMENT_BYTES', 3000)
    a, _ = pair(tmp_path)
    growing = put(a, 'Attachments/Copy.mp4')
    run = brain_git._run_git

    def grown(command, **options):
        if 'hash-object' in command:
            growing.write_bytes(b'x' * 5000)
        return run(command, **options)
    monkeypatch.setattr(brain_git, '_run_git', grown)
    with pytest.raises(brain_git.GitSyncError, match='grew over the limit'):
        brain_git.sync(a)
    assert 'Copy.mp4' not in git(a, 'ls-files')


def test_a_file_replaced_by_a_link_after_its_check_is_not_committed(brain, tmp_path, monkeypatch):
    a, _ = pair(tmp_path)
    put(a, 'Attachments/Form.pdf', TEXT_PDF)
    run = brain_git._run_git

    def replaced(command, **options):
        result = run(command, **options)
        if 'add' in command:
            # The same entry in the index as a link in the folder would make; creating one needs a right on Windows.
            oid = git(a, 'ls-files', '--stage', 'Attachments/Form.pdf').split()[1]
            git(a, 'update-index', '--cacheinfo', '120000,' + oid + ',Attachments/Form.pdf')
        return result
    monkeypatch.setattr(brain_git, '_run_git', replaced)
    with pytest.raises(brain_git.GitSyncError, match='Attachments/Form.pdf'):
        brain_git.sync(a)
    assert '120000' not in git(a, 'ls-files', '--stage') and 'Form.pdf' not in git(a, 'ls-tree', '-r', '--name-only', 'HEAD')


@pytest.mark.parametrize('rule, own', [(b'*.pdf text eol=lf\n', False), (b'* text=auto eol=crlf\n', True)])
def test_no_line_ending_in_a_media_file_is_changed_on_the_way(brain, tmp_path, rule, own):
    a, b = pair(tmp_path)
    put(a, '.gitattributes', rule)
    git(a, 'add', '.gitattributes')
    git(a, 'commit', '-m', 'text rules')
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b)
    if own:
        put(a, '.git/info/attributes', b'*.md diff')
    files = {'Attachments/Receipt.PDF': b'%PDF-1.4\r\n% text only\r\n%%EOF\r\n', 'Attachments/Other.pdf': b'%PDF-1.4\n% text only\n%%EOF\n'}
    for relative, content in files.items():
        put(a, relative, content)
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b)
    assert {relative: (b / relative).read_bytes() for relative in files} == files
    written = (a / '.git/info/attributes').read_bytes()
    assert brain_git.sync(a) == 'synced' and (a / '.git/info/attributes').read_bytes() == written and written.startswith(b'*.md diff\n*.' if own else b'*.')


def test_a_media_file_that_a_git_filter_would_change_stays(brain, tmp_path):
    a, b = pair(tmp_path)
    git(a, 'config', 'filter.short.clean', 'head -c 5')
    put(a, '.gitattributes', b'*.png filter=short\n')
    git(a, 'add', '.gitattributes')
    git(a, 'commit', '-m', 'filter')
    assert brain_git.sync(a) == 'synced'
    kept = put(a, 'Attachments/Picture.png')
    put(a, '00-Inbox/Note.md', b'A new note.\n')
    assert brain_git.sync(a) == 'synced; 1 file stays on this device only: "Attachments/Picture.png" (a Git setting would change its content)'
    assert brain_git.sync(b) == 'synced' and (b / '00-Inbox/Note.md').is_file() and kept.read_bytes() == PICTURE


def test_a_new_brain_shares_its_attachments(brain, tmp_path):
    a, b = pair(tmp_path)
    put(a, '.gitignore', (Path(__file__).resolve().parents[1] / 'starter/.gitignore').read_bytes())
    git(a, 'add', '.gitignore')
    git(a, 'commit', '-m', 'starter rules')
    assert brain_git.sync(a) == 'synced'
    put(a, 'Attachments/Pasted image.png')
    assert brain_git.sync(a) == 'synced' == brain_git.sync(b)
    assert (b / 'Attachments/Pasted image.png').read_bytes() == PICTURE


def test_new_attachments_go_in_portions_and_wait_for_an_unfinished_push(brain, tmp_path, monkeypatch):
    monkeypatch.setattr(brain_git, 'ATTACHMENT_BYTES', 3000)
    a, _ = pair(tmp_path)
    put(a, 'Attachments/1.png'), put(a, 'Attachments/2.png')
    assert 'follows in a later pass' in brain_git.sync(a)
    assert git(a, 'ls-files', 'Attachments').split() == ['Attachments/1.png']
    put(a, '01-Projects/Initial.md', b'Committed here, not pushed yet.\n')
    git(a, 'commit', '-am', 'waiting')
    put(a, 'Attachments/1.png', PICTURE[::-1])  # A change to a known file never waits: it would hold the merge back.
    assert 'follows in a later pass' in brain_git.sync(a)
    assert git(a, 'status', '--porcelain').split() == ['??', 'Attachments/2.png']
    assert brain_git.sync(a) == 'synced'


def test_the_same_pictures_on_two_devices_meet_although_one_is_ahead(brain, tmp_path, monkeypatch):
    monkeypatch.setattr(brain_git, 'ATTACHMENT_BYTES', 3000)
    a, b = pair(tmp_path)
    for name in '1234':
        put(a, f'Attachments/{name}.png'), put(b, f'Attachments/{name}.png')
    for _ in '123':
        brain_git.sync(a)
    put(b, '01-Projects/Initial.md', b'Written on the other device.\n')
    outcomes = []
    for _ in range(3):
        try:
            outcomes.append(brain_git.sync(b))
        except brain_git.GitSyncError as error:
            outcomes.append(str(error))
    assert outcomes[-1] == 'synced', outcomes
    assert brain_git.sync(a) == 'synced' and (a / '01-Projects/Initial.md').read_bytes() == b'Written on the other device.\n'


@pytest.mark.parametrize('ahead', [False, True])
def test_two_different_pictures_of_one_name_wait_for_a_person_and_both_stay(brain, tmp_path, ahead):
    a, b = pair(tmp_path)
    put(a, 'Attachments/Picture.png')
    assert brain_git.sync(a) == 'synced'
    local = put(b, 'Attachments/Picture.png', PICTURE[::-1])
    git(b, 'config', 'status.showUntrackedFiles', 'no')
    if ahead:
        put(b, '01-Projects/Initial.md', b'Committed here, not pushed yet.\n')
        git(b, 'commit', '-am', 'waiting')
        with pytest.raises(brain_git.GitSyncError, match='Untracked local path "Attachments/Picture.png"'):
            brain_git.sync(b)
    for _ in '12':
        assert brain_git.sync(b).startswith('paused: conflicting device edits; originals preserved for review: "')
    assert local.read_bytes() == PICTURE[::-1] and (a / 'Attachments/Picture.png').read_bytes() == PICTURE
    assert brain_git.sync(a) == 'synced'


@pytest.mark.parametrize('relative', ['Attachments/Picture.png', '01-Projects/Initial.md'])
def test_a_deletion_still_waits_for_a_person_and_is_named(brain, tmp_path, relative):
    a, b = pair(tmp_path)
    put(a, 'Attachments/Picture.png')
    assert brain_git.sync(a) == 'synced'
    os.unlink(a / relative)
    before = git(a, 'rev-parse', 'HEAD')
    assert brain_git.sync(a) == 'paused: other local changes or source deletions require review: "' + relative + '"'
    assert git(a, 'rev-parse', 'HEAD') == before
    assert brain_git.sync(b) == 'synced' and (b / relative).is_file()


def test_a_linked_picture_is_not_followed(brain, tmp_path):
    a, _ = pair(tmp_path)
    outside = put(tmp_path, 'outside.png')
    (a / 'Attachments').mkdir()
    try:
        os.symlink(outside, a / 'Attachments/Linked.png')
    except OSError:
        pytest.skip('this account may not make symbolic links')
    assert '(link)' in brain_git.sync(a) and not git(a, 'ls-files', 'Attachments')
