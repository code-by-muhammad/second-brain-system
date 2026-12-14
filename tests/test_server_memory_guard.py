"""The service memory limit in real child processes, and the wait before a server that keeps ending is started again."""
from pathlib import Path
import subprocess
import sys
import pytest
import brain_process as processes
import brain_settings as cfg
import brain_supervisor as supervisor

LIMIT=256<<20
# Exit code: 10 when this process could not allocate the limit, plus 1 when the child it started could not either.
PROGRAM='''
import subprocess,sys
sys.path.insert(0,sys.argv[1])
import brain_process as processes
if sys.argv[3]=='supervisor':
    processes.PROCESS_MEMORY_LIMIT=int(sys.argv[2]);processes.enter_supervisor_job()
bytearray(8<<20)
try:bytearray(int(sys.argv[2]));refused=0
except MemoryError:refused=10
if sys.argv[3]=='supervisor':refused+=subprocess.run([sys.executable,'-B','-c',sys.argv[4],*sys.argv[1:3],'child']).returncode//10
sys.exit(refused)
'''

def _run(role):
    return subprocess.run([sys.executable,'-B','-c',PROGRAM,str(Path(processes.__file__).parent),str(LIMIT),role,PROGRAM],timeout=120).returncode

@pytest.mark.skipif(sys.platform!='win32',reason='Windows Job Object limit.')
def test_supervisor_job_refuses_memory_past_the_limit_in_itself_and_in_its_children():
    assert _run('child')==0  # Outside the job the same allocation succeeds.
    assert _run('supervisor')==11

class EndObservation(BaseException):
    pass

def test_server_that_keeps_ending_is_started_less_and_less_often(brain,monkeypatch):
    from supervisor_fixture import install,script
    install(monkeypatch,supervisor)
    clock=[0];starts=[]

    class Process:
        def __init__(self,command,**kwargs):
            assert Path(script(command)[0]).name=='brain_server.py'
            self.pid=1001+len(starts);self.returncode=1;starts.append(clock[0])

        def poll(self):
            return self.returncode

    def sleep(seconds):
        clock[0]+=seconds
        if clock[0]>=1200:raise EndObservation

    monkeypatch.setattr(supervisor.processes,'listener_identity',lambda:None)
    monkeypatch.setattr(supervisor.subprocess,'Popen',Process)
    monkeypatch.setattr(supervisor.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(supervisor.time,'sleep',sleep)
    monkeypatch.setattr(cfg,'environment',lambda:{})
    monkeypatch.setattr(cfg,'child_options',lambda:{})
    owned={}
    with pytest.raises(EndObservation):supervisor.main(owned)
    # Sixty cycles. The first restart is immediate; after that the wait doubles from 40 seconds.
    assert starts==[0,20,80,180,360,700]
    log=(cfg.ROOT/'logs/service-supervisor.log').read_text(encoding='utf-8').splitlines()
    assert log[0]=='server ended with exit code 1 after 20 s; next start in 0 s'
    assert log[-1]=='server ended with exit code 1 after 20 s; next start in 640 s' and len(log)==6
    # A server that ran for fifteen minutes before it ended starts the count again.
    owned['_server_started']=clock[0]-supervisor.SERVER_SETTLED_SECONDS
    supervisor._server_ended(owned,1)
    assert owned['_server_failures']==1 and owned['_server_not_before']==clock[0]
