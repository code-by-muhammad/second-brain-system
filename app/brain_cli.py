"""Common commands on Windows, macOS and Linux."""
import argparse, asyncio, json, os, sys
from contextlib import asynccontextmanager
from pathlib import Path
import brain_settings as cfg

@asynccontextmanager
async def mcp_client():
    import brain_process as processes
    processes.validate_environment()
    if processes.listener_identity() is None:raise processes.OwnershipError('No owned local service is available; no credentials sent.')
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport
    from brain_client import owned_http_client
    token=json.loads((cfg.ROOT/'state/client-access.json').read_text())['token']
    transport=StreamableHttpTransport(f'http://127.0.0.1:{cfg.PORT}/mcp',headers={'Authorization':'Bearer '+token},httpx_client_factory=owned_http_client)
    async with Client(transport,timeout=120) as client:
        async def call(name,args):return (await client.call_tool(name,args)).data
        yield call

async def mcp_call(name,args):
    async with mcp_client() as call:return await call(name,args)

async def measure_search(questions):
    import brain_eval
    rows=brain_eval.load(questions)
    async with mcp_client() as call:return await brain_eval.measure(call,rows)

def main():
    # JSON is a UTF-8 wire response even when a Windows pipe defaults to ANSI.
    # Embedded callers may replace stdout with a text-only stream such as StringIO.
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['health','search','read','wiki','service','index','git','selftest','eval'])
    parser.add_argument('action',nargs='?',default='status'); parser.add_argument('--limit',type=int)
    parser.add_argument('--apply',action='store_true',help='Apply an explicitly reviewed legacy migration.')
    parser.add_argument('--requeue-unverified',action='store_true',help='Keep unverified legacy parts pending instead of claiming completion.')
    parser.add_argument('--full',action='store_true',help='With index retry, force source scan and re-embedding (costs more local CPU).')
    parser.add_argument('--overall-seconds',type=int,default=28800)
    parser.add_argument('--stall-seconds',type=int,default=1800)
    parser.add_argument('--hold-id')
    parser.add_argument('--model',help='wiki configure-model: model name instead of the release default.')
    parser.add_argument('--effort',help='wiki configure-model: reasoning effort instead of the release default.')
    parser.add_argument('--keep-existing',action='store_true',help='wiki configure-model: record only when no assistant is recorded yet.')
    parser.add_argument('--executable',help='Absolute path of the claude or codex program for maintainer wiki configure-model; no model call.')
    parser.add_argument('--snapshot')
    parser.add_argument('--candidate-python')
    parser.add_argument('--restoring',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--since',type=int)
    parser.add_argument('--allow-legacy',action='store_true')
    parser.add_argument('--expected-version')
    parser.add_argument('--head',help='Full reviewed Git commit fingerprint; git review only.')
    parser.add_argument('--tree',help='Full reviewed Git tree fingerprint; git review only.')
    parser.add_argument('--hold-sha256',help='Exact private hold digest reported by git status.')
    parser.add_argument('--wait-seconds',type=int,default=30,help='Service stop admission/exit wait budget, 1–300 seconds; busy writers are preserved.')
    args=parser.parse_args()
    if args.limit is None:
        # The schedule spends the owner's model allowance every hour, so its number is never assumed.
        if (args.command,args.action)==('wiki','schedule'):parser.error('wiki schedule requires --limit: 1 to 8 notes an hour, or 0 for off. wiki status shows the number in use.')
        args.limit=4
    if args.command=='health':
        from brain_service import user_space_blocker
        result=user_space_blocker()
        if result is None:result=asyncio.run(mcp_call('brain_health',{}))
    elif args.command=='search': result=asyncio.run(mcp_call('brain_search',{'query':args.action,'limit':args.limit}))
    elif args.command=='read': result=asyncio.run(mcp_call('brain_read',{'path':args.action}))
    elif args.command=='index':
        if args.action=='status':
            from brain_index import status
            result=status()
        elif args.action=='retry':
            from brain_index_bootstrap import main as retry
            from brain_service import index_launch
            result=retry(overall_seconds=args.overall_seconds,stall_seconds=args.stall_seconds,full=args.full,
                         retry=True,launch=index_launch(manual=True))
        else: parser.error('index action: status, retry')
    elif args.command=='wiki':
        import brain_wiki as wiki
        if args.action=='status': result=wiki.status()
        elif args.action=='run': result=wiki.run(args.limit)
        elif args.action=='prepare': result=wiki.prepare(args.limit)
        elif args.action=='lint': result=wiki.lint()
        elif args.action=='migrate':
            result=wiki.migrate_legacy_receipts(requeue_unverified=args.requeue_unverified,dry_run=not args.apply,hold_id=args.hold_id)
        elif args.action=='relink': result=wiki.rebuild_source_links(hold_id=args.hold_id)
        elif args.action=='retry':
            result=wiki.reset_retries()
        elif args.action=='schedule': result=wiki.schedule(args.limit)
        elif args.action=='configure-model':
            if not args.executable:parser.error('wiki configure-model requires --executable.')
            result=wiki.configure_model(args.executable,args.model,args.effort,args.keep_existing)
        elif args.action=='model':
            # The same reading of the record that a run does, with no program started.
            result={'status':'selected','executable':wiki._model_executable(),'worker':wiki._worker_summary()}
        else: parser.error('wiki action: status, run, prepare, lint, retry, migrate, relink, schedule, configure-model, model')
    elif args.command=='eval':
        from brain_eval import QUESTIONS
        result=asyncio.run(measure_search(QUESTIONS if args.action=='status' else Path(args.action)))
    elif args.command=='selftest':
        from brain_selftest import run
        result=run()
    elif args.command=='git':
        import brain_git
        if args.action=='status': result=brain_git.review()
        elif args.action=='review':
            if not all((args.head,args.tree,args.hold_sha256)):parser.error('git review requires --head, --tree and --hold-sha256 after attended inspection.')
            result=brain_git.review(head=args.head,tree=args.tree,hold_sha256=args.hold_sha256)
        else:parser.error('git action: status, review')
    else:
        import brain_service as service
        if args.action=='install': result=service.install(args.hold_id)
        elif args.action=='start': result=service.start(explicit=True,hold_id=args.hold_id,since=args.since,allow_legacy=args.allow_legacy)
        elif args.action=='stop': result=service.stop(hold_id=args.hold_id,wait_seconds=args.wait_seconds)
        elif args.action=='hold': result=service.begin_transaction(args.hold_id,args.snapshot)
        elif args.action=='finish': result=service.finish_transaction(args.hold_id,args.expected_version,args.allow_legacy)
        elif args.action=='cancel': result=service.cancel_transaction(args.hold_id)
        elif args.action=='recover': result=service.recovery_status()
        elif args.action=='inspect': result=service.inspect()
        elif args.action=='withdraw-first': result=service.withdraw_first_registration(args.hold_id)
        elif args.action=='check-stopped': result=service.check_stopped_user_space(args.hold_id,restoring=args.restoring)
        elif args.action=='plan-registration': result=service.plan_registration(args.candidate_python)
        elif args.action=='definition': result={'definition':service.definition()}
        else: result=service.recovery_status()
    print(json.dumps(result,indent=2,ensure_ascii=False,default=str))
    # The self-test is a verdict: a failed one ends the command unsuccessfully, after its report.
    if args.command=='selftest' and result.get('failed'):sys.exit(1)
    if args.command=='health' and result.get('status')=='blocked':sys.exit(1)
    # The index worker refused this Python environment: a retry cannot change that, so the command says so in its
    # exit status as well. Every other index outcome, a deferral included, is reported in the JSON alone.
    if args.command=='index' and isinstance(result,dict) and result.get('reason')=='index_worker_guard_refused':sys.exit(3)

if __name__=='__main__': main()
