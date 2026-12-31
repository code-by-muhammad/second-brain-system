"""One OS-owned local service; indexing everywhere, shared maintenance on one host."""
import json, socket, subprocess, time, traceback
from filelock import FileLock, Timeout
import brain_settings as cfg
import brain_process as processes
import brain_service as service

INDEX_RECONCILE_SECONDS=900
SERVER_SETTLED_SECONDS=900
WIKI_SECONDS=3600


def _bootstrap_admitted():
    """Read/update interruption state under the same nonblocking writer lock."""
    try:
        with FileLock(str(cfg.STATE/'index-bootstrap.lock'),timeout=0):
            path=cfg.STATE/'index-bootstrap-status.json'
            try:
                # A receipt is small. One that is not is unreadable, like one that is not JSON.
                with path.open('rb') as stream:raw=stream.read(65537)
                state=json.loads(raw) if len(raw)<=65536 else {}
            except (OSError,ValueError,RecursionError): state={}
            if not isinstance(state,dict): state={}
            if state.get('status')=='indexing':
                # No bootstrap holds the lock, so the one that wrote this was killed. The index module settles it:
                # a recorded managed drain of that generation is admitted again, an unexplained interruption needs
                # an explicit retry, and while the lifecycle owner cannot yet say which, nothing is decided.
                from brain_index_bootstrap import settle_interrupted
                # The receipt read above is the one settled. It is not read again: a second read that failed
                # would look like a receipt that needs nothing, and the repair would start on an unproved exit.
                settled=settle_interrupted(service.managed_drain_recorded,state)
                return True if settled=='deferred' else False if settled=='needs attention' else None
            return state.get('status') not in ('verified','needs review','needs attention')
    except Timeout:
        # Something holds the writer lock: an earlier bootstrap, or a manual retry. Its exit, and its worker's, is not
        # proved, and the lock can be let go at any moment after this answer. Nothing is started on it, the repair
        # included; a later cycle asks again and settles what that holder left.
        return None


def _start_bootstrap(arguments,log):
    """Start either bootstrap entry form, enrol it, and only then let it begin.

    The child waits for one line on standard input before it takes a lock, writes a receipt or prepares anything.
    If this process dies first the child reads end of input and exits having done nothing."""
    # -B: the entry imports its sibling modules before it reads the start line, and one that is never released must
    # leave the application folder as it found it, compiled files included.
    child=subprocess.Popen([str(cfg.PYTHON),'-B',str(cfg.ROOT/'app/brain_index_bootstrap.py'),*arguments],stdin=subprocess.PIPE,stdout=log,stderr=log,env=cfg.environment(),**cfg.child_options())
    try:
        service.enrol_index_bootstrap(child,arguments)
        try:child.stdin.write(b'start\n');child.stdin.close()
        except OSError:pass  # It ended first; its exit is read on a later cycle like any other.
    except BaseException:
        # Never released: end it and reap it before reporting the failure.
        try:child.stdin.close()
        except (OSError,ValueError):pass
        try:child.wait(timeout=5)
        except (subprocess.TimeoutExpired,OSError):
            try:child.kill();child.wait(timeout=5)
            except (subprocess.TimeoutExpired,OSError):pass
        raise
    return child


def _enrol_child(role,child):
    try:
        service.enrol_supervisor_child(role,child)
    except BaseException:
        child.kill()
        child.wait(timeout=5)
        raise


def _maintenance_due(owned):
    # Unchanged rule: with no pass recorded yet this compares against the monotonic clock itself, so the
    # first pass is due once the computer has been up for fifteen minutes.
    return time.monotonic()-owned.get('_maintenance_finished',0)>900


def _hourly_wiki(owned):
    """Start one bounded compiler run an hour, when the owner scheduled it on this maintainer.

    It is the same command a person runs. The worker holds its own lock, which a stop of the service waits for, and it
    keeps its failures and their waiting times itself, so nothing is read from it here."""
    running=owned.get('_wiki')
    if running is not None and running.poll() is None:return
    owned.pop('_wiki',None)
    # The first run waits ten minutes, so that a service that has just started settles first.
    if time.monotonic()-owned.setdefault('_wiki_started',time.monotonic()-WIKI_SECONDS+600)<WIKI_SECONDS:return
    if not (limit:=cfg.wiki_schedule()):return
    owned['_wiki_started']=time.monotonic()
    try:
        # Only the last run is kept: its result, and its errors when it could not start.
        with (cfg.ROOT/'logs/service-wiki.log').open('wb') as log:
            owned['_wiki']=subprocess.Popen([str(cfg.PYTHON),str(cfg.ROOT/'app/brain_cli.py'),'wiki','run','--limit',str(limit)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,env=cfg.environment(),**cfg.child_options())
    except OSError:pass  # Tried again in an hour; the service itself goes on.


def _server_ended(owned,code):
    """Hold back a server that keeps ending early: no wait after the first time, then 40 s, 80 s, up to 15 minutes.

    One that reaches its memory limit on the same note again would otherwise be started every cycle."""
    # Its life is counted to the last cycle that saw it running, not to the cycle that found it ended: the exit
    # itself is not timed. A server counts as settled only when a cycle saw it running fifteen minutes after its start.
    now=time.monotonic();started=owned.get('_server_started',now);lived=owned.get('_server_alive',started)-started
    owned['_server_failures']=failures=1 if lived>=SERVER_SETTLED_SECONDS else owned.get('_server_failures',0)+1
    wait=0 if failures==1 else min(SERVER_SETTLED_SECONDS,20*2**(failures-1))
    owned['_server_not_before']=now+wait
    # Only a note: a log that cannot be written must not end the supervisor, which would end every child with it.
    try:
        with (cfg.ROOT/'logs/service-supervisor.log').open('a',encoding='utf-8') as log:
            log.write('server ended with exit code %s after %d s; next start in %d s\n'%(code,lived,wait))
    except OSError:pass


def _publish_owned(owned):
    # Publish only this process's live handles, never adopt cached registry PIDs.
    import os
    registry=cfg.STATE/'service-pids.json'
    temp=registry.with_suffix('.tmp')
    pids={'supervisor':os.getpid()}
    for name in ('server','bootstrap','maintenance'):
        child=owned.get(name)
        pids[name]=child.pid if child is not None and child.poll() is None else None
    temp.write_text(json.dumps(pids),encoding='utf-8')
    os.replace(temp,registry)

def main(owned=None):
    # Keep live handles and completion cadence across unexpected-fault retries.
    owned={} if owned is None else owned
    for folder in ('state','logs'): (cfg.ROOT/folder).mkdir(parents=True,exist_ok=True)
    with FileLock(str(cfg.STATE/'supervisor.lock'),timeout=1):
        child=owned.get('server'); bootstrap=owned.get('bootstrap'); maintenance=owned.get('maintenance')
        reconciling=bool(owned.get('_reconciling')) and bootstrap is not None
        while True:
            try:
                # Serialize every spawn against stop/update admission. A held service
                # idles, including under launchd KeepAlive, without relaunching workers.
                with FileLock(str(cfg.STATE/'service-control.lock'),timeout=0):
                    _publish_owned(owned)
                    if not service.supervisor_spawn_allowed():
                        service.write_heartbeat('held')
                    else:
                        # Reap a server that was killed before asking who owns the port.
                        # Otherwise a zombie still holds the socket and the next check
                        # reports several listeners and never starts a replacement.
                        if child is not None and child.poll() is None:owned['_server_alive']=time.monotonic()
                        if child is not None and child.poll() is not None:
                            code=child.poll()
                            owned.pop('server', None)
                            child = None
                            # Recorded before the registry is written: a failed write must not lose the wait.
                            _server_ended(owned,code)
                            _publish_owned(owned)
                        identity=processes.listener_identity()
                        listening=identity is not None
                        if not listening and child is None and time.monotonic()>=owned.get('_server_not_before',0):
                            with (cfg.ROOT/'logs/service-server.log').open('ab') as log:
                                child=subprocess.Popen([str(cfg.PYTHON),str(cfg.ROOT/'app/brain_server.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,env=cfg.environment(),**cfg.child_options())
                                _enrol_child('server',child)
                                owned['server']=child;owned['_server_started']=owned['_server_alive']=time.monotonic()
                                _publish_owned(owned)
                        # A finished maintenance pass is recorded first, so the repair that waited for it can start
                        # in this same cycle.
                        if maintenance is not None and maintenance.poll() is not None:
                            owned['_maintenance_finished']=time.monotonic()
                            owned.pop('maintenance',None)
                            maintenance=None
                            _publish_owned(owned)
                        if bootstrap is not None and bootstrap.poll() is not None:
                            owned['_index_finished']=time.monotonic()
                            owned.pop('bootstrap',None)
                            bootstrap=None;reconciling=owned['_reconciling']=False
                        if listening and bootstrap is None:
                            arguments=None;admitted=_bootstrap_admitted()
                            if admitted:
                                arguments=[]
                            # None: an earlier bootstrap's exit is not yet proved. Nothing is started, the repair
                            # included, until it is.
                            elif admitted is None:pass
                            # The repair and the maintenance pass take turns: each holds the maintenance lock, and
                            # the one that found it taken would only fail. A maintenance pass that is running or due
                            # goes first; the repair follows when it has finished.
                            elif maintenance is None and not _maintenance_due(owned) and time.monotonic()-owned.get('_index_finished',float('-inf'))>=INDEX_RECONCILE_SECONDS:
                                arguments=['--reconcile']
                            if arguments is not None:
                                reconciling=owned['_reconciling']=arguments==['--reconcile']
                                try:
                                    with (cfg.ROOT/'logs/service-bootstrap.log').open('ab') as log:
                                        bootstrap=_start_bootstrap(arguments,log)
                                except OSError:
                                    # A repair that cannot be started waits a whole interval like one that ran, and
                                    # the rest of this cycle, the heartbeat included, goes on. The first index is
                                    # not optional: its launch failure is raised as before.
                                    if not reconciling:raise
                                    reconciling=owned['_reconciling']=False
                                    owned['_index_finished']=time.monotonic()
                                else:
                                    owned['bootstrap']=bootstrap
                                    _publish_owned(owned)
                        if listening and maintenance is None and not reconciling and _maintenance_due(owned):
                            with (cfg.ROOT/'logs/service-upkeep.log').open('ab') as log:
                                # The pass saves its whole result to maintenance-status.json. What it prints is that
                                # same result again, tens of kilobytes on a large vault every fifteen minutes, so
                                # only its error output is kept, and a pass that needs attention writes one short
                                # line there itself. The log has a new name: the old service-maintenance.log is
                                # no longer written, so it can stay as it is without ever being renamed or cut.
                                maintenance=subprocess.Popen([str(cfg.PYTHON),str(cfg.ROOT/'app/brain_maintenance.py')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=log,env=cfg.environment(),**cfg.child_options())
                                _enrol_child('maintenance',maintenance)
                                owned['maintenance']=maintenance
                                _publish_owned(owned)
                        if listening:_hourly_wiki(owned)
                        service.write_heartbeat('ready' if listening else 'starting')
            except Timeout:
                pass
            time.sleep(20)

if __name__=='__main__':
    if __import__('sys').platform=='darwin':
        from brain_mac_registration import entry_environment
        entry_environment(__import__('os').environ.keys())
    processes.validate_environment(entrypoint=True)
    processes.enter_supervisor_job()
    processes.leave_low_priority()
    if __import__('os').name=='nt' and processes.process_memory_limit() is None:
        warning='MEMORY GUARD OFF: the process memory limit could not be applied; the service runs without it'
        # Only a warning, and nothing here stops the start. A log that cannot be written sends it to standard error,
        # which the registered task (pythonw) does not have; brain_health reports the limit as off either way.
        try:
            (cfg.ROOT/'logs').mkdir(parents=True,exist_ok=True)
            with (cfg.ROOT/'logs/service-supervisor.log').open('a',encoding='utf-8') as log:log.write(warning+'\n')
        except OSError:
            try:print('brain supervisor: '+warning,file=__import__('sys').stderr,flush=True)
            except (OSError,ValueError):pass
    owned={}
    while True:
        try: main(owned)
        except Timeout: break
        except Exception:
            with (cfg.ROOT/'logs/service-supervisor.log').open('a',encoding='utf-8') as log: log.write(traceback.format_exc()+'\n')
            time.sleep(10)
