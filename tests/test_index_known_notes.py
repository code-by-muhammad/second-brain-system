"""The repair pass opens only what changed since an earlier pass, and still finds every change. Synthetic notes only."""
from contextlib import closing
import json
import os
from pathlib import Path

import pytest

import brain_index as index
import brain_settings as cfg
from test_index_coverage import add_note, config, database

HOUR=4_000_000_000  # Far ahead, so that the files made by this test are never younger than its clock.
OLD=(HOUR-86_400)*10**9


@pytest.fixture
def notes(brain,monkeypatch):
    """Forty indexed notes from yesterday, a clock, and the list of the notes that were opened."""
    config();names=[f'01-Projects/Note {number}.md' for number in range(40)]
    with closing(database()) as connection:
        for number,name in enumerate(names,1):os.utime(add_note(connection,number,name),ns=(OLD,OLD))
    clock=[HOUR];opened=[];original=Path.open
    monkeypatch.setattr(index.time,'time',lambda:clock[0]);monkeypatch.setattr(index.time,'time_ns',lambda:clock[0]*10**9)
    def record(self,*args,**kwargs):
        if self.suffix=='.md':opened.append(self.relative_to(cfg.VAULT).as_posix())
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Path,'open',record)
    def scan(**options):
        """One pass: its result and the notes that it opened."""
        opened.clear();known=index.KnownNotes(cfg.STATE/'known.json');known.reread();plan=index.RepairPlan()
        result=index.status(known=known,repair=plan,**options);known.save(bool(result.get('inventory_stable')))
        return result,sorted(opened),plan
    return names,clock,scan


def test_a_pass_reads_a_note_once_and_the_next_pass_only_what_changed(notes):
    names,clock,scan=notes
    first,opened,_=scan()
    assert first['status']=='verified' and opened==sorted(names)  # Two scans of the folder, one read of each note.
    due=[min(names)]  # One of 40 is read again.
    changed,removed=[name for name in names if name not in due][:2]
    (cfg.VAULT/changed).write_text('A longer text than before.');os.utime(cfg.VAULT/changed,ns=(OLD+10**9,OLD+10**9))
    (cfg.VAULT/removed).unlink()
    second,opened,plan=scan()
    assert second['status']=='needs review' and plan.files=={changed} and plan.removed=={removed}
    assert opened==sorted({changed,*due}) 
    assert set(json.loads((cfg.STATE/'known.json').read_text())['notes'])==set(names)-{removed}
    # What a pass concludes from memory is what a full read concludes.
    full=index.status()
    assert {key:second[key] for key in ('status','coverage','vectors')}=={key:full[key] for key in ('status','coverage','vectors')}


@pytest.fixture
def one_pass(notes,monkeypatch):
    """The whole pass of the service, with a repair that only notes which files it got."""
    import brain_index_reconcile as reconcile
    names,_,_=notes;got=[]
    async def repair(plan,files,counts,cursors,eligible,manifest,known):got.append(list(files))
    monkeypatch.setattr(reconcile,'_bounded_repair',repair);monkeypatch.setattr(cfg,'write_admission',lambda:None)
    monkeypatch.setattr(cfg,'require_local_search_runtime',lambda:None,raising=False);monkeypatch.setattr(reconcile,'_measure_chunks',lambda:None)
    def run():
        got.clear();reconcile.main()
        return json.loads((cfg.STATE/reconcile.RECEIPT).read_text()),[name for files in got for name in files]
    return names,run,reconcile


def test_the_pass_that_repairs_a_note_corrects_a_wrong_memory_of_it(one_pass):
    names,run,reconcile=one_pass;run();known=index.KnownNotes(cfg.STATE/reconcile.KNOWN)
    wrong=max(names)  # Not the one whose turn it is.
    known.rows[wrong][4]='0'*64;known.changed=True;known.save(False)
    report,repaired=run()
    assert repaired==[wrong] and report['status']=='verified'
    assert run()[1]==[]


def test_the_pass_brings_the_index_into_the_file_cache_before_it_scans(one_pass,monkeypatch):
    import brain_process
    names,run,reconcile=one_pass;steps=[];scan=index.status
    monkeypatch.setattr(brain_process,'start_read_ahead',steps.append)
    monkeypatch.setattr(index,'status',lambda **options:steps.append('scan') or scan(**options))
    run()
    assert steps==[cfg.STATE/'memory.db','scan']


def test_many_changed_notes_do_not_keep_a_slow_pass_from_the_repair(one_pass,monkeypatch):
    """Every pass can open eleven notes before its time is up; twelve do not match the index and are one batch."""
    names,run,reconcile=one_pass;assert reconcile.BATCH_FILES>=12
    for number,name in enumerate(names):
        if number<12:(cfg.VAULT/name).write_text(f'Changed {number}.');os.utime(cfg.VAULT/name,ns=(OLD,OLD))
        else:(cfg.VAULT/name).unlink()
    now=[1.0];original=Path.open
    def slow(self,*args,**kwargs):
        if self.suffix=='.md':now[0]+=index.MAX_STATUS_SECONDS/11
        return original(self,*args,**kwargs)
    monkeypatch.setattr(index.time,'monotonic',lambda:now[0]);monkeypatch.setattr(Path,'open',slow)
    done=set()
    for _ in range(6):done.update(run()[1])
    assert done==set(names[:12])


def test_the_turns_take_no_time_from_the_scans(one_pass,monkeypatch):
    """Two walks through the folder take 104 of the 120 seconds, and to open one note takes 20."""
    names,run,reconcile=one_pass;run();now=[1.0];original=Path.open
    (cfg.VAULT/names[7]).write_text('Changed.');os.utime(cfg.VAULT/names[7],ns=(OLD,OLD))
    def look(path,info):now[0]+=1.3;return path.stat().st_ctime_ns//10**9 if path.name==Path(names[7]).name else 0
    def slow(self,*args,**kwargs):
        if self.suffix=='.md':now[0]+=20
        return original(self,*args,**kwargs)
    monkeypatch.setattr(index,'_changed_at',look);monkeypatch.setattr(index.time,'monotonic',lambda:now[0]);monkeypatch.setattr(Path,'open',slow)
    assert any(run()[1]==[names[7]] for _ in range(48))


def test_a_damaged_memory_or_one_of_another_release_is_not_used(notes,monkeypatch):
    names,_,scan=notes;scan();path=cfg.STATE/'known.json';value=json.loads(path.read_text())
    value['notes'][names[0]][6]='0'*64;path.write_text(json.dumps(value))
    result,opened,plan=scan()
    assert result['status']=='verified' and opened==sorted(names) and plan==index.RepairPlan()
    monkeypatch.setattr(cfg,'VERSION','9.9.9')
    assert scan()[1]==sorted(names)


def edit_unseen(name):
    note=cfg.VAULT/name;before=note.stat();text=note.read_bytes()
    note.write_bytes(text[::-1]);os.utime(note,ns=(before.st_atime_ns,before.st_mtime_ns))
    after=note.stat();assert (before.st_size,before.st_mtime_ns,before.st_ino)==(after.st_size,after.st_mtime_ns,after.st_ino)


def test_the_next_pass_finds_an_edit_that_kept_size_and_time(notes):
    names,_,scan=notes;scan()
    assert index._changed_at(cfg.VAULT/names[0],(cfg.VAULT/names[0]).stat())>0
    edit_unseen(names[0])
    assert scan()[2].files=={names[0]}


def test_without_a_change_time_such_an_edit_is_found_in_48_passes_at_any_hour(notes,monkeypatch):
    names,clock,scan=notes;monkeypatch.setattr(index,'_changed_at',lambda path,info:0)
    scan();edit_unseen(names[0])
    found=[]
    for count in range(48):
        clock[0]=HOUR+count*24*3600;result,opened,plan=scan();found.append(plan.files=={names[0]})  # Always at the same hour.
        assert len(opened)<12
    assert any(found) and found[-1]  # Once it was read, it stays known as changed.


def test_a_note_that_became_unreadable_unseen_ends_in_the_receipt(one_pass,monkeypatch):
    names,run,_=one_pass;monkeypatch.setattr(index,'_changed_at',lambda path,info:0);run()
    note=cfg.VAULT/min(names);size=note.stat().st_size;note.write_bytes(b'---\n'+b'x'*(size-4));os.utime(note,ns=(OLD,OLD))
    assert run()[0]['status']=='needs attention'


def test_a_slow_disk_never_keeps_a_pass_busy_with_notes_that_did_not_change(notes,monkeypatch):
    """Nine notes are due in each pass, and to open one takes 50 seconds of the 120."""
    names,_,scan=notes;scan();monkeypatch.setattr(index.KnownNotes,'PARTS',5)
    now=[1.0];original=Path.open;again=set()
    def slow(self,*args,**kwargs):
        if self.suffix=='.md':now[0]+=50
        return original(self,*args,**kwargs)
    monkeypatch.setattr(index.time,'monotonic',lambda:now[0]);monkeypatch.setattr(Path,'open',slow)
    for _ in names:
        result,opened,_=scan();again.update(opened)
        assert result['status']=='verified' and len(opened)<=1
    assert again==set(names)  # Not the same few each time.


def test_a_slow_walk_does_not_stop_the_turns(notes,monkeypatch):
    """To look at a note takes a second, so the notes at the end are reached after more than 30."""
    names,_,scan=notes;now=[1.0];again=set()
    def look(path,info):now[0]+=1;return 0
    monkeypatch.setattr(index,'_changed_at',look);monkeypatch.setattr(index.time,'monotonic',lambda:now[0]);scan()
    for _ in range(48):again.update(scan()[1])
    assert again==set(names)


def test_a_note_with_a_future_time_is_not_remembered_while_it_is_written(notes,monkeypatch):
    names,clock,scan=notes;os.utime(cfg.VAULT/names[3],ns=((HOUR+86_400)*10**9,)*2)
    monkeypatch.setattr(index,'_changed_at',lambda path,info:(HOUR-1)*10**9 if path.name==Path(names[3]).name else OLD);scan()
    assert set(json.loads((cfg.STATE/'known.json').read_text())['notes'])==set(names)-{names[3]}


def test_notes_from_the_future_are_remembered_too(notes):
    """The clock ran ahead when they were written, or was set back since."""
    names,clock,scan=notes;clock[0]=HOUR-10*86_400;scan()
    assert len(scan()[1])==1


@pytest.mark.parametrize('error',[OSError(5,'input/output error'),PermissionError(13,'in use, denied, or a bad sector on Windows')])
def test_a_note_that_cannot_be_read_is_not_verified_from_memory(notes,monkeypatch,error):
    names,_,scan=notes;monkeypatch.setattr(index,'_changed_at',lambda path,info:0);scan();original=Path.open
    def broken(self,*args,**kwargs):
        if self==cfg.VAULT/min(names):raise error
        return original(self,*args,**kwargs)
    with monkeypatch.context() as other:
        other.setattr(Path,'open',broken)
        for _ in range(2):assert scan()[0]['error_type']==type(error).__name__
    assert scan()[0]['status']=='verified'


def test_a_notes_folder_that_cannot_be_reached_ends_in_the_receipt(one_pass,monkeypatch):
    _,run,_=one_pass;run();original=Path.is_dir
    def broken(self,*args,**kwargs):
        if self==cfg.VAULT:raise OSError(5,'input/output error')
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Path,'is_dir',broken)
    assert run()[0]['status']=='needs attention'


def test_the_turns_open_only_what_a_scan_would_open(notes,tmp_path):
    names,_,scan=notes;scan()
    for rule in (Path(min(names)).name,'/01-Projects'):  # The note, or a folder above it.
        (cfg.VAULT/'.gitignore').write_text(rule+'\n')
        assert scan()[1]==[]
        (cfg.VAULT/'.gitignore').unlink();scan();scan()
    folder=(cfg.VAULT/names[0]).parent;outside=tmp_path/'outside';folder.rename(outside)
    if os.name=='nt':import _winapi;_winapi.CreateJunction(str(outside),str(folder))
    else:folder.symlink_to(outside,target_is_directory=True)
    result,opened,_=scan()
    assert result['reason']=='linked_directory' and opened==[]


def test_a_notes_folder_that_is_away_costs_neither_the_memory_nor_a_turn(notes,monkeypatch):
    names,_,scan=notes;monkeypatch.setattr(index,'_changed_at',lambda path,info:0);scan();edit_unseen(min(names))
    away=cfg.VAULT.with_name('away');cfg.VAULT.rename(away)
    before=(cfg.STATE/'known.json').read_text()
    assert scan()[0]['reason']=='vault_unavailable' and (cfg.STATE/'known.json').read_text()==before
    away.rename(cfg.VAULT)
    assert scan()[2].files=={min(names)}


def test_a_memory_that_cannot_be_saved_does_not_end_the_pass(notes):
    _,_,scan=notes;(cfg.STATE/'known.tmp').mkdir()
    assert scan()[0]['status']=='verified' and not (cfg.STATE/'known.json').exists()


def test_the_memory_is_never_written_through_a_link(notes,tmp_path):
    _,_,scan=notes;other=tmp_path/'other.txt';other.write_text('keep me');os.link(other,cfg.STATE/'known.tmp')
    scan()
    assert other.read_text()=='keep me' and (cfg.STATE/'known.json').is_file()


def test_a_scan_that_ran_out_of_time_is_continued_by_the_next(notes,monkeypatch):
    names,_,scan=notes;now=[1.0];read=[0];original=index.KnownNotes.put
    def slow(self,*args):
        read[0]+=1;now[0]+=index.MAX_STATUS_SECONDS/20
        return original(self,*args)
    monkeypatch.setattr(index.time,'monotonic',lambda:now[0])
    with monkeypatch.context() as disk:
        disk.setattr(index.KnownNotes,'put',slow);stopped,opened,_=scan()
    assert stopped['reason']=='status_time_limit' and 20<=len(opened)<=21
    result,opened,_=scan()
    assert result['status']=='verified' and 19<=len(opened)<=20+8


@pytest.mark.parametrize('raw',[b'{',b'[]',b'{"version":2,"notes":{}}',b'{"version":"0.2.22","pass":0,"notes":[]}'])
def test_a_memory_that_cannot_be_used_only_costs_a_full_read(notes,raw):
    names,_,scan=notes;(cfg.STATE/'known.json').write_bytes(raw)
    result,opened,_=scan()
    assert result['status']=='verified' and opened==sorted(names)


@pytest.mark.parametrize('value',[{'pass':'1','notes':{}},{'pass':1},{'pass':1,'notes':{'01-Projects/Note 0.md':[1,2,3,4,'a',False,'b']}}])
def test_a_memory_of_another_shape_is_not_used(notes,value):
    names,_,scan=notes;value={'version':cfg.VERSION,**value}
    (cfg.STATE/'known.json').write_text(json.dumps({**value,'sha256':index.KnownNotes._digest(value)}))
    result,opened,_=scan()
    assert result['status']=='verified' and opened==sorted(names)


def test_a_note_that_was_written_a_moment_ago_is_not_remembered(notes):
    names,clock,scan=notes;os.utime(cfg.VAULT/names[3],ns=((HOUR-1)*10**9,)*2)
    scan()
    assert names[3] not in json.loads((cfg.STATE/'known.json').read_text())['notes']
