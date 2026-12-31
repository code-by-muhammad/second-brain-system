"""Local, file-first write boundary. No shell/network execution or arbitrary writes."""
from __future__ import annotations
import hashlib, json, math, os, re, tempfile
import time,stat
from brain_walk import walk,WalkLimit
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from filelock import FileLock
import yaml
from brain_markdown import frontmatter,bounded_file_bytes,bounded_json_file
import brain_settings as cfg

ROOT, VAULT, STATE = cfg.ROOT, cfg.VAULT, cfg.STATE
STATE.mkdir(parents=True, exist_ok=True)
# A capture that gives up is lost, because nothing is kept until the lock is held. Until v0.2.21 a maintenance pass
# held writer.lock for its whole scan, a minute or, on a busy disk, many; it now holds it only while it writes. Git
# synchronization, the wiki compiler and an update still hold it for longer than one write. The wait stays under
# the 120 second tool deadline install.py gives Codex, leaving 20 seconds for the call to reach a worker, for
# checks and for the write. A capture that still outlasts its caller is saved, and a retry gets its receipt.
WRITE_WAIT = 100
TZ = ZoneInfo(cfg.DEVICE.get('timezone', 'Asia/Karachi'))
# A credential in a note stops its save and its sync. Every alternative must have a match shorter than 128 characters:
# brain_git screens large files in blocks that overlap by that much. A false match blocks a note, so a new alternative
# is tried on a real vault first (25 Dec 2026: no false match in 11,966 files).
SECRET = re.compile('(?i)(?:' + '|'.join((
    r'-----BEGIN (?:[A-Z0-9]{1,20} ){0,3}PRIVATE KEY(?: BLOCK)?-----',
    # Keys that a service marks with its own prefix.
    r'\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{22,}|xox[a-z]-[A-Za-z0-9-]{15,}|xapp-[0-9]-[A-Za-z0-9-]{15,})',
    r'\b(?:[rs]k_(?:live|test)_[A-Za-z0-9]{10,}|whsec_[A-Za-z0-9+/=]{20,}|shp(?:at|ca|pa|ss|ua)_[a-f0-9]{20,}|AccountKey=[A-Za-z0-9+/=]{40,})',
    r'(?-i:\b(?:(?:AKIA|ASIA)[A-Z2-7]{16}\b|AIza[A-Za-z0-9_-]{35}|GOCSPX-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{20,}|1//0[A-Za-z0-9_-]{30,}))',
    r'(?-i:\b(?:glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{30,}|SG\.[A-Za-z0-9_-]{16,32}\.[A-Za-z0-9_-]{16,}|re_[A-Za-z0-9]{6,12}_[A-Za-z0-9]{16,}'
    r'|sbp_[a-f0-9]{40}|sb_secret_[A-Za-z0-9_-]{20,}|ops_eyJ[A-Za-z0-9_-]{20,}|pit-[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}|hf_[A-Za-z]{30,}'
    r'|ntn_[A-Za-z0-9]{30,}|pat[A-Za-z0-9]{14}\.[a-f0-9]{40}|vc[pk]_[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{30,}|[0-9]{8,10}:AA[A-Za-z0-9_-]{33}))',
    # A signed token (JWT): its header, with the start of its content or longer than 60 characters.
    r'(?-i:\beyJ(?:hbGciOi|0eXAiOi|raWQiOi)(?:[A-Za-z0-9_-]{5,60}\.eyJ[A-Za-z0-9_-]{10}|[A-Za-z0-9_-]{61}))',
    r'hooks\.slack\.com/services/T[A-Za-z0-9_]{6,}/',
    # user:password@host in an address, but not a placeholder and not this computer's own database.
    r'\b[a-z][a-z0-9+.-]{1,10}://[^\s:/@<>"\x27`{}$*]{1,40}:(?![*<{$]|xxx|\.\.\.|pass(?:word)?@|postgres@|pw@)[^\s:/@<>"\x27`{}$*]{6,60}@(?!localhost|127\.)',
    # A named value: any of 16 characters or more, or a shorter one that is mixed like a password and is not a path.
    r'(?:api[_ -]?key|password|access[_ -]?token|secret(?:[_ -]?(?:access[_ -]?)?key)?)["\x27`*]{0,3}\s*[:=]\s*(?:["\x27`*]{1,3}\s*){0,2}[A-Za-z0-9_+/=-]{16,}',
    r'\b(?:password|passwd|passcode|pwd)["\x27`*]{0,3}\s*[:=]\s*(?:["\x27`*]{1,3}\s*){0,2}(?!op://|(?:[a-z]:|\.{0,2}|~)[/\\]|[0-9.e+-]{1,60}(?:\s|\Z))(?=[^\s"\x27`<>]{0,40}[0-9])(?=[^\s"\x27`<>]{0,40}[A-Za-z])'
    r'(?=[^\s"\x27`<>]{0,40}[!@#$%^&*?+=~.-])[^\s"\x27`<>(){}\[\]|,;]{8,}',
    r'(?-i:\b(?:[Pp]assword|PASSWORD|[Pp]asswd|[Pp]wd|PWD)["\x27`*]{0,3}\s*[:=]\s*(?:["\x27`*]{1,3}\s*){0,2}(?=[A-Za-z0-9]{0,40}[0-9])(?=[A-Za-z0-9]{0,40}[a-z])'
    r'(?=[A-Za-z0-9]{0,40}[A-Z])[A-Za-z0-9]{8,40}(?![A-Za-z0-9_./(]))',
)) + ')')

def stamp(): return datetime.now(TZ).isoformat(timespec='seconds')
def digest(data): return hashlib.sha256(data).hexdigest()
def safe_path(relative: str) -> Path:
    if not isinstance(relative,str) or not relative or len(relative)>400:
        raise ValueError('Provide a vault-relative Markdown path.')
    rel=relative.replace('\\','/')
    parts=rel.split('/')
    if rel.startswith('/') or ':' in rel or any(p in ('','.','..') or p.startswith('.') or p.endswith((' ','.')) for p in parts):
        raise ValueError('Unsafe or hidden path refused.')
    reserved={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(10)),*(f'LPT{i}' for i in range(10))}
    if any(p.split('.')[0].upper() in reserved or any(c in p for c in '<>"|?*') for p in parts):
        raise ValueError('Windows device names and special paths are refused.')
    if not rel.lower().endswith('.md'):
        raise ValueError('Only Markdown notes are accessible.')
    p=VAULT
    for part in parts:
        p=p/part
        if p.is_symlink() or os.path.isjunction(p):
            raise ValueError('Linked/reparse paths are refused.')
    if not p.resolve().is_relative_to(VAULT):
        raise ValueError('Path leaves the vault.')
    return p


def _safe_discovered_path(path: Path) -> Path:
    """Check the actual enumerated original before I/O; preserve separator aliases."""
    relative=path.relative_to(VAULT)
    safe_path(relative.as_posix())
    target=VAULT
    for part in relative.parts:
        target=target/part
        if target.is_symlink() or os.path.isjunction(target):
            raise ValueError('Linked/reparse paths are refused.')
    if not path.resolve().is_relative_to(VAULT):
        raise ValueError('Path leaves the vault.')
    return path


def note_link(relative: str, from_path: str) -> str:
    """Preserve ordinary links; display exceptional source paths without an anchor."""
    for value in (relative,from_path):
        clean_text(value,400); value.encode('utf-8','strict')
        if any(ord(c)<32 or c in '\x7f\u2028\u2029' for c in value):
            raise ValueError('Note reference path contains unsupported control characters.')
    target=safe_path(relative).relative_to(VAULT).as_posix()
    safe_path(from_path)
    if not any(c in relative for c in '[]#^%\\'):
        target=relative if relative[:-3].lower().endswith('.md') else relative[:-3]
        return '[['+target+']]'
    # Obsidian 1.12.7 does not resolve the tested literal-# Markdown URL.
    # Use one conservative display policy for these selectors, not a link claim.
    fence='`'*(1+max((len(run) for run in re.findall(r'`+',target)),default=0))
    padding=' ' if target.startswith(('`',' ')) or target.endswith(('`',' ')) else ''
    return 'Source path: '+fence+padding+target+padding+fence


def clean_text(value: str, max_len=30000):
    if not isinstance(value,str) or len(value)>max_len or '\x00' in value:
        raise ValueError('Text exceeds allowed size or contains invalid characters.')
    if SECRET.search(value):
        raise ValueError('Possible credential detected; redact it before saving.')
    return value

def note_text(meta, body):
    return '---\n'+yaml.safe_dump(meta,sort_keys=False,allow_unicode=True)+'---\n\n'+body.rstrip()+'\n'

NOTE_LIMIT=2_000_000
_NOTE_LIMIT_ERROR='Note exceeds 2 MB; select a smaller source.'

def _check_note_size(path):
    try: size=path.stat().st_size
    except FileNotFoundError: return
    if size>NOTE_LIMIT: raise ValueError(_NOTE_LIMIT_ERROR)

def _note_bytes(path):
    return bounded_file_bytes(path,NOTE_LIMIT,_NOTE_LIMIT_ERROR)

def _read_reference(relative: str) -> Path:
    """Resolve an exact read reference; writes still require safe_path directly."""
    if not isinstance(relative,str) or not relative or len(relative)>1000 or '\x00' in relative:
        raise ValueError('Provide an exact vault-relative Markdown path or wikilink.')
    # An explicit filename can contain a literal selector character. Never
    # reinterpret an existing exact Markdown path as a heading reference.
    try: exact=safe_path(relative)
    except ValueError: pass
    else:
        if exact.is_file(): return exact
    if not relative.startswith('[['):
        target=relative
        if any(mark in target for mark in ('[[',']]', '![')):
            raise ValueError('Malformed note reference; use the exact path from brain_search.')
    else:
        if not relative.endswith(']]'):
            raise ValueError('Malformed wikilink; use the exact path from brain_search.')
        # Aliases can themselves contain pipes/brackets in generated titles.
        # Only the first target field has path authority.
        target=relative[2:-2].split('|',1)[0]
        for selector in ('#','^'): target=target.split(selector,1)[0]
        if not target or '[' in target or ']' in target:
            raise ValueError('Wikilink needs an exact vault-relative target.')
    if not target.lower().endswith('.md'): target+='.md'
    return safe_path(target)


def read(relative: str, start_line=1, max_lines=160):
    p=_read_reference(relative)
    # Windows resolves case aliases to the on-disk spelling. Re-authorize the
    # resolved target so receipts carry a portable exact path, never an escape.
    p=safe_path(p.resolve(strict=True).relative_to(VAULT).as_posix())
    raw=_note_bytes(p)
    lines=raw.decode('utf-8-sig').splitlines()
    start_line=max(1,int(start_line)); max_lines=max(1,min(int(max_lines),250))
    return {'path':p.relative_to(VAULT).as_posix(),'sha256':digest(raw),'total_lines':len(lines),
            'content':'\n'.join(f'{i+start_line}: {v}' for i,v in enumerate(lines[start_line-1:start_line-1+max_lines]))}

def _existing_write_path(p):
    """Keep an existing note's directory spelling; never guess a new path."""
    import unicodedata
    p=safe_path(p.relative_to(VAULT).as_posix())
    if not p.exists():return p
    current=VAULT;seen=0
    for part in p.relative_to(VAULT).parts:
        expected=current/part;matches=[];names=[]
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    seen+=1
                    if seen>100_000:raise ValueError('Existing note spelling exceeds bounded directory inspection.')
                    names.append(entry.name)
            if part in names:matches=[part]
            else:
                key=unicodedata.normalize('NFC',part).casefold()
                for name in names:
                    if unicodedata.normalize('NFC',name).casefold()!=key:continue
                    candidate=current/name
                    if candidate.is_symlink() or os.path.isjunction(candidate):
                        raise ValueError('Linked/reparse paths are refused.')
                    if expected.samefile(candidate):matches.append(name)
        except OSError:
            raise ValueError('Existing note spelling could not be verified; original preserved.') from None
        if len(matches)!=1:raise ValueError('Existing note spelling is missing or ambiguous; original preserved.')
        current=current/matches[0]
    return safe_path(current.relative_to(VAULT).as_posix())


def _write(p:Path,text:str,kind:str,expected_sha256:str|None=None):
    raw=text.encode('utf-8')
    if len(raw)>NOTE_LIMIT: raise ValueError(_NOTE_LIMIT_ERROR)
    p=_existing_write_path(p)
    old=_note_bytes(p) if p.exists() else None
    before=digest(old) if old is not None else None
    if expected_sha256 is not None and before!=expected_sha256:
        raise ValueError('Concurrent change detected. Read the current note and merge before retrying.')
    if old==raw: return {'path':p.relative_to(VAULT).as_posix(),'status':'unchanged','sha256':before}
    if old is not None:
        archive=STATE/'write-backups'/before
        if any(item.is_symlink() or os.path.isjunction(item) for item in (archive.parent,*archive.parent.parents)):
            raise ValueError('Linked write backup folder refused.')
        archive.parent.mkdir(parents=True,exist_ok=True)
        if archive.is_symlink() or os.path.isjunction(archive):raise ValueError('Linked write backup refused.')
        if archive.exists():
            if not archive.is_file() or archive.stat().st_size!=len(old):raise ValueError('Write backup integrity failed; preserve it for review.')
            with archive.open('rb') as saved:stored=saved.read(len(old)+1)
            if stored!=old:raise ValueError('Write backup integrity failed; preserve it for review.')
        else:
            descriptor,temporary=tempfile.mkstemp(prefix='.backup-',dir=archive.parent)
            try:
                with os.fdopen(descriptor,'wb') as output:
                    output.write(old);output.flush();os.fsync(output.fileno())
                os.replace(temporary,archive)
            finally:
                if os.path.exists(temporary):os.unlink(temporary)
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.brain-',suffix='.tmp',dir=p.parent)
    replaced=False
    try:
        try:
            with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
            # Includes the staging/fsync window; this is a cooperative editor
            # guard, not OS-level compare-and-swap against arbitrary editors.
            def unchanged():
                safe_path(p.relative_to(VAULT).as_posix())
                if _existing_write_path(p).relative_to(VAULT).as_posix()!=p.relative_to(VAULT).as_posix():
                    raise ValueError('Concurrent path spelling change detected; original preserved.')
                current=_note_bytes(p) if p.exists() else None
                if current!=old:raise ValueError('Concurrent change detected. Read the current note and merge before retrying.')
            unchanged()
            if old is None:
                if os.name=='nt':os.rename(tmp,p)  # Atomic create, never overwrite a new owner file.
                else:os.link(tmp,p)
            else:cfg.replace(tmp,p,unchanged)
            replaced=True
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
        entry={'at':stamp(),'action':kind,'path':p.relative_to(VAULT).as_posix(),'before':before,'after':digest(raw)}
        with (STATE/'audit.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(entry)+'\n')
        return {'path':entry['path'],'status':'saved','sha256':entry['after'],'saved_at':entry['at']}
    except Exception as error:
        # Preserve the original exception and the known replacement outcome.
        # Callers may retain recovery intent; this does not authorize replay.
        if replaced: error._brain_note_replaced=True
        raise


# The owner's list, shared with every device: under `## Names` one line for each project, `- Name: other spelling, other spelling`.
PROJECT_NAMES='02-Areas/AI-Memory/Project-Names.md'
def _name_key(value):return ''.join(c for c in value.casefold() if c.isalnum())

def project_names():
    """Every spelling on the owner's list and the one name it stands for; empty without a list."""
    try:text=clean_text(_plain(_note_bytes(safe_path(PROJECT_NAMES))),NOTE_LIMIT)
    except (OSError,ValueError,UnicodeError):return {}
    rows=[(name.strip(),others.split(',')) for name,others in
          re.findall(r'^- ([^:\[\]\n]{1,180})(?::(.*))?$',('\n'+text).partition('\n## Names\n')[2].partition('\n## ')[0],re.M)]
    del rows[100:]  # The names go into every brain_context, so a list of any length must stay small there.
    # A project's own name counts before another project's spelling of it.
    names={}
    for spelling,name in [(name,name) for name,_ in rows]+[(other,name) for name,others in rows for other in others]:
        names.setdefault(_name_key(spelling),name)
    return {key:name for key,name in names.items() if key}


def source_notes():
    """For every source page of the wiki in the index, the path and title of the note it stands for. Such a page has only
    the note's title and links, and the compiler names it after the path of the note, so no page has to be opened."""
    import sqlite3
    from contextlib import closing
    try:
        with closing(sqlite3.connect((STATE/'memory.db').as_uri()+'?mode=ro',uri=True,timeout=2)) as index:
            rows=[row for row in index.execute('SELECT file_path,title FROM entity') if all(isinstance(value,str) for value in row)]
    except sqlite3.Error:return {}  # The results stay correct without it, with the pages in them.
    notes={f'02-Areas/AI-Memory/Wiki/Sources/{digest(row[0].encode())[:16]}.md':row for row in rows}
    return {path:notes[path] for path,_ in rows if path in notes}


def replacements(paths):
    """For the given notes, the later captures that say they supersede or close them, from the links in the index."""
    import sqlite3,unicodedata
    from contextlib import closing
    paths=list(paths);found={}
    try:
        with closing(sqlite3.connect((STATE/'memory.db').as_uri()+'?mode=ro',uri=True,timeout=2)) as index:
            for path,kind,later in index.execute(
                    'SELECT old.file_path,link.relation_type,new.file_path FROM entity old JOIN relation link ON link.to_id=old.id '
                    "JOIN entity new ON new.id=link.from_id WHERE link.relation_type IN ('supersedes','closes') AND new.file_path LIKE '00-Inbox/AI-Captures/%' AND old.file_path IN ("
                    +','.join('?'*len(paths))+') ORDER BY new.file_path',paths):
                # The index can lag behind the files or be damaged: the later note itself must say so, in a line of its own.
                # Only the name is compared, because the earlier note can have moved to another folder since.
                name=re.escape(unicodedata.normalize('NFC',path.rpartition('/')[2][:-3]))
                try:
                    if not re.search(rf'(?mi)^- {kind} \[\[(?:[^\]|#\n]*/)?{name}(?:\.md)?[\]|#]',unicodedata.normalize('NFC',_plain(_note_bytes(safe_path(later))))):continue
                except (OSError,ValueError):continue
                found.setdefault(path,{}).setdefault('superseded_by' if kind=='supersedes' else 'closed_by',[]).append(later)
    except sqlite3.Error:pass  # The results stay correct without it.
    return found


def sync_notice():
    """What to tell the owner when the notes of this device have not reached the other devices for hours; else None."""
    try:
        status=bounded_json_file(STATE/'maintenance-status.json',1_000_000)
        git=clean_text(status['git'],2000).encode('utf-8','replace').decode();since=datetime.fromisoformat(status['synced_at']);now=datetime.now(TZ)
        try:last=datetime.fromisoformat(status['at']);now-last
        except (KeyError,ValueError,TypeError):last=since  # A stopped sync is told also without the time of the last try.
        # A pass that is running now has not failed yet; one that says so for an hour has.
        if git.startswith(('off','not requested')) or now-since<timedelta(hours=3) or git=='pending' and now-last<timedelta(hours=1): return None
        if git.startswith('synced'):
            if now-last<timedelta(hours=3): return None
            git=('no sync has run since then. That is normal for 20 minutes after the computer was off or asleep; '
                 'after that, check the service with brain_health')
    except (OSError,ValueError,KeyError,TypeError,RecursionError): return None
    return (f'Tell the owner: notes on this device have not been shared with the other devices since {since:%d %B %Y, %H:%M}. '
            f'Saving and searching here still work. Reason: {git[:400]}')


def index_receipt():
    """Result of the last automatic comparison of the index with the notes; empty when there is none with a time."""
    try:
        value=bounded_json_file(STATE/'index-reconcile-status.json',8192)
        value={key:value[key] for key in ('status','checked_at','reason') if isinstance(value.get(key),str)}
        datetime.fromisoformat(value['checked_at'])-datetime.now(TZ);value['status']
        return value
    except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError): return {}

def index_coverage():
    """The last check while it can still be true; an old one, or one of an index that is gone, only as history."""
    last=index_receipt()
    if last and (STATE/'memory.db').is_file() and timedelta(minutes=-1)<datetime.now(TZ)-datetime.fromisoformat(last['checked_at'])<timedelta(hours=3): return last
    return {'status':'not checked',**({'last_check':last} if last else {})}

def earlier(first,second):
    try: return datetime.fromisoformat(first)<datetime.fromisoformat(second)
    except (TypeError,ValueError): return False


def capture(event_id:str,title:str,outcome:str,source_app:str,source_reference:str,
            project:str='',decisions:list[str]|None=None,next_steps:list[str]|None=None,
            evidence_paths:list[str]|None=None,supersedes:list[str]|None=None,closes:list[str]|None=None):
    for x in (event_id,title,outcome,source_reference,project): clean_text(x)
    clean_text(source_app,2000)
    if not event_id or len(event_id)>180 or not title.strip() or not outcome.strip() or not source_app or not source_reference.strip():
        raise ValueError('Stable event_id, title, outcome, source_app and source_reference are required.')
    if any(x in event_id for x in ('\r','\n','-->')): raise ValueError('Invalid capture marker.')
    if len(title)>180 or len(project)>180: raise ValueError('Title/project too long.')
    decisions=decisions or []; next_steps=next_steps or []; evidence_paths=evidence_paths or []
    earlier={kind:paths for kind,paths in (('supersedes',supersedes),('closes',closes)) if paths}
    if max(len(decisions),len(next_steps),len(evidence_paths),*map(len,earlier.values()))>30: raise ValueError('Too many list items.')
    for x in decisions+next_steps: clean_text(x,2000)
    for x in evidence_paths:
        clean_text(x,400)
        if not safe_path(x).is_file(): raise ValueError('Evidence note does not exist: '+x)
    for x in sum(earlier.values(),[]):
        clean_text(x,400)
        if not safe_path(x).is_file(): raise ValueError('Earlier note does not exist: '+x)
    payload=dict(event_id=event_id,title=title,outcome=outcome,source_app=source_app,source_reference=source_reference,
                 project=project,decisions=decisions,next_steps=next_steps,evidence_paths=evidence_paths,**earlier)
    fingerprint=digest(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode())
    key=digest(event_id.encode())[:24]
    p=safe_path(f'00-Inbox/AI-Captures/{key}.md')
    _check_note_size(p)
    names=project_names();notice={}
    # A name that is not on the list is saved as it is: a milestone is never lost over its label.
    if names and _name_key(project) not in names:
        notice={'project_notice':(f'"{project}" is not on the list of project names' if project else 'No project was given')+
                '. Saved as it is. Use one of these next time, or ask the owner to add it: '+', '.join(dict.fromkeys(names.values()))}
    project=names.get(_name_key(project),project)
    with FileLock(str(STATE/'writer.lock'),timeout=WRITE_WAIT):
        cfg.write_admission()
        if p.exists():
            existing=_note_bytes(p)
            previous=frontmatter(existing.decode('utf-8'),strict=True)
            if previous.get('payload_sha256')==fingerprint:
                return {'path':p.relative_to(VAULT).as_posix(),'status':'duplicate','sha256':digest(existing),**notice}
            raise ValueError('event_id already saved with different content. Use a new milestone ID; evidence is immutable.')
        now=stamp()
        meta={'title':title,'date':now[:10],'type':'work-log','tags':['ai-capture'],'event_id':event_id,
              'source_app':source_app,'source_reference':source_reference,'project':project,
              'captured_at':now,'payload_sha256':fingerprint,'status':'captured'}
        body=f'# {title}\n\n## Outcome\n{outcome}\n\n## Decisions\n'+('\n'.join('- '+x for x in decisions) or '- None recorded.')
        body+='\n\n## Next steps\n'+('\n'.join('- '+x for x in next_steps) or '- None recorded.')
        body+='\n\n## Evidence\n'+('\n'.join('- '+note_link(x,p.relative_to(VAULT).as_posix()) for x in evidence_paths) or '- Session summary; verify claims against the source conversation.')
        # The index reads the word before a link as the kind of the link.
        body+='\n\n## Links\n- [[Maps/AI-Context]]'+''.join(f'\n- {kind} '+note_link(x,p.relative_to(VAULT).as_posix()) for kind in earlier for x in earlier[kind])
        return {**_write(p,note_text(meta,body),'capture'),**notice}

def update_current(path:str,title:str,content:str,source_paths:list[str],expected_sha256:str|None=None):
    """Only derived pages, with source evidence and compare-and-swap for existing files."""
    cfg.require_maintainer()
    clean_text(path,400)
    p=safe_path(path); rel=p.relative_to(VAULT).as_posix()
    if rel.casefold().startswith('02-areas/ai-memory/wiki/'):
        raise ValueError('Wiki pages and writer Control are compiler-owned; use the wiki worker or an explicit handoff/migration.')
    allowed=rel.startswith('02-Areas/AI-Memory/') or (rel.startswith('01-Projects/') and rel.endswith('/AI-Memory.md')) or rel=='Maps/AI-Context.md'
    if not allowed: raise ValueError('Only designated derived memory pages may be updated.')
    clean_text(title,180); clean_text(content)
    if not content.strip() or not source_paths or len(source_paths)>30: raise ValueError('Content and 1–30 source notes are required.')
    for src in source_paths:
        clean_text(src,400)
        source=safe_path(src)
        if src==rel or not source.is_file() or (p.exists() and source.samefile(p)): raise ValueError('A distinct existing source is required.')
        _check_note_size(source)
    _check_note_size(p)
    with FileLock(str(STATE/'writer.lock'),timeout=WRITE_WAIT):
        cfg.write_admission()
        if p.exists() and expected_sha256 is None: raise ValueError('Read current SHA256 before updating an existing page.')
        now=stamp()
        meta={'date':now[:10],'type':'note','tags':['ai-memory','derived'],'updated_at':now,
              'sources':source_paths,'source_hashes':{src:digest(_note_bytes(safe_path(src))) for src in source_paths},
              'status':'current','maintained_by':'second-brain'}
        body=f'# {title}\n\n{content}\n\n## Sources\n'+'\n'.join('- '+note_link(source,rel) for source in source_paths)
        return _write(p,note_text(meta,body),'update_current',expected_sha256)

# A search reads this many of the newest files itself; the index covers every note. Reading the whole vault took
# 12 to 16 seconds a search on 24 Dec 2026, and past a limit it dropped notes by folder order, not by age.
FRESH_FILES = 3000
# The text of the files the last search read, by path, with the file facts it was read at. Checking and reading 3,000
# files took 3 of the 5 seconds of a search. A file whose facts changed, or that is a link now, is checked and read again.
_KEPT = {}
def _facts(info):return info.st_mode,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns
_WIKI = '02-areas/ai-memory/wiki/'
# These pages name many subjects or carry the time they were compiled, so they are never the newest note on one.
def _listed(rel):return rel.casefold().startswith(('05-daily/','maps/','02-areas/ai-memory/'))

# Words that ask about the present or carry no subject.
_ASK = set('the and for with was were where what which how does this that from about built project of to in on is a an it or at by be do my we are '
           'status current currently latest update updates updated recent newest now today progress state done'.split())

class FreshMatches(list):
    """Best worded matches, plus the notes to add to an index answer, the dates read and the coverage of the bounded scan."""
    def __init__(self,rows,scope,added=(),dates=()):super().__init__(rows);self.scope=scope;self.added=list(added);self.dates=dict(dates)

def _written(rel,text):
    """The date a note says it was written, as a moment and as text. A file time only says when this device received it."""
    head=re.match(r'---[ \t]*\n(.*?)^---[ \t]*$',text,re.S|re.M)
    if not head or rel.casefold().startswith(_WIKI):return None,None
    said={};key=''
    def plain(part):
        part=part.strip(' \t')
        return part[1:-1] if len(part)>1 and part[0]==part[-1] and part[0] in '\'"' else part
    for line in head[1].split('\n'):
        if line.strip(' \t')[:1] in ('','#'):continue
        # An indented line goes on with the value above it, so that value is not a plain date.
        if line[0] in ' \t':said.pop(key,None);continue
        key,_,value=(line+' ').partition(': ');key=plain(key);value=plain(re.split(r'[ \t]#',value,maxsplit=1)[0])
        # The last of two equal keys counts, as in YAML.
        said[key]=value if re.fullmatch(r'\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d[\d:.]*(?:Z|[+-](?:0\d|1[0-4]):?[0-5]\d)?)?',value) else ''
    for key in ('captured_at','updated_at','date'):
        try:when=datetime.fromisoformat(said.get(key,''))
        except ValueError:continue
        if not when.tzinfo:when=when.replace(tzinfo=TZ)
        if when<=datetime.now(TZ):return when,said[key]
    return None,None

def _offline(info):return bool(getattr(info,'st_file_attributes',0)&(0x1000|0x40000|0x400000))

def _scannable(path):
    """File facts of an enumerated note, checked before it is opened."""
    _safe_discovered_path(path);info=path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size>NOTE_LIMIT or _offline(info):raise ValueError('Not a regular local note.')
    return info

def _plain(raw):return raw.decode('utf-8-sig').replace('\r\n','\n').replace('\r','\n')

def _subject(query,skip=_ASK):
    """A pattern for each word that can name the subject. A short word is found whole, with an ending as in 'Taxes' and
    'Planning', or in a name such as 'myAcmeCorp' and 'VPS2', so 'cat' is not found in 'education'. A number below 100
    or a year of now needs the word before it, so 'PR 21' is not found in the date of every note of the 21st. A version
    does not match a longer number. At most 40 words, which keeps a long question over large notes inside the time limit."""
    words={};before='';start=r'(?:(?<![^\W_])|(?<=[a-z])(?=[A-Z]))'
    end=r'(?:(?![^\W_])|(?=\d)|(?<=[a-z])(?=[A-Z])|(?=[A-Z][a-z]))'
    # The parts of an address that every address has are not a subject.
    text=re.sub(r'\bhttps?://|\bwww\.|(?<=\w)\.(?:com|org|net|md)\b',' ',query.lower())
    for term in re.findall(r'v?\d+(?:\.\d+)+\w*|\w+',text):
        bound=bool(re.fullmatch(r'\d\d?|20[23]\d' if skip else r'\d\d?',term));name=before if bound else term
        if len(name)>1 and name not in skip and len(words)<40:
            base=term[:-1] if len(term)>4 and term[-1]=='s'!=term[-2] else term;lead=re.escape(before)+r'[\W_]{0,3}' if bound else ''
            pattern=f'(?i:{lead}{re.escape(base)})'
            if '.' in term:
                base=term.lstrip('v');pattern=rf'(?<![^\W_])(?<!\d\.)(?i:v?{re.escape(base)})(?![^\W_])(?!\.\d)'
            elif term.isdigit():pattern=(start if bound else r'(?<!\d)')+pattern+r'(?![\da-z])'
            # Scripts without spaces between words have no word starts to look for.
            elif len(base)<5 and base.isascii():
                pattern=start+pattern+('(?i:s)?' if len(base)<3 else '(?i:e?s|(?<=e)d|[a-z]?(?:ed|ing))?')+end
            words[lead+term]=(base,re.compile(pattern))
        before=term
    return words

def _newest(rows,words,files):
    """The newest dated notes on the subject. rows: (note, its date, the query words it has)."""
    # A word that no scanned note has says nothing about the newest ones.
    seen={word:count for word in words if (count:=sum(word in has for _,_,has in rows))};picked=[]
    # Rarer words name the subject. The first rule suits a long question and also takes a note with two thirds of the
    # words, whatever their weight; the second needs the rarest words. Chosen on 22 real questions, 24 Dec 2026: each
    # rule alone missed notes that the other found.
    for power,share,most,near in ((1,.35,3,len(seen)>2),(2,.5,2,False)):
        weight={word:math.log(1+files/(1+count))**power for word,count in seen.items()}
        on=[(when,row) for row,when,has in rows if when and has and not _listed(row['path'])
            and (sum(weight[word] for word in has)>=share*sum(weight.values()) or near and 3*len(has)>=2*len(seen))]
        picked+=sorted(on,key=lambda item:item[0],reverse=True)[:most]
    return [row for _,row in sorted({row['path']:(when,row) for when,row in picked}.values(),key=lambda item:item[0],reverse=True)]


def fresh_search(query:str,limit:int=6,indexed=()):
    global _KEPT
    clean_text(query,1000)
    words=_subject(query) or _subject(query,())
    rows=[];dates={};known={};kept={};started=time.monotonic();files=0;total=0;skipped=0;reason=None
    def check(seconds=10):
        if time.monotonic()-started>=seconds:raise WalkLimit('fresh_search_time_limit')
    def errors(error):
        nonlocal skipped
        skipped+=1
    def paths():
        nonlocal skipped,reason
        newest=[]
        try:
            # Half of the time at most, so a slow or cut walk still leaves time to read the notes it found.
            for directory,dirs,names in walk(VAULT,check=lambda:check(5),onerror=errors,max_entries=100_000,max_path_bytes=16*1024*1024):
                parent=Path(directory)
                dirs[:]=[name for name in dirs if not name.startswith('.') and not (parent/name).is_symlink() and not os.path.isjunction(parent/name)]
                for name in names:
                    if name.lower().endswith('.md') and not name.startswith('.'):
                        check(5)
                        try:newest.append((os.lstat(parent/name),parent/name))
                        except OSError:skipped+=1
        except WalkLimit as error:reason=str(error)
        for info,path in sorted(newest,key=lambda item:item[0].st_mtime,reverse=True):yield path,info
    def read(p,seen=None):
        nonlocal total
        check();old=_KEPT.get(p)
        if seen is not None and old and old[0]==_facts(seen):info=seen;_,size,rel,text=old
        else:
            info=_scannable(p);size=info.st_size
            if total+size>64*1024*1024:raise WalkLimit('fresh_search_byte_limit')
            raw=_note_bytes(p);size=len(raw);rel=p.relative_to(VAULT).as_posix();text=_plain(raw)
        total+=size
        if total>64*1024*1024:raise WalkLimit('fresh_search_byte_limit')
        if seen is not None:kept[p]=(_facts(seen),size,rel,text)
        when,dates[rel]=_written(rel,text)
        return rel,info,text,when
    try:
      # First the index hits, for their dates. Only the scanned files decide what is newest on the subject.
      for rel in indexed:
        files+=1
        try:known[VAULT/rel]=read(VAULT/rel)
        except WalkLimit:raise
        except (OSError,ValueError,UnicodeError):continue
      for p,seen in paths():
        try:
            check()
            if p not in known:
                files+=1
                if files>FRESH_FILES:raise WalkLimit('fresh_search_file_limit')
            rel,info,text,when=known.get(p) or read(p,seen)
            low=text.lower()
            named={t for t,(_,pattern) in words.items() if pattern.search(p.stem)}
            inside={t for t,(base,pattern) in words.items() if base in low and pattern.search(text)};has=named|inside
            if has:
                line=next((i+1 for i,l in enumerate(text.splitlines()) if any(words[t][1].search(l) for t in inside)),1) if inside else 1
                rows.append(({'path':rel,'line':line,'matches':len(has)+5*len(named),'mtime':info.st_mtime,'date':dates[rel]},when,has))
        except WalkLimit:raise
        except (OSError,ValueError,UnicodeError):skipped+=1;continue
    except WalkLimit as error:reason=str(error)
    _KEPT=kept
    best=sorted((row for row,_,_ in rows),key=lambda x:(-x['matches'],-x['mtime']))
    # The best worded note the index did not return, which it may not have yet.
    unindexed=next((row for row in best if row['path'] not in indexed and not _listed(row['path'])),None)
    return FreshMatches(best[:max(1,min(limit,15))],
        {'status':'partial' if reason or skipped else 'complete within Markdown file scope','reason':reason,
         'files_examined':min(files,FRESH_FILES),'bytes_read':total,'skipped':skipped,
         'scope':f'newest regular .md files; linked directories and names starting with a dot excluded; 10 seconds/{FRESH_FILES} files/64 MiB; ranking is lexical'},
        [*_newest(rows,words,files),*([unindexed] if unindexed else [])],dates)
