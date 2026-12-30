"""Deterministic maintenance: link captures, flag stale memory, serialize safe Git sync."""
import codecs, hashlib, html, json, os, re, sys, time
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from filelock import FileLock
import brain_store as s
import brain_settings as cfg
from brain_wiki import meta as parse_meta, _read_derived, _current_hash, BASE as WIKI_BASE
from brain_markdown import frontmatter,bounded_capture_datetime,bounded_json_file

def save_status(status):
    path=s.STATE/'maintenance-status.json'
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(status,indent=2),encoding='utf-8')
    cfg.replace(temp,path)

LEGACY_WITHHELD_PATH='[withheld; inspect private maintenance status]'
LEGACY_WITHHELD_DETAIL='Review detail withheld; inspect private maintenance status.'
WITHHELD_PATH='[withheld; see DEVICE-SETUP local path-SHA lookup]'
WITHHELD_DETAIL='Review detail withheld; use the documented local path-SHA lookup in DEVICE-SETUP and inspect matching notes locally.'

def _diagnostic_text(value,limit=2000):
    if not isinstance(value,str): raise ValueError('Invalid diagnostic text.')
    value.encode('utf-8'); return s.clean_text(value,limit)

def _diagnostic_path(value):
    _diagnostic_text(value,400); return s.safe_path(value)

def _review_path(row):
    value=row.get('path')
    # A prior safe withheld locator keeps its useful opaque hash. Neither this
    # hash nor cached attributes authorize a read or a write.
    if value in (WITHHELD_PATH,LEGACY_WITHHELD_PATH) and row.get('path_withheld') is True and isinstance(row.get('path_sha256'),str) and re.fullmatch('[a-f0-9]{64}',row['path_sha256']):
        return {'path':WITHHELD_PATH,'path_withheld':True,'path_sha256':row['path_sha256']}
    try: _diagnostic_path(value); return {'path':value}
    except (ValueError,TypeError,UnicodeError,OSError):
        result={'path':WITHHELD_PATH,'path_withheld':True}
        if isinstance(value,str): result['path_sha256']=s.digest(value.encode('utf-8',errors='surrogatepass'))
        return result

def _review_reasons(reasons,limit=None):
    if not isinstance(reasons,list): return [WITHHELD_DETAIL]
    result=[]
    for reason in reasons if limit is None else reasons[:limit]:
        try: result.append(_diagnostic_text(WITHHELD_DETAIL if reason==LEGACY_WITHHELD_DETAIL else reason))
        except (ValueError,UnicodeError): result.append(WITHHELD_DETAIL)
    return result

def _age_only_review(row):
    reasons=row.get('reasons') if isinstance(row,dict) else None
    return isinstance(reasons,list) and bool(reasons) and all(reason=='review older than 30 days' for reason in reasons)

def health_status(path,review_limit=20):
    """Screen even old cached fields; keep the full local receipt unchanged."""
    try: status=bounded_json_file(path,1_000_000)
    except (OSError,ValueError,RecursionError): return {'status':'needs attention','error':'Maintenance status is unavailable, invalid or exceeds the 1 MB health-read limit; inspect the retained private receipt.'}
    if not isinstance(status,dict): return {'status':'needs attention','error':'Maintenance status is invalid.'}
    public={}
    for key in ('at','status','stage','git','synced_at','aggregation','error_type','error'):
        if key not in status: continue
        try: public[key]=_diagnostic_text(WITHHELD_DETAIL if status[key]==LEGACY_WITHHELD_DETAIL else status[key])
        except (ValueError,UnicodeError): public[key]='needs attention' if key=='status' else WITHHELD_DETAIL
    for key in ('captures_linked','completed_private_artifacts_removed'):
        value=status.get(key)
        if type(value) is int and 0<=value<=2**63-1: public[key]=value
    review=status.get('review',[])
    if not isinstance(review,list): review=[]
    public['review_count']=len(review); public['review_truncated']=len(review)>review_limit
    bounded=[]
    for row in sorted(review,key=_age_only_review)[:review_limit]:
        if not isinstance(row,dict): continue
        item=_review_path(row); reasons=row.get('reasons',[])
        item.update(reason_count=len(reasons) if isinstance(reasons,list) else None,
                    reasons_truncated=isinstance(reasons,list) and len(reasons)>5,
                    reasons=_review_reasons(reasons,5))
        bounded.append(item)
    public['review']=bounded
    return public

def add_review(status,path,reasons):
    try: relative=path.relative_to(s.VAULT).as_posix()
    except ValueError: relative=path.as_posix()
    row=_review_path({'path':relative}); row['reasons']=_review_reasons(reasons)
    status['review'].append(row)

def _source_representations(path):
    """Compiler-equivalent newline/BOM digests, with constant-sized buffers."""
    hashes={(newline,bom):hashlib.sha256(b'\xef\xbb\xbf' if bom else b'')
            for newline in ('\n','\r\n','\r') for bom in (False,True)}
    decoder=codecs.getincrementaldecoder('utf-8-sig')('strict'); pending=''
    def update(text):
        normalized=text.replace('\r\n','\n').replace('\r','\n')
        for newline in ('\n','\r\n','\r'):
            raw=normalized.replace('\n',newline).encode('utf-8')
            hashes[newline,False].update(raw); hashes[newline,True].update(raw)
    with path.open('rb') as stream:
        expected=os.fstat(stream.fileno()).st_size; remaining=expected
        while remaining:
            chunk=stream.read(min(65536,remaining))
            if not chunk: raise ValueError('Source changed during a bounded streaming read.')
            remaining-=len(chunk)
            text=pending+decoder.decode(chunk,final=False); pending=''
            if text.endswith('\r'): text,pending=text[:-1],'\r'
            update(text)
        if stream.read(1) or os.fstat(stream.fileno()).st_size!=expected:
            raise ValueError('Source grew during a bounded streaming read.')
        update(pending+decoder.decode(b'',final=True))
    return {digest.hexdigest() for digest in hashes.values()}

def _source_hash_matches(path,recorded):
    return _current_hash(path)==recorded or recorded in _source_representations(path)

def review_sources(path,meta):
    stale=[]
    sources=meta.get('sources')
    if sources is None: sources=[]
    if not isinstance(sources,list):
        stale.append('invalid sources metadata; expected a list of vault-relative Markdown paths')
        sources=[]
    hashes=meta.get('source_hashes')
    if hashes is None: hashes={}
    if not isinstance(hashes,dict):
        stale.append('invalid source_hashes metadata; expected a path-to-SHA256 mapping')
        hashes={}
    for src in sources:
        try: source=_diagnostic_path(src)
        except (ValueError,TypeError,UnicodeError,OSError):
            stale.append('invalid source path metadata; original preserved')
            continue
        recorded=hashes.get(src)
        if recorded is not None and (not isinstance(recorded,str) or not re.fullmatch('[a-fA-F0-9]{64}',recorded)):
            stale.append('invalid SHA256 metadata for source: '+src)
            continue
        if not source.is_file(): stale.append('missing source: '+src)
        elif recorded and not _source_hash_matches(source,recorded.lower()): stale.append('source changed: '+src)
        elif not recorded and source.stat().st_mtime>path.stat().st_mtime:
            stale.append('source may have changed; no recorded hash: '+src)
    if time.time()-path.stat().st_mtime>30*86400: stale.append('review older than 30 days')
    return stale

def _compiler_history(path):
    relative=path.relative_to(s.VAULT).as_posix().casefold()
    base=WIKI_BASE.casefold()
    return relative==base+'log.md' or relative.startswith((base+'log-archives/',base+'receipts/'))

def _enumeration_failure_path(error,root):
    """Keep a failed subtree's lexical identity; never use it as read authority."""
    value=getattr(error,'filename',None)
    if not isinstance(value,str) or not value or '\x00' in value: return root
    try:
        path=Path(value)
        if not path.is_absolute() or '..' in path.parts: return root
        relative=path.relative_to(root)
        if any(part.startswith('.') for part in relative.parts): return root
        # os.walk prunes these paths before descent; an unexpected error
        # filename must not point the owner beyond that same boundary.
        for parent in (path,*path.parents):
            if parent==root: break
            if parent.is_symlink() or os.path.isjunction(parent): return root
        return path
    except (OSError,ValueError): return root

def _derived_review_pages(status):
    """Enumerate designated summaries by path, without reading original notes."""
    pages=set(); failed=set()
    central=s.VAULT/'02-Areas/AI-Memory'
    try:
        if central.parent.is_symlink() or os.path.isjunction(central.parent):
            failed.add(central.parent)
        elif central.is_symlink() or os.path.isjunction(central):
            failed.add(central)
        elif central.is_dir():
            for directory,dirs,files in os.walk(central,followlinks=False,onerror=lambda error:failed.add(_enumeration_failure_path(error,central))):
                parent=Path(directory)
                dirs[:]=sorted((name for name in dirs if not name.startswith('.')
                               and not (parent/name).is_symlink() and not os.path.isjunction(parent/name)),
                              key=lambda name:(name.casefold(),name))
                pages.update(parent/name for name in files if name.casefold().endswith('.md'))
    except OSError: failed.add(central)
    try: roots=sorted(s.VAULT.iterdir(),key=lambda p:(p.name.casefold(),p.name))
    except OSError: roots=[]; failed.add(s.VAULT)
    for root in roots:
        kind=root.name.casefold()
        if kind not in ('01-projects','maps'): continue
        try:
            if root.is_symlink() or os.path.isjunction(root) or not root.is_dir(): continue
            if kind=='maps':
                pages.update(p for p in root.iterdir() if p.name.casefold()=='ai-context.md' and p.is_file())
                continue
            for directory,dirs,files in os.walk(root,followlinks=False,onerror=lambda error:failed.add(_enumeration_failure_path(error,root))):
                parent=Path(directory)
                dirs[:]=sorted((name for name in dirs if not name.startswith('.')
                               and not (parent/name).is_symlink() and not os.path.isjunction(parent/name)),
                              key=lambda name:(name.casefold(),name))
                pages.update(parent/name for name in files if name.casefold()=='ai-memory.md')
        except OSError: failed.add(root)
    for root in sorted(failed,key=lambda p:(p.as_posix().casefold(),p.as_posix())):
        add_review(status,root,['designated derived namespace could not be enumerated; original preserved'])
    return sorted(pages,key=lambda p:(p.relative_to(s.VAULT).as_posix().casefold(),p.relative_to(s.VAULT).as_posix()))

def _capture_link(path):
    relative=path.relative_to(s.VAULT).as_posix()
    _diagnostic_path(relative)
    if any(c in relative for c in '[]#^') or any(ord(c)<32 or c in '\x7f\u2028\u2029' for c in relative):
        raise ValueError('Capture path cannot be represented as a safe Markdown link.')
    return relative[:-3]

def _display_text(value,limit):
    _diagnostic_text(value,limit)
    return html.escape(' '.join(value.split()),quote=True)

class _DailyIdentityReview(ValueError):
    """An owner-edited or ambiguous marker must not cause another entry."""

def _daily_note(when):
    """The daily note of that day: path, SHA256 on disk or None when it has to be created, byte order mark, text."""
    target=s.safe_path('05-Daily/'+when.strftime('%Y-%m-%d-%A')+'.md')
    before=None; preserve_bom=False
    if target.exists():
        raw_daily,body=_read_derived(target); before=s.digest(raw_daily)
        preserve_bom=raw_daily.startswith(codecs.BOM_UTF8)
    else:
        _,body=_read_derived(s.safe_path('Templates/daily-note.md'))
        replacements={
            '<% tp.file.creation_date("YYYY-MM-DD") %>':when.strftime('%Y-%m-%d'),
            '<% moment(tp.file.title,\'YYYY-MM-DD\').format("dddd, MMMM DD, YYYY") %>':when.strftime('%A, %B %d, %Y'),
            '<% moment(tp.file.title,\'YYYY-MM-DD\').subtract(1,\'d\').format("YYYY-MM-DD-dddd") %>':(when-timedelta(days=1)).strftime('%Y-%m-%d-%A'),
            '<% moment(tp.file.title,\'YYYY-MM-DD\').add(1,\'d\').format("YYYY-MM-DD-dddd") %>':(when+timedelta(days=1)).strftime('%Y-%m-%d-%A'),
            '<% tp.file.title %>':when.strftime('%Y-%m-%d')}
        for a,b in replacements.items(): body=body.replace(a,b)
    return target,before,preserve_bom,body

def _daily_entries(body):
    """The line below each capture marker of a daily note; None for a marker that is there twice.

    A longer line than a marker or an entry can be is an owner's text, and a pass keeps the entries of all days."""
    lines=body.split('\n'); entries={}
    for line,below in zip(lines,lines[1:]+['']):
        if line.startswith('<!-- brain-capture:') and len(line)<1000: entries[line]=None if line in entries or len(below)>=1000 else below
    return entries

def _entry_missing(p,meta,entries):
    """False when the daily note has the entry of this capture; an edited or doubled one needs the owner."""
    marker,identity=_entry_lines(p,meta)
    if marker not in entries: return True
    if entries[marker]!=identity: raise _DailyIdentityReview('Daily capture identity needs owner reconciliation.')
    return False

def _entry_lines(p,meta):
    return ('<!-- brain-capture:'+meta['event_id']+' -->',
            '- **What / Why / How / Result / Next:** [['+_capture_link(p)+'|Saved milestone and evidence]]')

def _daily_link(p,raw,meta,when):
    marker,identity=_entry_lines(p,meta)
    target,before,preserve_bom,body=_daily_note(when)
    if not _entry_missing(p,meta,_daily_entries(body)): return False
    title=_display_text(next((line[2:] for line in raw.splitlines() if line.startswith('# ')),'AI milestone'),180)
    source=_display_text(meta['source_app'],2000)
    entry=f'\n### {when:%H:%M} — {title}\n{marker}\n{identity}\n- **Source:** {source}\n- **Links:** [[Maps/AI-Context]]\n'
    if '## Work Log' not in body: body+='\n## Work Log\n'
    start=body.index('## Work Log')+len('## Work Log'); end=body.find('\n## ',start)
    if end<0: body=body.rstrip()+'\n'+entry
    else: body=body[:end].rstrip()+'\n'+entry+'\n'+body[end:]
    if preserve_bom:body='\ufeff'+body
    if len(body.encode('utf-8'))>2_000_000: raise ValueError('Daily note exceeds the bounded note-size contract.')
    if _current_hash(target)!=before: raise ValueError('Daily note changed during linking; owner content preserved.')
    s._write(target,body,'daily_capture_link',expected_sha256=before)
    return True

def _last_synced(now):
    """When the notes last reached the other devices, from the pass before; a device without one starts its clock now."""
    try:
        last=s.bounded_json_file(s.STATE/'maintenance-status.json',1_000_000).get('synced_at')
        return last if datetime.fromisoformat(last)<=datetime.fromisoformat(now) else now
    except (OSError,ValueError,TypeError,RecursionError,AttributeError): return now

def _capture_pass(p,link):
    """Read one capture and give it to link: the answer, or False with the reason why the owner has to look."""
    try: _capture_link(p)
    except (OSError,UnicodeError,ValueError): return False,'capture path cannot be safely linked; original preserved'
    try: _,raw=_read_derived(p); meta=parse_meta(raw)
    except (OSError,UnicodeError,ValueError): return False,'capture could not be read; original preserved'
    if not isinstance(meta,dict) or not all(meta.get(key) for key in ('captured_at','event_id','source_app')):
        return False,'capture metadata missing; original preserved'
    if not all(isinstance(meta[key],str) for key in ('event_id','source_app')):
        return False,'invalid capture metadata types; original preserved'
    try:
        s.clean_text(meta['event_id'],180); s.clean_text(meta['source_app'],2000)
        if any(x in meta['event_id'] for x in ('\r','\n','-->')): raise ValueError('Invalid capture marker.')
    except ValueError: return False,'invalid capture metadata; original preserved'
    try: when=bounded_capture_datetime(meta['captured_at']); when-timedelta(days=1); when+timedelta(days=1)  # A daily note links both.
    except (ValueError,OverflowError): return False,'invalid capture date; original preserved'
    try: return link(p,raw,meta,when),None
    except _DailyIdentityReview:
        return False,'daily capture marker has an edited, missing or ambiguous identity; owner must reconcile the existing daily entry before retry; owner content preserved'
    except (OSError,UnicodeError,ValueError):
        return False,'daily note or template could not be linked; inspect the daily/template path, UTF-8, write access and concurrent changes; original preserved'

def _may_link(status):
    if cfg.ROLE!='maintainer':
        status['aggregation']='skipped: capture/search device'; return False
    try: cfg.require_maintainer(); return True
    except PermissionError:
        status['aggregation']='skipped: shared ownership could not be verified; Git synchronization remains enabled'; return False

def _link_captures(status):
    """Give every capture its entry in the daily note of its day.

    A save waits for the writer lock and gives up after brain_store.WRITE_WAIT. So all captures are read without the
    lock, and each daily note once; only those without an entry are read again under it, and linked."""
    captures=sorted((s.VAULT/'00-Inbox/AI-Captures').glob('*.md')) if _may_link(status) else []
    entries={}; reasons={}; missing=[]
    def look(p,raw,meta,when):
        day=when.date()
        if day not in entries:
            try: entries[day]=_daily_entries(_daily_note(when)[-1])
            except (OSError,UnicodeError,ValueError): entries[day]=None
        if entries[day] is None: raise ValueError('Daily note or template cannot be read.')
        return _entry_missing(p,meta,entries[day])
    for p in captures:
        absent,reasons[p]=_capture_pass(p,look)
        if absent: missing.append(p)
    with FileLock(str(s.STATE/'writer.lock'),timeout=30) if missing else nullcontext():
        if not _may_link(status): return  # Reading took a while: another device may be the maintainer by now.
        for p in missing:
            linked,reasons[p]=_capture_pass(p,_daily_link); status['captures_linked']+=linked
    for p in captures:
        if reasons[p]: add_review(status,p,[reasons[p]])

def maintenance(sync=True):
    status={'at':s.stamp(),'status':'running','stage':'starting','captures_linked':0,'review':[],'git':'pending' if sync else 'not requested'}
    with FileLock(str(s.STATE/'maintenance.lock'),timeout=1):
      cfg.write_admission()
      status['synced_at']=_last_synced(status['at'])
      save_status(status)
      try:
       status['stage']='local maintenance'
       _link_captures(status)
       for p in _derived_review_pages(status):
           # Compiler history has no derived-header review contract. In
           # particular, a legacy raw archive may exceed the note-size cap.
           if _compiler_history(p): continue
           try:
               s.safe_path(p.relative_to(s.VAULT).as_posix())
               _,raw=_read_derived(p); meta=frontmatter(raw,strict=True)
           except (OSError,UnicodeError,ValueError):
               add_review(status,p,['derived metadata could not be read; original preserved']); continue
           if not isinstance(meta,dict) or not meta: continue
           try: stale=review_sources(p,meta)
           except (OSError,UnicodeError,ValueError,TypeError): stale=['source metadata could not be validated; original preserved']
           if stale: add_review(status,p,stale)
       # Child stdout/stderr can retain independent append descriptors. Do not
       # copy/truncate or rename a potentially live log without writer ownership.
       for p in (s.ROOT/'logs').glob('service-*.log'):
           # Retired in v0.2.9: nothing appends to this file any more, so its size is no longer a growing one.
           if p.name=='service-maintenance.log':continue
           if p.stat().st_size>5_000_000:
               status.update(status='needs attention',error='Operational log rotation is deferred: active logs are preserved and may continue growing.')
       from brain_wiki import cleanup
       with FileLock(str(s.STATE/'writer.lock'),timeout=30): status['completed_private_artifacts_removed']=cleanup()
       if sync:
            status['stage']='Git synchronization'
            save_status(status)
            try:
                from brain_git import sync as sync_git, GitSyncError, cleanup_reporting
                status_before_git=status['status']
                def report_git_cleanup_wait():
                    status.update(status='needs attention',stage='Git cleanup pending',
                        git='needs attention: Git process cleanup is not yet verified; this maintenance pass still owns its locks.')
                    save_status(status)
                with cleanup_reporting(report_git_cleanup_wait):
                    status['git']=sync_git()
                if status['git'].startswith('synced'): status['synced_at']=s.stamp()
                status['status']=status_before_git
            except GitSyncError as e:
                try: status['git']='needs attention: '+_diagnostic_text(str(e))
                except (ValueError,UnicodeError): status['git']='needs attention: Git synchronization requires local review; diagnostic withheld'
                status['status']='needs attention'
            except Exception as e:
                status['git']='needs attention: Git synchronization failed; inspect local logs ('+type(e).__name__+')'
                status['status']='needs attention'
       if status['status']=='running': status['status']='completed'
       status['stage']='finished'
       save_status(status)
      except Exception as exc:
        status.update(status='needs attention',error_type=type(exc).__name__,error='Maintenance aborted; inspect local logs.')
        if sync: status['git']='not completed: maintenance aborted'
        save_status(status)
        raise
    return status

def _attention_line(status):
    """One bounded line for the service log when a pass needs attention. The service keeps only error output of
    a pass, and the saved status is overwritten by the next pass, so this is the lasting record of the failure."""
    # Each value is cut on its own, so the record is always complete JSON. The Git state is kept at the length its
    # own diagnostic limit allows (2,000 characters): its reason comes after the path and must not be cut away.
    fields={name:str(status[name])[:2000 if name=='git' else 400] for name in ('at','status','stage','error_type','error','git') if status.get(name) is not None}
    return json.dumps(fields,ensure_ascii=False)

if __name__=='__main__':
    result=maintenance('--no-sync' not in sys.argv)
    if result.get('status')=='needs attention':
        sys.stderr.buffer.write((_attention_line(result)+'\n').encode('utf-8'));sys.stderr.buffer.flush()
    print(json.dumps(result))
