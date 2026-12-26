"""Which text stops a save and a sync as a possible credential, and which ordinary text does not.

The samples are made of pieces, so that no scanner takes this file for a leak."""
import re

import pytest

import brain_store as store

L, N, H = 'aB3dE6gH' * 12, '0123456789' * 5, '0a1b2c3d4e5f' * 6
SAMPLES = {
    'private key': '-----BEGIN ' + 'ENCRYPTED PRIVATE KEY-----', 'pgp key': '-----BEGIN ' + 'PGP PRIVATE KEY BLOCK-----',
    'aws id': 'AK' + 'IA' + 'ABCDEFGH234567AB', 'aws secret': 'aws_secret_' + 'access_key = ' + L[:40],
    'google key': 'AI' + 'za' + L[:35], 'google client': 'GOC' + 'SPX-' + L[:28], 'google access': 'ya' + '29.' + L[:40],
    'google refresh': '1/' + '/0' + L[:40], 'stripe': 'sk_' + 'live_' + L[:24], 'stripe restricted': 'rk_' + 'test_' + L[:24],
    'stripe webhook': 'wh' + 'sec_' + L[:32], 'shopify': 'shp' + 'at_' + H[:32], 'github new': 'github' + '_pat_' + L[:40],
    'gitlab': 'gl' + 'pat-' + L[:20], 'npm': 'np' + 'm_' + L[:36], 'sendgrid': 'S' + 'G.' + L[:22] + '.' + L[:43],
    'resend': 're' + '_' + L[:8] + '_' + L[:24], 'supabase': 'sb' + 'p_' + H[:40], 'supabase new': 'sb_' + 'secret_' + L[:31],
    '1password': 'op' + 's_eyJ' + L[:60], 'highlevel': 'pi' + 't-' + '01234567-89ab-cdef-0123-456789abcdef',
    'hugging face': 'h' + 'f_' + 'abcdEFGH' * 4 + 'ab', 'notion': 'nt' + 'n_' + L[:44], 'airtable': 'pa' + 't' + L[:14] + '.' + H[:64],
    'telegram': N[:10] + ':A' + 'A' + L[:33], 'azure': 'Account' + 'Key=' + L[:86] + '==', 'slack app': 'xa' + 'pp-1-' + L[:40],
    'slack hook': 'https://hooks.slack' + '.com/services/T' + 'A1B2C3D4/B1/' + L[:24],
    'jwt': 'ey' + 'JhbGciOiJIUzI1NiJ9' + '.ey' + 'JzdWIiOiIxMjM0NTY3ODkwIn0.' + L[:43],
    'jwt long header': 'ey' + 'JraWQiOi' + L[:90] + '.ey' + 'J' + L[:40] + '.' + L[:40],
    'database address': 'postgresql://admin:' + 'x7Kp2mQ9@' + 'db.example.com:5432/app',
    'json value': '"client_secret": "' + L[:24] + '"', 'markdown value': '**Password:** `' + L[:18] + '`',
    'short password': 'password: ' + 'hunter2!x', 'bold password': '**Password:** `' + 'hunter2!x' + '`', 'mixed password': 'Password = ' + 'Summer2026',
}
ORDINARY = [
    'password: short-value', 'Password: changed on 2026-12-25', 'password = None', 'password={password()}', 'password: op://Vault/Item/password',
    'password: <your password>', 'password: 1.2345678901234567e+19', 'PASSWORD=${DB_PASSWORD}', 'the password reset e-mail', 'Secret: none recorded', 'token: 8 characters',
    'postgresql://postgres:postgres@127.0.0.1:5432/app', 'postgresql://user:password@db.example.com/app', 'https://user@example.com/path:8080',
    'https://example.com:8443/a@b', 'mailto:someone@example.com', 'commit 0eb79653f1c2d4e5a6b7c8d9e0f1a2b3c4d5e6f7',
    'ey' + 'JhbGciOiJIUzI1NiJ9 is a header', 'task-1234567890123456789012', 're_run_the_whole_suite', 'a pit-stop', 'AKIA', 'SG. A note.',
    'passwords.Contains(x) == false', 'api key rotated on 24 December', '10:30:AAA',
    'pwd: /home/box/project-2', 'PWD=/Users/someone/v2.0/app', 'ran it with pwd=C:/work/second-brain-v2', 'pwd: `C:\\work\\tool-2`', 'pwd=~/tool-2', 'pwd: ./tool-2',
]


@pytest.mark.parametrize('name', SAMPLES)
def test_a_credential_is_refused_in_text_and_in_bytes(name):
    text = 'Seen today: ' + SAMPLES[name] + ' in the log.'
    assert store.SECRET.search(text)
    with pytest.raises(ValueError, match='redact') as refused:
        store.clean_text(text)
    assert SAMPLES[name] not in str(refused.value)
    # The wiki reads its sources as bytes with the same expression.
    assert re.compile(store.SECRET.pattern.encode('ascii'), store.SECRET.flags & ~re.UNICODE).search(text.encode())


@pytest.mark.parametrize('text', ORDINARY)
def test_ordinary_text_is_kept(text):
    assert store.clean_text('Note. ' + text + '\n') and not store.SECRET.search(text)


@pytest.mark.parametrize('name', SAMPLES)
def test_every_kind_is_recognised_within_the_overlap_of_two_blocks(name):
    """brain_git reads a large file in blocks and keeps 128 characters of the last one."""
    text = ' ' + SAMPLES[name] + ' '
    assert any(store.SECRET.search(text[start:start + 127]) for start in range(max(1, len(text) - 126)))


def test_no_label_makes_a_key_header_longer_than_the_overlap():
    header = '-----BEGIN ' + '{} PRIVATE KEY-----'
    assert store.SECRET.search(header.format('A' * 20 + ' ' + 'B' * 20)) and not store.SECRET.search(header.format('A' * 101))


@pytest.mark.parametrize('piece', ['a', ' ', 'password: ', 'eyJ' + 'hbGciOi', 'http://a:', '-----BEGIN A A A ', '1.', "password: ' "])
def test_a_long_hostile_text_is_read_in_linear_time(piece):
    import time
    started = time.monotonic()
    store.SECRET.search('password:' + piece * (1_000_000 // len(piece)))
    assert time.monotonic() - started < 10
