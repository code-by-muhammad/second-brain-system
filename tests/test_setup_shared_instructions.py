"""The plan finishes a client: block, skill and shared rules files. Synthetic homes only."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import pytest

SOURCE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('shared_install',SOURCE/'install.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)
helpers=installer.setup_helpers()
BLOCK=helpers.BEGIN+'\nold protocol\n'+helpers.END+'\n'


@pytest.fixture
def owner(tmp_path,monkeypatch):
    home=tmp_path/'home';home.mkdir()
    monkeypatch.setattr(helpers,'desktop_busy',lambda:False)
    # 'old protocol' and 'old skill' stand for texts that an earlier release installed.
    monkeypatch.setattr(helpers,'RELEASED',helpers.RELEASED|{helpers.text_digest('old protocol'),helpers.text_digest('old skill')})
    return home,tmp_path/'runtime',tmp_path/'python.exe'


def plan(owner,**options):
    home,root,python=owner
    return helpers.plan(root,python,'new protocol',installer._codex_toml_plan,home=home,skill='new skill\n',**options)


def by_path(result):return {row['path']:row for row in result['files']}


def test_claude_code_gets_connection_block_and_skill(owner):
    home,_,_=owner
    (home/'.claude').mkdir();(home/'.claude/CLAUDE.md').write_bytes(b'# My rules\n')
    files=by_path(plan(owner,selected=['claude-code']))
    assert set(files)=={str(home/'.claude.json'),str(home/'.claude/CLAUDE.md'),str(home/'.claude/skills/second-brain/SKILL.md')}
    block=files[str(home/'.claude/CLAUDE.md')]['after']
    assert block.startswith('# My rules\n') and block.count(helpers.BEGIN)==1 and 'new protocol' in block
    assert files[str(home/'.claude/skills/second-brain/SKILL.md')]['after']=='new skill\n'


def test_refresh_leaves_missing_and_unowned_instruction_files_alone(owner):
    home,root,python=owner
    (home/'.claude').mkdir();(home/'.claude/CLAUDE.md').write_text('# My rules\n')
    (home/'.claude.json').write_text(json.dumps({'mcpServers':{'second-brain':{'command':'old','args':[str(root/'app/brain_client.py')]}}}))
    result=plan(owner,selected=['claude-code'],refresh=True)
    files=by_path(result)
    assert set(files)=={str(home/'.claude.json')}
    assert {row['code'] for row in result['skipped']}=={'missing_owned_block','missing_file'}
    assert (home/'.claude/CLAUDE.md').read_text()=='# My rules\n'


def test_block_in_an_imported_rules_file_is_refreshed_there_once(owner):
    """Claude imports the shared file and Codex links to it: one block, written once."""
    home,_,_=owner
    for folder in ('.agents','.claude','.codex'):(home/folder).mkdir()
    shared=home/'.agents/RULES.md';shared.write_text('# Shared\n\n'+BLOCK)
    (home/'.claude/CLAUDE.md').write_text('@~/.agents/RULES.md\n')
    os.symlink(shared,home/'.codex/AGENTS.md')
    result=plan(owner,selected=['claude-code','codex'])
    files=by_path(result)
    assert str(home/'.claude/CLAUDE.md') not in files and str(home/'.codex/AGENTS.md') not in files
    after=files[str(shared.resolve())]['after']
    assert after.count(helpers.BEGIN)==1 and 'new protocol' in after and 'old protocol' not in after
    assert any(row['reason']=='shared file already planned' for row in result['skipped'])
    helpers.validate_plan(result,owner[1])


def test_inline_import_counts_and_an_import_outside_home_or_in_a_code_block_does_not(owner,tmp_path):
    home,_,_=owner
    for folder in ('.agents','.claude'):(home/folder).mkdir()
    (home/'.agents/RULES.md').write_text(BLOCK)
    outside=tmp_path/'outside.md';outside.write_text('# No block here\n')
    (home/'.claude/CLAUDE.md').write_text('Team rules: @~/.agents/RULES.md\n@'+str(outside)+'\n```\n@~/.agents/OTHER.md\n```\nMail me @example\n')
    (home/'.agents/OTHER.md').write_text(BLOCK)
    files=by_path(plan(owner,selected=['claude-code']))
    assert str(home/'.agents/RULES.md') in files and str(home/'.claude/CLAUDE.md') not in files
    assert outside.read_text()=='# No block here\n'


def test_import_that_climbs_out_of_home_is_never_written(owner,tmp_path):
    home,root,_=owner
    (home/'.claude').mkdir();outside=tmp_path/'outside.md';outside.write_text(BLOCK)
    (home/'.claude/CLAUDE.md').write_text('@../../outside.md\n')
    result=plan(owner,selected=['claude-code'])
    assert all(Path(row['path']).resolve().is_relative_to(home.resolve()) for row in result['files'])
    # Claude already loads that block: it is reported, not refreshed out there and not doubled in here.
    assert any('outside the home folder' in row['reason'] for row in result['skipped'])
    helpers.apply(result,installer.atomic,lambda path,root:None,root)
    assert outside.read_text()==BLOCK and (home/'.claude/CLAUDE.md').read_text()=='@../../outside.md\n'


def test_first_block_goes_once_into_the_file_both_assistants_share(owner):
    """No block anywhere yet: Claude imports the shared file and Codex links to it."""
    home,root,_=owner
    for folder in ('.agents','.claude','.codex'):(home/folder).mkdir()
    shared=home/'.agents/RULES.md';shared.write_text('# Shared\n')
    (home/'.claude/CLAUDE.md').write_text('@~/.agents/RULES.md\n')
    os.symlink(shared,home/'.codex/AGENTS.md')
    result=plan(owner,selected=['claude-code','codex'])
    helpers.apply(result,installer.atomic,lambda path,root:None,root)
    loaded=(home/'.claude/CLAUDE.md').read_text()+shared.read_text()
    assert loaded.count(helpers.BEGIN)==1 and shared.read_text().count(helpers.BEGIN)==1
    assert (home/'.codex/AGENTS.md').is_symlink()


def test_two_loaded_blocks_are_reported_and_left_alone_without_stopping_the_rest(owner):
    home,_,_=owner
    for folder in ('.agents','.claude'):(home/folder).mkdir()
    (home/'.agents/RULES.md').write_text(BLOCK)
    (home/'.claude/CLAUDE.md').write_text('@~/.agents/RULES.md\n'+BLOCK)
    result=plan(owner,selected=['claude-code'])
    assert any('more than one file' in row['reason'] for row in result['skipped'])
    assert str(home/'.claude.json') in by_path(result) and not any(row['path'].endswith(('CLAUDE.md','RULES.md')) for row in result['files'])


def test_link_that_leaves_the_home_folder_is_never_written_and_does_not_stop_the_rest(owner,tmp_path):
    home,_,_=owner
    (home/'.codex').mkdir();outside=tmp_path/'outside.md';outside.write_text('# Elsewhere\n')
    os.symlink(outside,home/'.codex/AGENTS.md')
    result=plan(owner,selected=['codex'])
    assert any('leaves the home folder' in row['reason'] for row in result['skipped'])
    assert [Path(row['path']).name for row in result['files']]==['config.toml','SKILL.md'] and outside.read_text()=='# Elsewhere\n'


def test_one_shared_skill_copy_is_written_once(owner):
    home,_,_=owner
    shared=home/'.agents/skills/second-brain';shared.mkdir(parents=True);(shared/'SKILL.md').write_bytes(b'old skill\n')
    for client in ('.claude','.codex'):
        (home/client/'skills').mkdir(parents=True);os.symlink(shared,home/client/'skills/second-brain')
    result=plan(owner,selected=['claude-code','codex'])
    skills=[row for row in result['files'] if row['path'].endswith('SKILL.md')]
    assert [row['path'] for row in skills]==[str((shared/'SKILL.md').resolve())] and skills[0]['after']=='new skill\n'


@pytest.mark.parametrize('drift_after_planning',[False,True])
def test_clients_only_adds_missing_claude_code_pieces_after_rechecking_installed_app(owner,monkeypatch,capsys,drift_after_planning):
    """An installed device can gain a client later; nothing is redeployed and the service is not touched."""
    home,root,_=owner;root.mkdir();vault=root.parent/'vault';vault.mkdir()
    release=root.parent/'candidate';(release/'app').mkdir(parents=True);(release/'docs').mkdir()
    shutil.copyfile(SOURCE/'docs/AI-PROTOCOL.md',release/'docs/AI-PROTOCOL.md')
    shutil.copyfile(SOURCE/'app/brain_release.py',release/'app/brain_release.py')
    hashes={'app/brain_release.py':hashlib.sha256((release/'app/brain_release.py').read_bytes()).hexdigest()}
    (release/'release-manifest.json').write_text(json.dumps({'version':installer.VERSION,'sha256':hashes}))
    shutil.copytree(release/'app',root/'app')
    monkeypatch.setattr(installer,'REPO',release)
    device={'device_id':'fixture','version':installer.VERSION,'python':sys.executable,'vault':str(vault),
            'role':'capture','release_root':str(release),'timezone':'UTC'}
    (root/'device.json').write_text(json.dumps(device));(root/'state').mkdir()
    monkeypatch.setattr(helpers,'host_context',lambda:None)
    monkeypatch.setattr(helpers,'provision',lambda *args:pytest.fail('Clients-only must not provision'))
    monkeypatch.setattr(installer,'setup_helpers',lambda:helpers)
    monkeypatch.setattr(installer,'_qualified_platform',lambda:None)
    monkeypatch.setattr(installer,'private',lambda *args,**kwargs:None)
    monkeypatch.setattr(installer.Path,'home',classmethod(lambda cls:home))
    monkeypatch.setattr(helpers.Path,'home',classmethod(lambda cls:home))
    monkeypatch.setattr(sys,'argv',['install.py','--root',str(root),'--vault',str(vault),'--configure-clients','--clients-only',
                                    '--client','claude-code','--include-hooks','--reuse-python',sys.executable])
    if drift_after_planning:
        plan_clients=installer.sealed_client_plan
        def drift(*args,**kwargs):
            value=plan_clients(*args,**kwargs)
            (root/'app/drift.py').write_text('# Unexpected payload\n')
            return value
        monkeypatch.setattr(installer,'sealed_client_plan',drift)
        with pytest.raises(ValueError,match='complete release manifest'):installer.main()
        assert not (home/'.claude.json').exists() and not (home/'.claude').exists() and not (root/'bin').exists()
        return
    installer.main()
    receipt=json.loads(capsys.readouterr().out)
    assert receipt['status']=='clients refreshed' and not receipt['client_result']['deferred']
    entry=json.loads((home/'.claude.json').read_text())['mcpServers']['second-brain']
    assert entry==helpers.connection_spec(root,sys.executable)
    hooks=json.loads((home/'.claude/settings.json').read_text())['hooks']
    assert set(hooks)=={'SessionStart','Stop'}
    assert (home/'.claude/CLAUDE.md').read_text().count(helpers.BEGIN)==1
    assert (home/'.claude/skills/second-brain/SKILL.md').read_bytes()==(SOURCE/'skills/second-brain/SKILL.md').read_bytes()
    assert json.loads((root/'device.json').read_text())==device


def test_new_device_uses_the_system_timezone_and_never_a_silent_default(monkeypatch):
    import types
    assert installer.local_timezone('Europe/Berlin')=='Europe/Berlin'
    with pytest.raises(ValueError,match='--timezone'):installer.local_timezone('Mars/Olympus')
    assert installer.device_settings({'timezone':'Europe/Paris'},Path('v'),Path('p'))['timezone']=='Europe/Paris'
    # A device installed before the key existed has been running on the old built-in zone; an update keeps that.
    assert installer.device_settings({'device_id':'old'},Path('v'),Path('p'))['timezone']=='Asia/Karachi'
    monkeypatch.setitem(sys.modules,'tzlocal',types.SimpleNamespace(get_localzone_name=lambda:'Pacific/Auckland'))
    assert installer.device_settings({},Path('v'),Path('p'))['timezone']=='Pacific/Auckland'
    assert installer.device_settings({},Path('v'),Path('p'),timezone='Europe/Berlin')['timezone']=='Europe/Berlin'
    monkeypatch.setitem(sys.modules,'tzlocal',types.SimpleNamespace(get_localzone_name=lambda:'local'))
    with pytest.raises(ValueError,match='--timezone'):installer.device_settings({},Path('v'),Path('p'))
    monkeypatch.setitem(sys.modules,'tzlocal',None)  # The package is absent: refuse, do not guess.
    with pytest.raises(ValueError,match='--timezone'):installer.device_settings({},Path('v'),Path('p'))


def test_updater_shows_why_its_controller_refused(tmp_path,monkeypatch):
    import types
    spec=importlib.util.spec_from_file_location('shared_update',SOURCE/'update.py')
    updater=importlib.util.module_from_spec(spec);spec.loader.exec_module(updater)
    support=updater.installer().setup_helpers()
    refused=types.SimpleNamespace(returncode=1,stdout='',stderr='Traceback (most recent call last):\n  ...\nRegistrationError: Native manager process ownership is unavailable.\n')
    monkeypatch.setattr(support,'isolated_python',lambda python,root:[str(python),'-I'])
    monkeypatch.setattr(support,'run',lambda *args,**kwargs:refused)
    monkeypatch.setattr(updater,'cli_environment',lambda root=None:{})
    with pytest.raises(RuntimeError,match='refused service inspect .exit 1.: RegistrationError: Native manager process ownership is unavailable'):
        updater.controller(tmp_path/'python',tmp_path,tmp_path,'service','inspect')


OWN_SKILL='---\nname: second-brain\ndescription: MANDATORY on this computer.\n---\n\n'+BLOCK+'\n## Our own steps\n\nRun our sync first.\n'


@pytest.mark.parametrize('refresh',[True,False])
@pytest.mark.parametrize('client,folder',[('claude-code','.claude/skills'),('codex','.codex/skills'),('grok','agent-data/workflows')])
def test_text_around_the_block_of_a_skill_is_kept(owner,client,folder,refresh):
    home,_,_=owner
    path=home/folder/'second-brain/SKILL.md';path.parent.mkdir(parents=True);path.write_bytes(OWN_SKILL.encode())
    after=by_path(plan(owner,selected=[client],refresh=refresh))[str(path)]['after']
    assert after==OWN_SKILL.replace('old protocol','new protocol')


@pytest.mark.parametrize('refresh',[True,False])
@pytest.mark.parametrize('change',['old protocol, and always ask me first','    old protocol'])
def test_a_block_the_owner_edited_is_kept_and_reported(owner,refresh,change):
    home,_,_=owner
    edited=BLOCK.replace('old protocol',change)
    rules=home/'.claude/CLAUDE.md';skill=home/'.claude/skills/second-brain/SKILL.md'
    skill.parent.mkdir(parents=True);rules.write_text('# Mine\n\n'+edited);skill.write_text(OWN_SKILL.replace(BLOCK,edited))
    result=plan(owner,selected=['claude-code'],refresh=refresh)
    assert not {str(rules),str(skill)}&set(by_path(result))
    assert {row['path'] for row in result['skipped'] if row['code']=='edited_block'}=={str(rules),str(skill)}


@pytest.mark.parametrize('empty',['','  \n\t\n'])
@pytest.mark.parametrize('refresh',[True,False])
def test_an_empty_block_is_filled_and_a_byte_order_mark_is_kept(owner,refresh,empty):
    home,_,_=owner
    path=home/'.claude/CLAUDE.md';path.parent.mkdir()
    path.write_bytes(b'\xef\xbb\xbf'+('# Mine\n\n'+helpers.BEGIN+'\n'+empty+helpers.END+'\n').encode())
    after=by_path(plan(owner,selected=['claude-code'],refresh=refresh))[str(path)]['after']
    assert after=='\ufeff# Mine\n\n'+helpers.BEGIN+'\nnew protocol\n'+helpers.END+'\n'


def test_windows_line_ends_do_not_make_a_released_block_look_edited(owner):
    home,_,_=owner
    path=home/'.claude/CLAUDE.md';path.parent.mkdir();path.write_bytes(BLOCK.replace('\n','\r\n').encode())
    assert 'new protocol' in by_path(plan(owner,selected=['claude-code'],refresh=True))[str(path)]['after']


def test_a_replaced_skill_keeps_its_line_ends_and_byte_order_mark(owner):
    home,_,_=owner
    path=home/'.claude/skills/second-brain/SKILL.md';path.parent.mkdir(parents=True);path.write_bytes(b'\xef\xbb\xbfold skill\r\n')
    assert by_path(plan(owner,selected=['claude-code'],refresh=True))[str(path)]['after']=='\ufeffnew skill\r\n'


def test_a_skill_without_a_block_is_replaced_only_when_a_release_wrote_it(owner):
    home,_,_=owner
    path=home/'.claude/skills/second-brain/SKILL.md';path.parent.mkdir(parents=True);path.write_bytes(b'old skill\n')
    assert by_path(plan(owner,selected=['claude-code'],refresh=True))[str(path)]['after']=='new skill\n'
    # A block below any other text would be a second set of instructions, for example below an edited skill of v0.2.13.
    for mine in ('my own skill\n',helpers.SKILL_FRONT+'\n# Our brain\n\nThe text of v0.2.13.\n\nMy own line.\n'):
        path.write_text(mine)
        for refresh in (True,False):
            result=plan(owner,selected=['claude-code'],refresh=refresh)
            assert str(path) not in by_path(result)
            assert [row['code'] for row in result['skipped'] if row['path']==str(path)]==['edited_block']


def test_a_file_with_windows_line_ends_keeps_them(owner):
    home,_,_=owner
    path=home/'.claude/CLAUDE.md';path.parent.mkdir();path.write_bytes(('# Mine\n\n'+BLOCK+'More.\n').replace('\n','\r\n').encode())
    after=by_path(plan(owner,selected=['claude-code']))[str(path)]['after']
    assert after==('# Mine\n\n'+BLOCK+'More.\n').replace('old protocol','new protocol').replace('\n','\r\n')


def test_a_first_block_leaves_every_byte_of_the_file_before_it(owner):
    home,_,_=owner
    path=home/'.claude/CLAUDE.md';path.parent.mkdir()
    for mine in ('# Mine\r\n\r\nLast line.  \r\n','# Mine\n\n\n','No line end'):
        path.write_bytes(mine.encode());after=by_path(plan(owner,selected=['claude-code']))[str(path)]['after']
        assert after.startswith(mine) and after.count(helpers.BEGIN)==1
        assert ('\r\n' in mine)==('\r\n' in after) and ('\r\n' not in mine or '\n' not in after.replace('\r\n',''))


def test_every_instruction_text_that_a_release_shipped_is_known():
    """Without this release's own text in the list, the next update would take it for an edit and keep it."""
    current=(SOURCE/'docs/AI-PROTOCOL.md').read_text(encoding='utf-8')
    assert helpers.text_digest(current) in helpers.RELEASED
    previous=current.replace(' Take the project name from project_names in brain_context when it is there. When the milestone replaces an earlier decision, or finishes the next steps of an earlier note, give the paths of those notes in supersedes or closes.','')
    assert previous!=current and helpers.text_digest(previous) in helpers.RELEASED  # v0.2.16 to v0.2.19
    # The updater starts from builds of these two versions as well. They were never tagged, so no tag shows their text.
    builds={row['version'] for row in json.loads((SOURCE/'predecessor-builds.json').read_text())['builds']}
    assert {'0.2.14','0.2.15'}<=builds and 'e9dfc5fb22842e79fd1a3a42ab567375035b4ad6d6c0f46c01c90b66fa7202e6' in helpers.RELEASED


def hook_events(result):
    data=json.loads(next(row for row in result['files'] if row['path'].endswith('settings.json'))['after'])
    return {event for event,entries in data['hooks'].items() if any('brain_hooks.py' in hook['command'] for entry in entries for hook in entry['hooks'])}


def test_a_hook_the_owner_removed_stays_out(owner):
    home,root,_=owner
    assert hook_events(plan(owner,selected=['hooks']))=={'SessionStart','Stop'}
    path=home/'.claude/settings.json';path.parent.mkdir()
    path.write_text(json.dumps({'hooks':{'SessionStart':[{'hooks':[{'type':'command','command':'"old" "'+str(root/'app/brain_hooks.py')+'"'}]}]}}))
    result=plan(owner,selected=['hooks'])
    assert hook_events(result)=={'SessionStart'} and 'Stop' not in json.loads(result['files'][0]['after'])['hooks']
    assert [row['code'] for row in result['skipped']]==['removed_hook'] and 'Stop' in result['skipped'][0]['reason']


@pytest.fixture
def acceptance(owner,tmp_path,monkeypatch,capsys):
    """The lines of the acceptance check for a block, the hooks and the text around the block of the skill."""
    import check_setup
    home,root,_=owner;python=Path(sys.executable);protocol=(SOURCE/'docs/AI-PROTOCOL.md').read_text(encoding='utf-8')
    (root/'state').mkdir(parents=True);(tmp_path/'vault').mkdir();(home/'.claude/skills/second-brain').mkdir(parents=True)
    (root/'device.json').write_text(json.dumps({'version':'0.2.14','role':'capture','python':str(python),'vault':str(tmp_path/'vault')}),encoding='utf-8')
    rules=home/'.claude/CLAUDE.md';skill=home/'.claude/skills/second-brain/SKILL.md';settings=home/'.claude/settings.json'
    monkeypatch.setattr(sys,'argv',['check_setup.py','--root',str(root),'--home',str(home),'--clients','claude-code','--expect-version','0.2.14',
                                    '--release',str(SOURCE),'--no-service'])
    command='"'+python.as_posix()+'" "'+(root/'app/brain_hooks.py').as_posix()+'"'
    def lines(block,events,own='',front=helpers.SKILL_FRONT,kind='command',kinds={},**other):
        text=check_setup.BEGIN+'\n'+block+'\n'+check_setup.END+'\n'
        rules.write_bytes(text.encode());skill.write_bytes((front+text+own).encode())
        settings.write_text(json.dumps({'hooks':{event:[{'hooks':[{'type':kinds.get(event,kind),'command':command}]}] for event in events},**other}))
        check_setup.rows.clear();check_setup.main()
        return {line.split(': ')[0].split(None,1)[1]:line for line in capsys.readouterr().out.splitlines() if ': ' in line and line.split()[0].isupper()}
    return lines,protocol


def test_the_acceptance_check_tells_an_edited_block_from_an_old_one_and_accepts_one_hook(acceptance,monkeypatch):
    import check_setup
    lines,protocol=acceptance
    seen=lines(protocol,('SessionStart','Stop'),'\n## My own rule\n')
    assert seen['Claude Code instructions'].startswith('PASS') and seen['Claude Code hooks'].startswith('PASS')
    assert seen['Claude Code skill'].startswith('PASS') and 'your own text' in seen['Claude Code skill']
    seen=lines(protocol+'\nMy change.',('SessionStart',))
    assert seen['Claude Code instructions'].startswith('WARN') and 'edited on this device' in seen['Claude Code instructions']
    assert seen['Claude Code skill'].startswith('WARN')
    assert seen['Claude Code hooks'].startswith('PASS') and 'reminder at the end of a turn is off' in seen['Claude Code hooks']
    monkeypatch.setitem(check_setup.support(),'RELEASED',{helpers.text_digest('old protocol')})
    seen=lines('old protocol',())
    assert seen['Claude Code skill'].startswith('FAIL') and 'earlier release' in seen['Claude Code skill']
    assert seen['Claude Code instructions'].startswith('FAIL') and 'earlier release' in seen['Claude Code instructions']
    assert seen['Claude Code hooks'].startswith('FAIL') and 'none found' in seen['Claude Code hooks']


def test_the_acceptance_check_does_not_pass_a_setup_that_no_assistant_loads(acceptance):
    lines,protocol=acceptance;both=('SessionStart','Stop')
    seen=lines('',both)
    assert seen['Claude Code instructions'].startswith('FAIL') and seen['Claude Code skill'].startswith('FAIL')
    twice=helpers.BEGIN+'\n'+protocol+'\n'+helpers.END+'\n'
    assert lines(protocol,both,own=twice)['Claude Code skill'].startswith('FAIL')
    for front in ('','---\nname: second-brain\n---\n','---\nname:\ndescription: x\n---\n','---\nname: second-brain\ndescription: [\n---\n',
                  '---\nname: second-brain\ndescription: x\nadded: 2026-02-30\n---\n'):
        assert lines(protocol,both,front=front)['Claude Code skill'].startswith('FAIL')
    assert lines(protocol,both,kind='prompt')['Claude Code hooks'].startswith('FAIL')
    assert lines(protocol,both,kinds={'Stop':'prompt'})['Claude Code hooks'].startswith('FAIL')
    # The owner can want these two; the check says what is missing then.
    assert 'start of a session is off' in lines(protocol,('Stop',))['Claude Code hooks']
    for seen in (lines(protocol,('Stop',)),lines(protocol,both,disableAllHooks=True)):assert seen['Claude Code hooks'].startswith('WARN')
