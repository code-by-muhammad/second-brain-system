"""The two relation writers keep no compiled statement per batch size, write what they wrote before, and are refused
when the pinned source differs. All data is synthetic."""
import asyncio
import functools
import hashlib
import inspect
from pathlib import Path
import sqlite3
import pytest
import brain_index_worker as worker

NOW='2026-01-01 00:00:00.000000'
NAMES=tuple(worker.WRITES_SHA256)
SIZES=(1,2,3,4,5,6,7,8)


def _module():
    from basic_memory.repository import relation_repository
    return relation_repository


@pytest.fixture(autouse=True)
def reviewed(monkeypatch):
    """Every test starts from the reviewed writers, whatever an earlier test in this process installed.

    The worker's record of what it installed is set aside with them, so the class and that record agree again
    afterwards: a later install that found a wrapper it did not record would refuse it."""
    module=_module();found={}
    for name in NAMES:
        current=module.RelationRepository.__dict__[name];found[name]=getattr(current,'replaces',current)
        monkeypatch.setattr(module.RelationRepository,name,found[name])
    monkeypatch.setattr(worker,'_writes',{})
    monkeypatch.setattr(worker,'_installed',worker._installed)
    return found


def _engine(path):
    from basic_memory import db
    return db._create_sqlite_engine('sqlite+aiosqlite:///'+Path(path).as_posix(),db.DatabaseType.FILESYSTEM)


def _seed(path):
    """One source note at generation 5 and eight target notes, no relations yet."""
    from basic_memory.models import Base
    async def create():
        engine=_engine(path)
        try:
            async with engine.begin() as connection:await connection.run_sync(Base.metadata.create_all)
        finally:await engine.dispose()
    asyncio.run(create())
    writer=sqlite3.connect(path,timeout=1)
    writer.execute("INSERT INTO project(id,external_id,name,permalink,path,is_active,created_at,updated_at) VALUES (1,'p','brain','brain','/vault',1,?,?)",(NOW,NOW))
    writer.executemany("INSERT INTO entity(id,external_id,title,note_type,content_type,project_id,file_path,created_at,updated_at) VALUES (?,?,?,'note','text/markdown',1,?,?,?)",
                       [(number,'e%d'%number,'Note %d'%number,'Note %d.md'%number,NOW,NOW) for number in range(1,10)])
    writer.execute("INSERT INTO note_content(entity_id,project_id,external_id,file_path,markdown_content,db_version,db_checksum,file_write_status,updated_at) VALUES (1,1,'e1','Note 1.md','',5,'c','synced',?)",(NOW,))
    writer.commit();writer.close()


def _write_every_size(path):
    """Publish one relation batch of each size, then resolve each batch's targets, as the indexer does.

    Returns how many statements the engine's compiled cache gained and the relation rows that were written."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from basic_memory import db
    from basic_memory.models import Relation
    module=_module()
    async def scenario():
        engine=_engine(path);cache=engine.sync_engine._compiled_cache
        try:
            sessions=async_sessionmaker(engine,expire_on_commit=False);repository=module.RelationRepository(project_id=1)
            before=len(cache)
            for size in SIZES:
                writes=[module.AcceptedRelationWrite(relation_type='size %d'%size,target_name='Note %d'%target,context=None)
                        for target in range(2,2+size)]
                async with db.scoped_session(sessions) as session:
                    assert (await repository.upsert_relation_generation(session,entity_id=1,generation=5,relations=writes)).generation_is_current
                async with db.scoped_session(sessions) as session:
                    rows=(await session.execute(select(Relation.id,Relation.to_name).where(Relation.relation_type=='size %d'%size))).all()
                    resolved=[module.ResolvedRelationWrite(relation_id=row_id,from_id=1,generation=5,original_target_name=name,
                                                           target_id=int(name.split()[1]),target_external_id='e'+name.split()[1],
                                                           relation_type='size %d'%size) for row_id,name in rows]
                    result=await repository.apply_resolved_targets(session,resolved)
                    assert not result.stale_relation_ids and result.affected_entity_ids=={1}
            grown=len(cache)-before
        finally:await engine.dispose()
        return grown
    grown=asyncio.run(scenario())
    reader=sqlite3.connect(path)
    try:rows=reader.execute('SELECT from_id,to_id,to_name,relation_type,generation FROM relation ORDER BY relation_type,to_name').fetchall()
    finally:reader.close()
    return grown,rows


def test_locked_dependency_carries_the_reviewed_writers():
    module=_module()
    for name,reviewed in worker.WRITES_SHA256.items():
        assert hashlib.sha256(inspect.getsource(module.RelationRepository.__dict__[name]).encode()).hexdigest()==reviewed


def test_reviewed_writers_keep_a_statement_for_every_batch_size(tmp_path):
    _seed(tmp_path/'reviewed.db')
    grown,rows=_write_every_size(tmp_path/'reviewed.db')
    # Two writer statements per size are what the server kept for each size a growing daily note passed through.
    assert grown>=2*len(SIZES) and len(rows)==sum(SIZES)


def test_patched_writers_write_the_same_rows_and_keep_no_statement_per_size(tmp_path):
    _seed(tmp_path/'reviewed.db');_seed(tmp_path/'patched.db')
    _,expected=_write_every_size(tmp_path/'reviewed.db')
    worker.install_relation_writes()
    grown,rows=_write_every_size(tmp_path/'patched.db')
    assert rows==expected and all(row[1] is not None for row in rows)
    # What is left is the fixed-shape reads, compiled once whatever the batch size.
    assert grown<len(SIZES)


def test_installing_twice_changes_nothing_more(reviewed):
    module=_module();worker.install_relation_writes()
    first={name:module.RelationRepository.__dict__[name] for name in NAMES}
    assert all(first[name].replaces is reviewed[name] for name in NAMES)
    worker.install_relation_writes()
    assert {name:module.RelationRepository.__dict__[name] for name in NAMES}==first


def test_search_refresh_install_also_installs_the_writers(monkeypatch,reviewed):
    # Starts from the reviewed loader whatever an earlier test installed, and puts everything back afterwards.
    module=_module();loader=module.RelationRepository.__dict__['load_search_refresh_for_generation']
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',getattr(loader,'replaces',loader))
    monkeypatch.setattr(module,'joinedload',module.joinedload)
    monkeypatch.setattr(worker,'_installed',None)
    worker.install_search_refresh()
    assert all(_module().RelationRepository.__dict__[name].replaces is reviewed[name] for name in NAMES)


@pytest.mark.parametrize('name',NAMES)
def test_changed_writer_is_refused_and_neither_is_replaced(monkeypatch,reviewed,name):
    module=_module()
    async def changed(self,session,*args,**kwargs):return None
    monkeypatch.setattr(module.RelationRepository,name,changed)
    with pytest.raises(worker.Refused,match='^relation_writes_not_reviewed$'):worker.install_relation_writes()
    for other in NAMES:
        assert module.RelationRepository.__dict__[other] is (changed if other==name else reviewed[other])


@pytest.mark.parametrize('name',NAMES)
def test_wrapper_of_the_reviewed_writer_is_refused(monkeypatch,reviewed,name):
    # functools.wraps sets __wrapped__, which inspect.getsource follows: the source would hash as reviewed.
    module=_module()
    @functools.wraps(reviewed[name])
    async def wrapper(self,session,*args,**kwargs):return await reviewed[name](self,session,*args,**kwargs)
    monkeypatch.setattr(module.RelationRepository,name,wrapper)
    with pytest.raises(worker.Refused,match='^relation_writes_not_reviewed$'):worker.install_relation_writes()
    assert module.RelationRepository.__dict__[name] is wrapper


def test_server_form_reports_refused_writers_and_does_not_stop(monkeypatch,capsys):
    module=_module()
    async def changed(self,session,*args,**kwargs):return None
    monkeypatch.setattr(module.RelationRepository,'apply_resolved_targets',changed)
    assert worker.guard_search_refresh() is False
    assert capsys.readouterr().err=='brain server: MEMORY GUARD OFF: search refresh patch refused: relation_writes_not_reviewed\n'


@pytest.mark.parametrize('name',[*NAMES,'load_search_refresh_for_generation'])
def test_server_form_refuses_a_cycle_of_wrappers_and_does_not_stop(monkeypatch,capsys,name):
    # inspect.unwrap raises ValueError on a cycle; the server must log the refusal and go on, not fail to start.
    module=_module()
    async def looped(self,session,*args,**kwargs):return None
    looped.__wrapped__=looped
    monkeypatch.setattr(module.RelationRepository,name,looped)
    assert worker.guard_search_refresh() is False
    reason='search_refresh_not_reviewed' if name.startswith('load') else 'relation_writes_not_reviewed'
    assert capsys.readouterr().err=='brain server: MEMORY GUARD OFF: search refresh patch refused: '+reason+'\n'
