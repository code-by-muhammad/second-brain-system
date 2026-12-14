"""A real index run ended at each stage of one note's update, then the worker's full pass. All data is synthetic.

The memory limit can end an indexing process anywhere, so what a kill leaves behind has to be recoverable. 0.23.2
deletes a note's old search rows and writes its new ones in two transactions, before it commits the note. A kill between
them leaves the note out of search until a later pass indexes it again; the full pass always does."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import pytest
import brain_index_worker as worker
import brain_settings as cfg

# The worker's own patches and command line. One upstream coroutine ends the process when it is called, or, where
# several notes pass through it, when it is called with the word that only the updated note carries.
PROGRAM='''
import importlib,os,sys
sys.path.insert(0,sys.argv[1])
import brain_index_worker as worker
worker.install();worker.install_search_refresh()
if sys.argv[2]:
    module,_,name=sys.argv[2].partition(':');owner,_,method=name.partition('.')
    owner=getattr(importlib.import_module(module),owner);original=getattr(owner,method);word=sys.argv[3]
    async def ended(*arguments,**options):
        if word in repr((arguments,options)):os._exit(9)
        return await original(*arguments,**options)
    setattr(owner,method,ended)
from basic_memory.cli.main import app
sys.argv=['bm',*sys.argv[4:]]
sys.exit(app())
'''
STAGES={'file written, nothing committed':('basic_memory.indexing.batch_indexer:BatchIndexer.index_files',''),
        'old search rows deleted, new ones not written':('basic_memory.repository.search_repository_base:SearchRepositoryBase.bulk_index_items','quaggasecond'),
        'note and search committed, relation refresh not started':('basic_memory.indexing.batch_indexer:BatchIndexer.refresh_indexed_entity_search','')}
# The wiki log's own case: the note is unchanged, the note it cites appears, and the kill comes while the log's search
# rows are being refreshed for the resolved reference. The pending marker is what a later pass works from.
PENDING=('basic_memory.indexing.batch_indexer:RelationResolutionSearchWriter.index_entities','')


def _index(arguments,kill=('','')):
    return subprocess.run([sys.executable,'-B','-c',PROGRAM,str(Path(worker.__file__).parent),*kill,*arguments],
                          env=cfg.environment(),capture_output=True,timeout=300).returncode


def _search(state):
    with sqlite3.connect(state/'memory.db') as connection:
        words={word:connection.execute('SELECT count(*) FROM search_index WHERE search_index MATCH ?',(word,)).fetchone()[0]
               for word in ('zebrafirst','quaggasecond')}
        relations=connection.execute("SELECT title,to_id IS NOT NULL FROM search_index WHERE type='relation'").fetchall()
        pending=connection.execute('SELECT count(*) FROM relation_search_refresh WHERE publication_generation IS NULL').fetchone()[0]
    connection.close()
    return words,relations,pending


def _committed(state):
    connection=sqlite3.connect(state/'memory.db')
    try:return [row[0] for row in connection.execute('SELECT content FROM observation')]
    finally:connection.close()


@pytest.mark.parametrize('stage',STAGES)
def test_note_update_killed_at_any_stage_is_whole_after_the_full_pass(brain,stage):
    vault,state=brain
    (state/'config.json').write_text(json.dumps({'projects':{'brain':str(vault)},'default_project':'brain'}),encoding='utf-8')
    log=vault/'Log.md'
    # The note cites one that does not exist yet, as the wiki log does: a forward reference.
    log.write_text('# Log\n\n- [note] first observation zebrafirst\n- cites [[Later]]\n',encoding='utf-8')
    assert _index(worker.ARGUMENTS[2])==0
    assert _search(state)==({'zebrafirst':2,'quaggasecond':0},[('Log',0)],0)
    log.write_text('# Log\n\n- [note] second observation quaggasecond\n- cites [[Later]]\n',encoding='utf-8')
    (vault/'Later.md').write_text('# Later\n',encoding='utf-8')
    assert _index(['reindex','-p','brain','--search'],STAGES[stage])==9
    # What the kill left: the stage named, not a state that was already whole.
    left=(_committed(state),_search(state)[0])
    assert left=={'file written, nothing committed':(['first observation zebrafirst'],{'zebrafirst':2,'quaggasecond':0}),
                  # 0.23.2 writes the search rows before it commits the note: here the note is still the old one.
                  'old search rows deleted, new ones not written':(['first observation zebrafirst'],{'zebrafirst':0,'quaggasecond':0}),
                  'note and search committed, relation refresh not started':(['second observation quaggasecond'],{'zebrafirst':0,'quaggasecond':2})}[stage]
    assert _index(worker.ARGUMENTS[2])==0
    # The new text is searchable, the old text is gone, and the reference is resolved in the search row too.
    assert _search(state)==({'zebrafirst':0,'quaggasecond':2},[('Log -> Later',1)],0)


@pytest.mark.parametrize('recovery',[['reindex','-p','brain','--search'],worker.ARGUMENTS[2]],ids=['default pass','full pass'])
def test_pending_search_refresh_of_an_unchanged_note_is_finished_by_a_later_pass(brain,recovery):
    vault,state=brain
    (state/'config.json').write_text(json.dumps({'projects':{'brain':str(vault)},'default_project':'brain'}),encoding='utf-8')
    (vault/'Log.md').write_text('# Log\n\n- [note] first observation zebrafirst\n- cites [[Later]]\n',encoding='utf-8')
    assert _index(worker.ARGUMENTS[2])==0
    (vault/'Later.md').write_text('# Later\n',encoding='utf-8')
    assert _index(['reindex','-p','brain','--search'],PENDING)==9
    # The kill left the log's search row unresolved and one refresh marker to say so.
    assert _search(state)==({'zebrafirst':2,'quaggasecond':0},[('Log',0)],1)
    assert _index(recovery)==0
    assert _search(state)==({'zebrafirst':2,'quaggasecond':0},[('Log -> Later',1)],0)
