"""Claude Code hooks. Inject policy and request one end-of-work capture without looping."""
import sys,json,re
from pathlib import Path
POLICY='Second brain is configured as MCP server second-brain. Call brain_context at session start; search then open source notes before recalling prior work. For a query in another language or script include an English search paraphrase. Save meaningful outcomes and decisions through brain_capture with stable event_id, accurate source_reference and evidence_paths. Never capture credentials or assume profile facts. Update only derived memory pages with sources and current SHA256. The local service links captures to daily notes and syncs Git; do not duplicate this log or run a competing sync.'
# What leaves a change behind: an edited file, an updated page, or a commit, push, pull request or release.
# Reading, searching and looking around with a shell do not ask; a command that only quotes "git push" does.
CHANGES={'Edit','Write','MultiEdit','NotebookEdit'}
CHANGING=re.compile(r'brain_update_current$|(create|merge)_pull_request$|pull_request_(create|merge)$')
VALUE=r"""(?:"[^"\n]*"|'[^'\n]*'|[^\s"'])+"""
GIT=rf"""\bgit(?:\.exe)?["']?(?:\s+(?:-[Cc]\s+{VALUE}|-\S+))*\s+(?:commit|merge|push|revert|cherry-pick|am)(?![\w-])"""
REPO=rf'(?:\s+(?:-R|--repo)(?:\s+|=){VALUE})*'
GH=rf"""\bgh(?:\.exe)?["']?{REPO}\s+(?:pr|release|issue){REPO}\s+(?:create|merge|edit|close|comment|review)\b"""
PUBLISHES=re.compile(GIT+'|'+GH)
def lasting(tool):
    name=tool.get('name','');given=tool.get('input')
    if name in CHANGES or CHANGING.search(name):return True
    command=given.get('command') if name in ('Bash','PowerShell') and isinstance(given,dict) else None
    return isinstance(command,str) and bool(PUBLISHES.search(command))
def respond(data):
    event=data.get('hook_event_name')
    if event=='SessionStart':
        return {'hookSpecificOutput':{'hookEventName':'SessionStart','additionalContext':POLICY}}
    if event=='Stop' and not data.get('stop_hook_active'):
        # Avoid an extra model turn for greetings and already-saved work.
        try:
            rows=Path(data['transcript_path']).read_text(encoding='utf-8').splitlines()
            used=[]
            for line in reversed(rows):
                row=json.loads(line); msg=row.get('message',{}); content=msg.get('content',[])
                # Claude Code marks rows that it added itself, such as a picture that was read; they start no turn.
                if row.get('type')=='user' and not row.get('isMeta') and (isinstance(content,str) or any(x.get('type')=='text' for x in content if isinstance(x,dict))): break
                if isinstance(content,list): used.extend(x for x in content if isinstance(x,dict) and x.get('type')=='tool_use')
            if any(x.get('name','').endswith('brain_capture') for x in used) or not any(map(lasting,used)): return {}
        except (OSError,KeyError,ValueError,TypeError,AttributeError):
            return {} # Never block an unrelated session when its transcript cannot be read.
        # additionalContext goes on with the turn like a block does, but is not shown as an error.
        return {'hookSpecificOutput':{'hookEventName':'Stop','additionalContext':'Before finishing: if this turn finished a piece of work or made a decision worth finding later, save one concise milestone using brain_capture and report its receipt. Skip small steps and a milestone that is already saved. Use session '+str(data.get('session_id','unknown'))+' plus a milestone name as stable event_id. If the service is unavailable, finish without looping; report save failure honestly.'}}
    return {}
if __name__=='__main__':
    try: print(json.dumps(respond(json.load(sys.stdin))))
    except Exception: print('{}')
