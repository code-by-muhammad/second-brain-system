"""The search-refresh loader: no observations x relations product, one read snapshot, and its refusals. All data is synthetic."""
import asyncio
import hashlib
import inspect
from pathlib import Path
import sqlite3
import pytest
import brain_index_worker as worker

NOW='2026-01-01 00:00:00.000000'
OBSERVATIONS=40
RELATIONS=50


def _module():
    from basic_memory.repository import relation_repository
    return relation_repository


@pytest.fixture(autouse=True)
def reviewed(monkeypatch):
    """Every test starts from the reviewed module, whatever an earlier test in this process installed."""
    from sqlalchemy.orm import joinedload
    module=_module();current=module.RelationRepository.__dict__['load_search_refresh_for_generation']
    original=getattr(current,'replaces',current)
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',original)
    monkeypatch.setattr(module,'joinedload',joinedload)
    return original


@pytest.fixture
def patched(reviewed):
    """The worker's loader on the real class for one test."""
    module=_module();original=reviewed
    worker.install_search_refresh()
    assert module.RelationRepository.__dict__['load_search_refresh_for_generation'] is not original
    return original


def _engine(path):
    from basic_memory import db
    return db._create_sqlite_engine('sqlite+aiosqlite:///'+Path(path).as_posix(),db.DatabaseType.FILESYSTEM)


def _seed(path):
    """One note at generation 5 with observations, outgoing relations and one pending refresh marker."""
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
                       [(1,'e1','Log','Log.md',NOW,NOW),(2,'e2','Target','Target.md',NOW,NOW)])
    writer.execute("INSERT INTO note_content(entity_id,project_id,external_id,file_path,markdown_content,db_version,db_checksum,file_write_status,updated_at) VALUES (1,1,'e1','Log.md','',5,'c','synced',?)",(NOW,))
    writer.executemany("INSERT INTO observation(project_id,entity_id,content,category) VALUES (1,1,?,'note')",[('old %d'%number,) for number in range(OBSERVATIONS)])
    writer.executemany("INSERT INTO relation(project_id,from_id,to_id,to_name,relation_type) VALUES (1,1,2,'Target',?)",[('links %d'%number,) for number in range(RELATIONS)])
    writer.execute('INSERT INTO relation_search_refresh(id,project_id,entity_id,created_at) VALUES (7,1,1,?)',(NOW,))
    writer.commit()
    return writer


def _load(path,before=None):
    """Run the loader for the seeded note; return what it loaded and every SELECT it sent, with its parameters."""
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from basic_memory import db
    selects=[]
    async def scenario():
        engine=_engine(path)
        @event.listens_for(engine.sync_engine,'before_cursor_execute')
        def sent(connection,cursor,statement,parameters,*rest):
            if not statement.lstrip().upper().startswith('SELECT'):return
            selects.append((statement,parameters))
            if before:before(len(selects))
        try:
            async with db.scoped_session(async_sessionmaker(engine,expire_on_commit=False)) as session:
                loaded=await _module().RelationRepository(project_id=1).load_search_refresh_for_generation(session,entity_id=1,generation=5)
                return (loaded.refresh_ids,sorted(row.content for row in loaded.entity.observations),
                        len(loaded.entity.outgoing_relations),{row.to_entity.title for row in loaded.entity.outgoing_relations})
        finally:await engine.dispose()
    return asyncio.run(scenario()),selects


def test_locked_dependency_carries_the_reviewed_loader():
    module=_module();source=inspect.getsource(module.RelationRepository.__dict__['load_search_refresh_for_generation'])
    assert hashlib.sha256(source.encode()).hexdigest()==worker.REFRESH_SHA256
    # The loader is the module's only user of the name the patch rebinds.
    assert source.count('joinedload')==6 and inspect.getsource(module).count('joinedload')==7


def test_reviewed_loader_fetches_the_product_this_patch_removes(tmp_path):
    writer=_seed(tmp_path/'reviewed.db')
    try:
        _,selects=_load(tmp_path/'reviewed.db')
        assert [len(writer.execute(*select).fetchall()) for select in selects]==[OBSERVATIONS*RELATIONS]
    finally:writer.close()


def test_patched_loader_returns_the_same_note_without_the_product(tmp_path,patched):
    writer=_seed(tmp_path/'patched.db')
    try:
        loaded,selects=_load(tmp_path/'patched.db')
        assert loaded==((7,),sorted('old %d'%number for number in range(OBSERVATIONS)),RELATIONS,{'Target'})
        # Relations in the fenced statement, observations in their own: the rows add up, they no longer multiply.
        assert sorted(len(writer.execute(*select).fetchall()) for select in selects)==[OBSERVATIONS,RELATIONS]
    finally:writer.close()


def test_patched_loader_reads_both_statements_from_one_generation(tmp_path,patched):
    writer=_seed(tmp_path/'race.db');wrote=[]
    def before(count):
        if count!=2:return
        # Another writer publishes generation 6 after the fenced statement and before the observations are read.
        writer.execute("UPDATE observation SET content='new'");writer.execute('UPDATE note_content SET db_version=6')
        writer.commit();wrote.append(count)
    try:
        loaded,selects=_load(tmp_path/'race.db',before)
        assert wrote==[2] and len(selects)==2
        # Generation 5 was fenced, so generation 5's observations are what the refresh gets.
        assert loaded[1]==sorted('old %d'%number for number in range(OBSERVATIONS))
        assert writer.execute('SELECT DISTINCT content FROM observation').fetchall()==[('new',)]
    finally:writer.close()


def _observation_ids(path,reverse):
    """The loader's observations for the seeded note, in the order it returned them."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from basic_memory import db
    async def scenario():
        engine=_engine(path)
        try:
            async with db.scoped_session(async_sessionmaker(engine,expire_on_commit=False)) as session:
                await session.execute(text('PRAGMA reverse_unordered_selects='+('ON' if reverse else 'OFF')))
                loaded=await _module().RelationRepository(project_id=1).load_search_refresh_for_generation(session,entity_id=1,generation=5)
                return [row.id for row in loaded.entity.observations]
        finally:await engine.dispose()
    return asyncio.run(scenario())


def test_patched_loader_keeps_the_reviewed_observation_order(tmp_path,reviewed):
    # The search writer keeps the first of two observations with one permalink, so the order decides which survives.
    writer=_seed(tmp_path/'order.db')
    try:
        expected=_observation_ids(tmp_path/'order.db',reverse=False)
        assert expected==sorted(expected) and len(expected)==OBSERVATIONS
        worker.install_search_refresh()
        assert _observation_ids(tmp_path/'order.db',reverse=True)==expected
    finally:writer.close()


def test_installing_twice_changes_nothing_more(patched):
    module=_module();first=module.RelationRepository.__dict__['load_search_refresh_for_generation']
    worker.install_search_refresh()
    assert module.RelationRepository.__dict__['load_search_refresh_for_generation'] is first


def test_changed_loader_or_another_user_of_the_name_is_refused(monkeypatch):
    module=_module();original=module.RelationRepository.__dict__['load_search_refresh_for_generation']
    async def changed(self,session,*,entity_id,generation):return None
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',changed)
    with pytest.raises(worker.Refused,match='^search_refresh_not_reviewed$'):worker.install_search_refresh()
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',original)
    real=inspect.getsource
    monkeypatch.setattr(inspect,'getsource',lambda target:real(target)+'\njoinedload(other)' if target is module else real(target))
    with pytest.raises(worker.Refused,match='^search_refresh_not_reviewed$'):worker.install_search_refresh()
    assert module.RelationRepository.__dict__['load_search_refresh_for_generation'] is original


def test_foreign_wrapper_is_refused_whatever_it_claims_to_replace(monkeypatch,reviewed,capsys):
    module=_module()
    async def wrapper(self,session,*,entity_id,generation):
        return await reviewed(self,session,entity_id=entity_id,generation=generation)
    wrapper.replaces=reviewed
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',wrapper)
    with pytest.raises(worker.Refused,match='^search_refresh_not_reviewed$'):worker.install_search_refresh()
    assert worker.guard_search_refresh() is False
    assert capsys.readouterr().err=='brain server: MEMORY GUARD OFF: search refresh patch refused: search_refresh_not_reviewed\n'
    assert module.RelationRepository.__dict__['load_search_refresh_for_generation'] is wrapper
    from sqlalchemy.orm import joinedload
    assert module.joinedload is joinedload


def test_wraps_wrapper_of_the_reviewed_loader_is_refused(monkeypatch,reviewed):
    # functools.wraps sets __wrapped__, which inspect.getsource follows: the source would hash as reviewed.
    import functools
    module=_module()
    @functools.wraps(reviewed)
    async def wrapper(self,session,*,entity_id,generation):
        return await reviewed(self,session,entity_id=entity_id,generation=generation)
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',wrapper)
    with pytest.raises(worker.Refused,match='^search_refresh_not_reviewed$'):worker.install_search_refresh()
    assert module.RelationRepository.__dict__['load_search_refresh_for_generation'] is wrapper
    from sqlalchemy.orm import joinedload
    assert module.joinedload is joinedload


def test_wrapper_of_the_installed_loader_is_refused(monkeypatch,patched):
    import functools
    module=_module();installed=module.RelationRepository.__dict__['load_search_refresh_for_generation']
    @functools.wraps(installed)
    async def wrapper(self,session,*,entity_id,generation):return None
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',wrapper)
    with pytest.raises(worker.Refused,match='^search_refresh_not_reviewed$'):worker.install_search_refresh()


def test_failed_second_statement_leaves_no_open_snapshot_on_the_session(tmp_path,patched):
    from sqlalchemy import event,text
    from sqlalchemy.ext.asyncio import async_sessionmaker
    writer=_seed(tmp_path/'failed.db');selects=[]
    async def scenario():
        engine=_engine(tmp_path/'failed.db')
        @event.listens_for(engine.sync_engine,'before_cursor_execute')
        def sent(connection,cursor,statement,*rest):
            if not statement.lstrip().upper().startswith('SELECT entity'):
                if statement.lstrip().upper().startswith('SELECT OBSERVATION'):selects.append(statement)
                if len(selects)==1 and statement.lstrip().upper().startswith('SELECT OBSERVATION'):raise RuntimeError('synthetic failure in the second statement')
        try:
            async with async_sessionmaker(engine,expire_on_commit=False)() as session:
                repository=_module().RelationRepository(project_id=1)
                with pytest.raises(RuntimeError,match='synthetic failure'):
                    await repository.load_search_refresh_for_generation(session,entity_id=1,generation=5)
                writer.execute('UPDATE note_content SET db_version=6');writer.commit()
                # The same session, kept by its caller, sees the generation that has since been published.
                return (await session.execute(text('SELECT db_version FROM note_content'))).scalar_one()
        finally:await engine.dispose()
    try:assert asyncio.run(scenario())==6
    finally:writer.close()


def test_server_form_reports_a_refused_patch_and_does_not_stop(monkeypatch,capsys):
    module=_module()
    async def changed(self,session,*,entity_id,generation):return None
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',changed)
    assert worker.guard_search_refresh() is False
    assert capsys.readouterr().err=='brain server: MEMORY GUARD OFF: search refresh patch refused: search_refresh_not_reviewed\n'
    # Unpatched: the module keeps the loader and the name it was given.
    assert module.RelationRepository.__dict__['load_search_refresh_for_generation'] is changed
    from sqlalchemy.orm import joinedload
    assert module.joinedload is joinedload


def test_server_form_installs_the_reviewed_patch(reviewed,capsys):
    assert worker.guard_search_refresh() is True and capsys.readouterr().err==''
    assert _module().RelationRepository.__dict__['load_search_refresh_for_generation'].replaces is reviewed
