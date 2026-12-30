"""The repair pass opens only what changed since an earlier pass, and still finds every change. Synthetic notes only."""
from contextlib import closing
import json
import os
from pathlib import Path

import pytest

import brain_index as index
import brain_settings as cfg
from test_index_coverage import add_note, config, database

HOUR=1_800_000_000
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
        opened.clear();known=index.KnownNotes(cfg.STATE/'known.json');plan=index.RepairPlan()
        result=index.status(known=known,repair=plan,**options);known.save(bool(result.get('inventory_stable')))
        return result,sorted(opened),plan
    return names,clock,scan


def test_a_pass_reads_a_note_once_and_the_next_pass_only_what_changed(notes):
    names,clock,scan=notes
    first,opened,_=scan()
    assert first['status']=='verified' and opened==sorted(names)  # Two scans of the folder, one read of each note.
    due=[name for name in names if index.zlib.crc32(name.encode())%23==HOUR//3600%23]
    changed,removed=[name for name in names if name not in due][:2]
    (cfg.VAULT/changed).write_text('A longer text than before.');os.utime(cfg.VAULT/changed,ns=(OLD+10**9,OLD+10**9))
    (cfg.VAULT/removed).unlink()
    second,opened,plan=scan()
    assert second['status']=='needs review' and plan.files=={changed} and plan.removed=={removed}
    assert opened==sorted({changed,*due}) and len(due)<8
    assert set(json.loads((cfg.STATE/'known.json').read_text())['notes'])==set(names)-{changed,removed}
    # What a pass concludes from memory is what a full read concludes.
    full=index.status()
    assert {key:second[key] for key in ('status','coverage','vectors')}=={key:full[key] for key in ('status','coverage','vectors')}


def test_a_note_that_does_not_match_the_index_is_read_again_by_the_next_pass(notes):
    names,_,scan=notes;scan();path=cfg.STATE/'known.json';value=json.loads(path.read_text())
    value['notes'][names[0]][4]='0'*64;path.write_text(json.dumps(value))  # A wrong memory of an unchanged note.
    due=index.zlib.crc32(names[0].encode())%23==HOUR//3600%23
    wrong,_,plan=scan()
    assert due or wrong['coverage']['stale']==1 and plan.files=={names[0]}
    result,opened,_=scan()
    assert result['status']=='verified' and names[0] in opened


def test_an_edit_that_kept_size_and_time_is_found_within_a_day_of_passes(notes):
    names,clock,scan=notes
    scan();note=cfg.VAULT/names[0];before=note.stat();text=note.read_bytes()
    note.write_bytes(text[::-1]);os.utime(note,ns=(before.st_atime_ns,before.st_mtime_ns))
    found=[]
    for hour in range(23):
        clock[0]=HOUR+hour*3600;result,opened,plan=scan();found.append(plan.files=={names[0]})
        assert len(opened)<12
    assert any(found) and found[-1]  # Once it was read, it stays known as changed.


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


@pytest.mark.parametrize('raw',[b'{',b'[]',b'{"version":2,"notes":{}}',b'{"version":1,"notes":[]}',b'{"version":1,"notes":{"01-Projects/Note 0.md":[1]}}'])
def test_a_memory_that_cannot_be_used_only_costs_a_full_read(notes,raw):
    names,_,scan=notes;(cfg.STATE/'known.json').write_bytes(raw)
    result,opened,_=scan()
    assert result['status']=='verified' and opened==sorted(names)


def test_a_note_that_was_written_a_moment_ago_is_not_remembered(notes):
    names,clock,scan=notes;os.utime(cfg.VAULT/names[3],ns=((HOUR-1)*10**9,)*2)
    scan()
    assert names[3] not in json.loads((cfg.STATE/'known.json').read_text())['notes']
