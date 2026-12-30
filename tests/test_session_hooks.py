"""The reminder at the end of a turn: after a change that lasts, once, and never after reading alone."""
import json
import pytest
import brain_hooks


def turn(tmp_path,*tools,prompt='Do it'):
    rows=[{'type':'user','message':{'content':prompt}}]
    for name,given in tools:
        rows+=[{'type':'assistant','message':{'content':[{'type':'tool_use','name':name,'input':given}]}},
               {'type':'user','message':{'content':[{'type':'tool_result','content':'ok'}]}}]
    path=tmp_path/'transcript.jsonl';path.write_text('\n'.join(map(json.dumps,rows)),encoding='utf-8')
    return {'hook_event_name':'Stop','session_id':'s1','transcript_path':str(path)}


@pytest.mark.parametrize('name,given',[
    ('Edit',{'file_path':'a.py'}),('Write',{'file_path':'a.py'}),('NotebookEdit',{}),
    ('mcp__second-brain__brain_update_current',{}),('mcp__github__create_pull_request',{}),('mcp__forge__pull_request_merge',{}),
    ('Bash',{'command':'git add -A && git commit -m "fix: x"'}),('Bash',{'command':'git -C repo push origin main'}),
    ('PowerShell',{'command':'gh pr create --fill'}),('Bash',{'command':'gh -R owner/repo pr create --fill'}),
    ('Bash',{'command':'gh pr --repo=owner/repo merge 4'}),('PowerShell',{'command':'& "C:/Program Files/Git/cmd/git.exe" -C "D:/My repo" push'}),
    ('Bash',{'command':'git revert --no-edit HEAD'}),('Bash',{'command':'git cherry-pick 1234567'}),
    ('Bash',{'command':'git -c user.name="A B" --no-pager commit -m x'}),
    ('Bash',{'command':'gh release edit v1 --latest'}),
])
def test_a_lasting_change_asks_once_without_an_error(tmp_path,name,given):
    data=turn(tmp_path,(name,given));answer=brain_hooks.respond(data)
    # The documented form for feedback that is not an error; the turn goes on once.
    assert set(answer)=={'hookSpecificOutput'} and answer['hookSpecificOutput']['hookEventName']=='Stop'
    assert 'brain_capture' in answer['hookSpecificOutput']['additionalContext'] and 's1' in answer['hookSpecificOutput']['additionalContext']
    assert brain_hooks.respond({**data,'stop_hook_active':True})=={}


@pytest.mark.parametrize('name,given',[
    ('Bash',{'command':'ls -la && git status && git log --oneline'}),('Bash',{'command':'git merge-base main HEAD'}),
    ('Bash',{'command':'git tag --list'}),('Bash',{'command':'git --no-pager log --grep merge'}),('Bash',{'command':'gh pr list --search review'}),
    ('PowerShell',{'command':'gh pr view 3; gh run list'}),
    ('Read',{'file_path':'a.py'}),('WebSearch',{'query':'git push'}),('WebFetch',{'url':'https://example.com'}),
    ('TodoWrite',{'todos':[]}),('Bash',{'command':'git stash push'}),('mcp__forge__pull_request_read',{}),('Bash',None),('Bash',{'command':['git','push']}),
])
def test_reading_and_searching_do_not_ask(tmp_path,name,given):
    assert brain_hooks.respond(turn(tmp_path,(name,given)))=={}


def test_a_saved_milestone_or_an_unreadable_transcript_does_not_ask(tmp_path):
    assert brain_hooks.respond(turn(tmp_path,('Edit',{}),('mcp__second-brain__brain_capture',{})))=={}
    assert brain_hooks.respond({'hook_event_name':'Stop','transcript_path':str(tmp_path/'missing.jsonl')})=={}


def test_only_the_current_turn_counts(tmp_path):
    data=turn(tmp_path,('Edit',{}))
    with open(data['transcript_path'],'a',encoding='utf-8') as out:out.write('\n'+json.dumps({'type':'user','isMeta':True,'message':{'content':[{'type':'text','text':'[Image]'}]}}))
    assert brain_hooks.respond(data)
    with open(data['transcript_path'],'a',encoding='utf-8') as out:out.write('\n'+json.dumps({'type':'user','message':{'content':'Thanks'}}))
    assert brain_hooks.respond(data)=={}
