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


def test_a_supervisor_log_that_cannot_be_written_still_holds_the_server_back(brain,monkeypatch):
    log=cfg.ROOT/'logs/service-supervisor.log'
    log.parent.mkdir(parents=True,exist_ok=True);log.mkdir()  # A folder where the log should be: every open fails.
    monkeypatch.setattr(supervisor.time,'monotonic',lambda:1000)
    owned={'_server_started':990,'_server_alive':995,'_server_failures':2}
    supervisor._server_ended(owned,1)
    assert owned['_server_failures']==3 and owned['_server_not_before']==1080


def test_memory_guard_reports_a_limit_read_earlier_without_reading_the_job_again(monkeypatch):
    def read():raise AssertionError('the job was read again')
    monkeypatch.setattr(processes,'_supervisor_limit',read)
    assert processes.memory_guard(LIMIT)['process_limit_bytes']==LIMIT
    assert processes.memory_guard('off')['process_limit_bytes']=='off'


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


# A supervisor that has entered its job and waits; it prints the BRAIN variables every child of it inherits.
SUPERVISOR='''
import json,os,sys
sys.path.insert(0,sys.argv[1])
import brain_process as processes
processes.PROCESS_MEMORY_LIMIT=int(sys.argv[2]);processes.enter_supervisor_job()
print(json.dumps({key:value for key,value in os.environ.items() if key.startswith('BRAIN_')}),flush=True)
sys.stdin.read()
'''
REPORT='''
import json,sys
sys.path.insert(0,sys.argv[1])
import brain_process as processes
print(json.dumps(processes.memory_guard()['process_limit_bytes']))
'''

def _reported(environment):
    import json,os
    clean={key:value for key,value in os.environ.items() if not key.startswith('BRAIN_')}
    done=subprocess.run([sys.executable,'-B','-c',REPORT,str(Path(processes.__file__).parent)],env={**clean,**environment},
                        capture_output=True,text=True,timeout=120)
    assert done.returncode==0,done.stderr
    return json.loads(done.stdout)


@pytest.mark.skipif(sys.platform!='win32',reason='Windows Job Object limit.')
def test_a_process_outside_the_limited_job_never_reports_the_limit():
    import json
    supervisor=subprocess.Popen([sys.executable,'-B','-c',SUPERVISOR,str(Path(processes.__file__).parent),str(LIMIT)],
                                stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    try:
        inherited=json.loads(supervisor.stdout.readline())
        assert inherited
        # What a child of that supervisor would inherit, given to a process started outside its job.
        assert _reported(inherited)=='off'
        # A value left over from another environment, and one that is not a number at all.
        assert _reported({'BRAIN_PROCESS_MEMORY_LIMIT':str(4<<30)})=='off'
        assert _reported({'BRAIN_PROCESS_MEMORY_LIMIT':'²'})=='off'
    finally:
        supervisor.stdin.close();supervisor.wait(timeout=60)
    # The supervisor has ended; what it handed out refers to nothing now.
    assert _reported(inherited)=='off'


@pytest.mark.parametrize('value',['²','4294967296','1:2:3','x:y','-1:-1','99999999999999999999:7',''])
def test_memory_guard_never_raises_on_a_malformed_reference(monkeypatch,value):
    monkeypatch.setenv('BRAIN_SUPERVISOR_JOB',value);monkeypatch.setenv('BRAIN_PROCESS_MEMORY_LIMIT',value)
    assert processes.memory_guard()['process_limit_bytes']==('off' if sys.platform=='win32' else 'not available on this platform')


def test_memory_guard_reports_no_limit_on_other_platforms_whatever_the_environment(monkeypatch):
    import os
    monkeypatch.setenv('BRAIN_PROCESS_MEMORY_LIMIT',str(4<<30))
    with monkeypatch.context() as patch:
        patch.setattr(os,'name','posix')
        reported=processes.memory_guard()['process_limit_bytes']
    assert reported=='not available on this platform'


@pytest.mark.skipif(sys.platform!='win32',reason='Windows Job Object limit.')
@pytest.mark.parametrize('log_writable',[True,False])
def test_supervisor_starts_when_the_memory_guard_warning_cannot_be_logged(brain,monkeypatch,capsys,log_writable):
    import runpy
    import filelock
    from supervisor_fixture import install
    install(monkeypatch,supervisor)
    monkeypatch.setattr(processes,'process_memory_limit',lambda *arguments:None)
    log=cfg.ROOT/'logs/service-supervisor.log'
    if not log_writable:log.mkdir()  # A folder where the log should be: opening it to append fails.

    def started(*arguments,**options):raise EndObservation
    monkeypatch.setattr(filelock,'FileLock',started)
    with pytest.raises(EndObservation):runpy.run_path(supervisor.__file__,run_name='__main__')
    line='MEMORY GUARD OFF: the process memory limit could not be applied; the service runs without it'
    if log_writable:
        assert log.read_text(encoding='utf-8')==line+'\n' and capsys.readouterr().err==''
    else:
        assert capsys.readouterr().err=='brain supervisor: '+line+'\n'


def test_memory_guard_reports_the_patch_only_when_the_installed_loader_is_in_place(monkeypatch):
    import brain_index_worker as worker
    from sqlalchemy.orm import joinedload
    from basic_memory.repository import relation_repository as module
    current=module.RelationRepository.__dict__['load_search_refresh_for_generation']
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',getattr(current,'replaces',current))
    monkeypatch.setattr(module,'joinedload',joinedload)
    assert processes.memory_guard()['search_refresh_patch']=='off'
    worker.install_search_refresh()
    assert processes.memory_guard()['search_refresh_patch']=='on'
    async def foreign(self,session,*,entity_id,generation):return None
    foreign.replaces=current
    monkeypatch.setattr(module.RelationRepository,'load_search_refresh_for_generation',foreign)
    assert processes.memory_guard()['search_refresh_patch']=='off'
