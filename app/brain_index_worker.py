"""The pinned Basic Memory reindex, with its quadratic vector cleanup replaced by upstream 0.24's joined, atomic one.

Run only as: <python> -I -B <root>/app/brain_index_worker.py reindex -p brain [--full [--search]]
with one line, start, on standard input. Nothing is imported from Basic Memory, and nothing is created, before it.

Exit 2: unsupported arguments. Exit 75: the launcher never sent the start line. Exit 78: this Python environment is
not the reviewed build, named on standard error as "index worker: guard_refused:<reason>"; nothing was indexed.
This file imports no brain_* module: -I removes its own folder from the import path.
"""
import os
import sys

ARGUMENTS=(['reindex','-p','brain'],['reindex','-p','brain','--full'],['reindex','-p','brain','--full','--search'])
REVIEWED_VERSION='0.23.2'
# sha256 of inspect.getsource(SQLiteVecIndex.delete_orphans) in basic-memory 0.23.2.
REVIEWED_SHA256='e4200587c6af4991695b6334d29c63d4fe41bff242c85424b983a3a0d2b60056'
# sha256 of inspect.getsource(RelationRepository.load_search_refresh_for_generation) in basic-memory 0.23.2.
REFRESH_SHA256='a538b086d5b49c7ce1a337f6aa51559f5480a3d55d1410a4bf3edc6e115c6d4a'
# sha256 of inspect.getsource of the two RelationRepository writers in basic-memory 0.23.2.
WRITES_SHA256={'upsert_relation_generation':'ee714339f63c3abe834d3d5925952ffe51a2a797571c1653edce40c3d288501a',
               'apply_resolved_targets':'594a19ffe406b3493e2e362ef106c1ce649e1058a575454108c099f40be0817b'}
GUARD_EXIT=78
UNRELEASED_EXIT=75
RELEASE=b'start\n'
RELEASE_SECONDS=30
REASONS=('linked_worker_script','basic_memory_missing','basic_memory_version_not_reviewed','basic_memory_import_failed',
         'vector_cleanup_missing','vector_cleanup_unreadable','vector_cleanup_not_reviewed',
         'search_refresh_not_reviewed','relation_writes_not_reviewed')
# Global, as in 0.23.2 and 0.24.0: a vector with no chunk row at all belongs to no project.
ORPHANS=('DELETE FROM search_vector_embeddings WHERE rowid IN ('
         'SELECT rowid FROM search_vector_embeddings EXCEPT SELECT id FROM search_vector_chunks)')
# Project-scoped: a vector whose chunk row is stale. 0.23.2 read the vector's hash from inside the subquery, which
# SQLite ran again for every vector, each time over every chunk of the project. This is upstream 0.24.0's join.
STALE=('DELETE FROM search_vector_embeddings WHERE rowid IN ('
       'SELECT chunks.id FROM search_vector_chunks AS chunks '
       'JOIN search_vector_embeddings AS vectors ON vectors.rowid = chunks.id '
       'WHERE chunks.project_id = :project_id AND NOT ('
       "chunks.vector_index = 'sqlite-vec' "
       'AND chunks.embedding_model = :embedding_identity '
       'AND vectors.source_hash = chunks.source_hash '
       "AND chunks.embedding_status = 'ready'))")


class Refused(RuntimeError): pass


# The search-refresh loader this module installed; any other loader, a wrapper of this one included, must pass the
# source check. An attribute would not do: anyone can set it, and functools.wraps copies it.
_installed=None
# The relation writers this module installed, by name, checked by identity for the same reason.
_writes={}


def install():
    """Replace the reviewed method, or raise Refused. Distribution metadata is read before any upstream import."""
    import hashlib
    import inspect
    from importlib import metadata
    try:found=metadata.version('basic-memory')
    except metadata.PackageNotFoundError:raise Refused('basic_memory_missing') from None
    if found!=REVIEWED_VERSION:raise Refused('basic_memory_version_not_reviewed')
    try:
        from sqlalchemy import text
        from basic_memory import db
        from basic_memory.repository import sqlite_vec_index as module
    except ImportError:raise Refused('basic_memory_import_failed') from None
    try:original=module.SQLiteVecIndex.__dict__['delete_orphans']
    except (AttributeError,KeyError):raise Refused('vector_cleanup_missing') from None
    try:source=inspect.getsource(original)
    except (OSError,TypeError):raise Refused('vector_cleanup_unreadable') from None
    if hashlib.sha256(source.encode()).hexdigest()!=REVIEWED_SHA256:raise Refused('vector_cleanup_not_reviewed')
    async def delete_orphans(self,_live_keys):
        # Same signature and scope as 0.23.2. Two statements in one transaction: each DELETE decides and removes
        # under the write lock, so a vector another writer has just refreshed is never removed from an earlier read.
        # The scoped session commits once when it is left and rolls both back on an error; there is no commit here.
        await self.initialize()
        async with db.scoped_session(self._session_maker) as session:
            await self._ensure_loaded(session)
            await session.execute(text(ORPHANS))
            await session.execute(text(STALE),{'project_id':self.scope.project_id,
                                               'embedding_identity':self.scope.embedding_identity})
    module.SQLiteVecIndex.delete_orphans=delete_orphans


def install_search_refresh():
    """Stop the search-refresh loader multiplying a note's observations by its relations, or raise Refused.

    0.23.2, and upstream up to 1.1.0, joins both collections in one statement and buffers every row: a note with 735
    observations and 1,463 relations is 1,075,305 wide rows, gigabytes in whichever process indexes it. The server
    and the index repair call this too; installing twice changes nothing more."""
    global _installed
    import hashlib
    import inspect
    from importlib import metadata
    try:found=metadata.version('basic-memory')
    except metadata.PackageNotFoundError:raise Refused('basic_memory_missing') from None
    if found!=REVIEWED_VERSION:raise Refused('basic_memory_version_not_reviewed')
    try:
        from sqlalchemy import text
        from sqlalchemy.orm import selectinload
        from sqlalchemy.orm.attributes import set_committed_value
        from basic_memory.models import Entity
        from basic_memory.repository import relation_repository as module
    except ImportError:raise Refused('basic_memory_import_failed') from None
    install_relation_writes()
    try:
        original=module.RelationRepository.__dict__['load_search_refresh_for_generation']
        if original is _installed:return
        # getsource follows __wrapped__, so a functools.wraps wrapper would show the reviewed source as its own.
        if inspect.unwrap(original) is not original:raise Refused('search_refresh_not_reviewed')
        source=inspect.getsource(original);joined=module.joinedload
        # The name is rebound for the whole module, so the reviewed loader must be its only user.
        alone=inspect.getsource(module).count('joinedload')==source.count('joinedload')+1
    # unwrap raises ValueError on a cycle of __wrapped__; it is refused like any other unreviewed loader.
    except (AttributeError,KeyError,OSError,TypeError,ValueError):raise Refused('search_refresh_not_reviewed') from None
    if not alone or hashlib.sha256(source.encode()).hexdigest()!=REFRESH_SHA256:raise Refused('search_refresh_not_reviewed')
    def observations_apart(attribute,*rest,**options):
        # Observations come in a second SELECT; relations stay in the statement that fences the generation.
        return (selectinload if attribute is Entity.observations else joined)(attribute,*rest,**options)
    async def load_search_refresh_for_generation(self,session,*,entity_id,generation):
        # The second SELECT must see the generation the first one fenced. The driver opens no transaction for a
        # SELECT, so each would read its own snapshot; a savepoint opens one, and nests inside a caller's.
        await session.execute(text('SAVEPOINT search_refresh_load'))
        try:loaded=await original(self,session,entity_id=entity_id,generation=generation)
        except BaseException:
            # A caller that keeps this session must not go on reading the old snapshot. The failure is what it is told.
            try:await session.execute(text('RELEASE search_refresh_load'))
            except Exception:pass
            raise
        await session.execute(text('RELEASE search_refresh_load'))
        if loaded is not None:
            # The joined statement read observations through ix_observation_entity_id, so in id order; the second
            # SELECT has no ORDER BY. The search writer keeps the first of two equal permalinks, so restore id order.
            set_committed_value(loaded.entity,'observations',sorted(loaded.entity.observations,key=lambda row:row.id))
        return loaded
    load_search_refresh_for_generation.replaces=original
    _installed=load_search_refresh_for_generation
    module.joinedload=observations_apart
    module.RelationRepository.load_search_refresh_for_generation=load_search_refresh_for_generation


class _Uncached:
    """The caller's session, except that each statement sent through execute() skips the compiled-statement cache."""
    __slots__=('_session',)
    def __init__(self,session):self._session=session
    def __getattr__(self,name):return getattr(self._session,name)
    async def execute(self,statement,params=None,*,execution_options=None,**rest):
        options=dict(execution_options or {});options['compiled_cache']=None
        return await self._session.execute(statement,params,execution_options=options,**rest)


def install_relation_writes():
    """Keep the two relation writers' statements out of SQLAlchemy's compiled-statement cache, or raise Refused.

    Both build one statement per batch size, 1 to 250 relations, and the engine keeps every shape it compiles. A daily
    note that grows through the day passes through many sizes: measured about 17 MiB a shape in the server, bounded
    near 1.9 GiB only by the cache's entry count. Compiling these statements each time costs milliseconds a batch.
    The caller checks the package version. Either both writers are replaced or neither is."""
    import hashlib
    import inspect
    try:from basic_memory.repository import relation_repository as module
    except ImportError:raise Refused('basic_memory_import_failed') from None
    pending={}
    for name,reviewed in WRITES_SHA256.items():
        try:
            original=module.RelationRepository.__dict__[name]
            if original is _writes.get(name):continue
            # getsource follows __wrapped__, so a functools.wraps wrapper would show the reviewed source as its own.
            if inspect.unwrap(original) is not original:raise Refused('relation_writes_not_reviewed')
            source=inspect.getsource(original)
        except (AttributeError,KeyError,OSError,TypeError,ValueError):raise Refused('relation_writes_not_reviewed') from None
        if hashlib.sha256(source.encode()).hexdigest()!=reviewed:raise Refused('relation_writes_not_reviewed')
        pending[name]=original
    def uncached(original):
        # Both writers take the session second and use only its execute, scalar, bind and add_all.
        async def write(self,session,*args,**kwargs):return await original(self,_Uncached(session),*args,**kwargs)
        write.__name__=write.__qualname__=original.__name__;write.replaces=original
        return write
    for name,original in pending.items():
        _writes[name]=uncached(original);setattr(module.RelationRepository,name,_writes[name])


def guard_search_refresh():
    """The server's form: install the patch, or say loudly that it is off and go on.

    The patch is a memory guard, not a security control. A server that refused to start would stop every capture;
    one that runs without the patch says so on standard error, and brain_health reports the patch as off. On Windows
    the process memory limit still applies when the supervisor could set it; brain_health reports that too."""
    try:install_search_refresh()
    except Refused as error:
        print('brain server: MEMORY GUARD OFF: search refresh patch refused: '+str(error),file=sys.stderr,flush=True)
        return False
    return True


def released():
    """True once the launcher sends the start line. End of input means the launcher ended first."""
    import threading
    got=[]
    def read():
        try:got.append(sys.stdin.buffer.readline(len(RELEASE)+1))
        except (AttributeError,OSError,ValueError):pass
    reader=threading.Thread(target=read,daemon=True);reader.start();reader.join(RELEASE_SECONDS)
    return got==[RELEASE]


def main():
    if sys.argv[1:] not in ARGUMENTS:
        print('index worker: unsupported arguments',file=sys.stderr,flush=True);return 2
    here=os.path.abspath(__file__)
    if os.path.islink(here) or os.path.isjunction(here):
        print('index worker: guard_refused:linked_worker_script',file=sys.stderr,flush=True);return GUARD_EXIT
    if not released():
        print('index worker: not_released',file=sys.stderr,flush=True)
        os._exit(UNRELEASED_EXIT)  # The reader thread may still hold stdin; interpreter shutdown must not wait on it.
    try:
        install();install_search_refresh()
        try:from basic_memory.cli.main import app
        except ImportError:raise Refused('basic_memory_import_failed') from None
    except Refused as error:
        print('index worker: guard_refused:'+str(error),file=sys.stderr,flush=True);return GUARD_EXIT
    sys.argv[0]='bm'
    return app()


if __name__=='__main__':sys.exit(main())
