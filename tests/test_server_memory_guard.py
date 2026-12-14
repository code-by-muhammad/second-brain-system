"""The service memory limit in real child processes, and the wait before a server that keeps ending is started again."""
from pathlib import Path
import subprocess
import sys
import pytest
import brain_process as processes
import brain_settings as cfg
import brain_supervisor as supervisor

LIMIT=256<<20
# Exit code: 10 when this process could not allocate the limit, 20 more when it could not allocate 60% of it, plus a
# tenth of its child's code. The supervisor keeps its own 60% while the child runs, so 11 means each process has the
# limit to itself: a limit on the job as a whole would refuse the child's 60% and give 13.
PROGRAM='''
import subprocess,sys
sys.path.insert(0,sys.argv[1])
import brain_process as processes
limit=int(sys.argv[2]);refused=0
if sys.argv[3]=='supervisor':
    processes.PROCESS_MEMORY_LIMIT=limit;processes.enter_supervisor_job()
    assert processes.process_memory_limit()==limit
# A child started inside the job is told the limit; one started outside it reports the guard as off.
assert processes.memory_guard()=={'search_refresh_patch':'off','process_limit_bytes':limit if sys.argv[3]=='supervisor' or len(sys.argv)==4 else 'off'}
try:held=bytearray(limit*6//10)
except MemoryError:refused+=20
try:bytearray(limit)
except MemoryError:refused+=10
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
    assert log[0]=='server ended with exit code 1 after 0 s; next start in 0 s'
    assert log[-1]=='server ended with exit code 1 after 0 s; next start in 640 s' and len(log)==6
    # One last seen running 885 seconds after its start, and found ended at 900, has not settled: the count goes on.
    owned['_server_started']=clock[0]-900;owned['_server_alive']=clock[0]-15
    supervisor._server_ended(owned,1)
    assert owned['_server_failures']==7 and owned['_server_not_before']==clock[0]+900
    # One that was running fifteen minutes after its start begins the count again.
    owned['_server_alive']=clock[0]
    supervisor._server_ended(owned,1)
    assert owned['_server_failures']==1 and owned['_server_not_before']==clock[0]


@pytest.mark.skipif(sys.platform!='win32',reason='Windows Job Object limit.')
@pytest.mark.parametrize('refused,outcome',[((0x2100,),'contained without the limit'),((0x2100,0x2000),'refused')])
def test_supervisor_runs_without_the_limit_but_never_without_containment(monkeypatch,refused,outcome):
    import ctypes
    from brain_windows_process import _ExtendedLimit
    calls=[]

    class Api:
        def CreateJobObjectW(self,*arguments):return 7
        def GetCurrentProcess(self):return 9
        def SetInformationJobObject(self,job,kind,value,size):
            flags=ctypes.cast(value,ctypes.POINTER(_ExtendedLimit)).contents.BasicLimitInformation.LimitFlags
            calls.append(flags);return flags not in refused
        def AssignProcessToJobObject(self,job,process):calls.append('assigned');return True
        def CloseHandle(self,job):calls.append('closed')

    monkeypatch.setattr(processes,'_api',Api);monkeypatch.setattr(processes,'_JOB',None)
    if outcome=='refused':
        with pytest.raises(processes.OwnershipError):processes.enter_supervisor_job()
        assert calls==[0x2100,0x2000,'closed'] and processes._JOB is None
    else:
        processes.enter_supervisor_job()
        assert calls==[0x2100,0x2000,'assigned'] and processes._JOB==7
        assert processes.memory_guard()['process_limit_bytes']=='off'
