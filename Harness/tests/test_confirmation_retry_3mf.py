"""Temporary filesystem fixtures only. No printer or external process execution."""
import datetime as dt
import json
from pathlib import Path
import time
import zipfile
import pytest
from printlab import core, confirmation, three_mf
from test_workflow import workspace

DEVICE={'state':'online','stale':False,'updated_at':'test','printer':{'ams':[{'id':0,'tray':[{'id':0,'tray_type':'PLA','tray_sub_brands':'PLA Basic'}]}]}}


def test_card_remembers_answers_and_structured_quote_needs_no_magic_phrase(workspace):
    p,jd=workspace
    device_path=core.ROOT/'Library/Devices/H2C/device.json'
    data=core.read_json(device_path);data['user_confirmed']['build_plate_description']='Textured PEI Plate';core.write_json(device_path,data)
    event=confirmation.record('P001','Jtest',{'plate_clear':True,'material_loaded':True},'已經清空裝好','test-session-A')
    card=confirmation.card('P001','Jtest',DEVICE)
    assert card['known_plate_type']=='Textured PEI Plate'
    assert not card['missing']
    assert card['material_slots'][0]['material']=='PLA Basic'
    assert 'physical_extruder' not in card['material_slots'][0]
    event=confirmation.record('P001','Jtest',{'print_authorized':True},'就按這一份下發吧','test-session-B')
    approval=core.approve('P001','Jtest',confirmation_event_id=event['id'])
    assert approval['confirmation_facts']['print_authorized']['quote']=='就按這一份下發吧'
    assert approval['confirmation_facts']['plate_clear']['source']=='test-session-A'
    assert confirmation.card('P001','Jtest',DEVICE)['can_approve']
    assert not (jd/'dispatch.json').exists()


def test_withdrawn_confirmation_is_recorded_without_revoking_task_approval(workspace):
    _,jd=workspace
    event=confirmation.record('P001','Jtest',{'plate_clear':True,'print_authorized':True},'test approval','test')
    core.approve('P001','Jtest',confirmation_event_id=event['id'])
    confirmation.record('P001','Jtest',{'print_authorized':False},'先不要發','later-session')
    assert core.read_json(jd/'job.json')['state']=='approved'
    assert not core.read_json(jd/'approval.json').get('revoked')
    approval=core.approve('P001','Jtest',confirmation_event_id=event['id'])
    fact=approval['confirmation_facts']['print_authorized']
    assert fact['value'] is False and fact['source']=='later-session'
    assert not (jd/'dispatch.json').exists()


def test_stale_plate_fact_is_not_extended_by_new_print_approval(workspace):
    p,jd=workspace
    old=confirmation.record('P001','Jtest',{'plate_clear':True},'plate clear','test')
    path=jd/'Confirmations'/(old['id']+'.json')
    old['recorded_at']=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(minutes=31)).isoformat();core.write_json(path,old)
    event=confirmation.record('P001','Jtest',{'print_authorized':True},'go ahead','test')
    approval=core.approve('P001','Jtest',confirmation_event_id=event['id'])
    assert approval['confirmation_facts']['plate_clear']['fresh'] is False
    assert approval['plate_clear'] is False
    assert confirmation.card('P001','Jtest',DEVICE)['can_approve']


def test_old_revision_attempt_remains_history(workspace):
    p, jd = workspace
    project = core.read_json(p / 'project.json')
    project.update(current_revision='v099', current_job_id='Jtest', status='completed')
    core.write_json(p / 'project.json', project)

    detail = core.detail('P001')
    assert detail['current_attempt'] is None
    assert [job['id'] for job in detail['prints']] == ['Jtest']
    assert confirmation.card('P001', device=DEVICE)['job_id'] is None
    assert confirmation.card('P001', 'Jtest', DEVICE)['job_id'] == 'Jtest'

    project.pop('current_job_id')
    core.write_json(p / 'project.json', project)
    assert core.current_attempt(p) is None
    active = {**core.read_json(jd / 'job.json'), 'id': 'Jactive',
              'revision': 'v099', 'created_at': '2000-01-01T00:00:00Z'}
    core.write_json(p / 'Print/Jactive/job.json', active)
    assert core.current_attempt(p)['id'] == 'Jactive'


def test_new_attempt_is_current_and_dispatched_card_never_reasks(workspace):
    p,jd=workspace
    job=core.read_json(jd/'job.json');job.update(state='printing',created_at='2026-10-25T02:00:00Z');core.write_json(jd/'job.json',job)
    core.write_json(jd/'dispatch.json',{'job_id':'Jtest'})
    old=p/'Print/Jold';core.write_json(old/'job.json',{**job,'id':'Jold','state':'failed','created_at':'2026-10-25T01:00:00Z'})
    card=confirmation.card('P001',device=DEVICE)
    assert card['job_id']=='Jtest' and card['already_dispatched']
    assert not any(m['needs_user'] for m in card['missing'])
    assert core.detail('P001')['current_attempt']['id']=='Jtest'


def test_retry_copies_exact_sliced_bytes_no_approval_and_preserves_old(workspace):
    p,jd=workspace
    job=core.read_json(jd/'job.json')
    job['state']='failed'
    job['mapping'].update(extruder_mapping=[0], routing_verified=True, fts_installed=False)
    core.write_json(jd/'job.json',job)
    core.write_json(jd/'dispatch.json',{'state':'submitted','queue_id':4})
    original={f.name:f.read_bytes() for f in jd.iterdir() if f.is_file()}
    new=core.retry_job('P001','Jtest','Explicit earlier failure; prepare only')
    new_dir=core.job_path('P001',new['id'])
    assert new['state']=='awaiting_approval' and new['retry_of']['job_id']=='Jtest'
    assert new['mapping']=={'use_ams': True, 'ams_mapping': [0]}
    assert (new_dir/new['artifact']).read_bytes()==(jd/job['artifact']).read_bytes()
    assert not (new_dir/'approval.json').exists() and not (new_dir/'dispatch.json').exists()
    assert {f.name:f.read_bytes() for f in jd.iterdir() if f.is_file()}==original


def test_legacy_route_issue_is_removed_from_print_detail_without_rewriting_job(workspace):
    _, jd = workspace
    job = core.read_json(jd / 'job.json')
    job.update(state='awaiting_configuration', trial_only=True,
               configuration_issues=['缺少切片耗材與噴嘴路線資料'])
    job['mapping'].update(nozzle_mapping=[1])
    core.write_json(jd / 'job.json', job)

    attempt = core.detail('P001')['current_attempt']
    assert attempt['state'] == 'awaiting_approval'
    assert not attempt['trial_only'] and not attempt['configuration_issues']
    assert 'nozzle_mapping' not in attempt['mapping']
    assert core.read_json(jd / 'job.json') == job


@pytest.mark.parametrize('state',['dispatch_unknown','printing','preparing','paused','submitted','awaiting_approval'])
def test_retry_rejects_active_or_uncertain_attempt(workspace,state):
    p,jd=workspace;job=core.read_json(jd/'job.json');job['state']=state;core.write_json(jd/'job.json',job)
    with pytest.raises(core.WorkflowError,match='Only an explicitly'):
        core.retry_job('P001','Jtest','must not create')
    assert len(list((p/'Print').glob('*/job.json')))==1


def controlled(path,extra=None,paint=False):
    vertices='<vertex x="0" y="0" z="0"/><vertex x="10" y="0" z="0"/><vertex x="0" y="10" z="0"/><vertex x="0" y="0" z="10"/>'
    triangles=''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"'+(' p1="0"' if paint else '')+'/>' for a,b,c in [(0,2,1),(0,1,3),(0,3,2),(1,2,3)])
    objects=''.join(f'<object id="{i}" type="model"><mesh><vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh></object>' for i in [1,2])
    model=f'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" unit="millimeter"><resources>{objects}</resources><build><item objectid="1"/><item objectid="2" transform="1 0 0 0 1 0 0 0 1 20 0 0"/></build></model>'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('[Content_Types].xml','<Types/>')
        z.writestr('_rels/.rels','<Relationships><Relationship Target="/3D/3dmodel.model"/></Relationships>')
        z.writestr('3D/3dmodel.model',model)
        z.writestr('Metadata/model_settings.config','<config><object id="1"><metadata key="extruder" value="1"/></object><object id="2"><metadata key="extruder" value="2"/></object></config>')
        if extra:z.writestr(*extra)


def test_controlled_3mf_keeps_explicit_two_filament_objects(tmp_path):
    path=tmp_path/'model.3mf';controlled(path)
    result=three_mf.inspect(path,2)
    assert result['mesh_count']==2 and result['object_filament_assignments']=={'1':1,'2':2}
    with pytest.raises(core.WorkflowError,match='valid explicit'):
        three_mf.inspect(path,1)


@pytest.mark.parametrize('extra',[('Metadata/project_settings.config','{"machine_start_gcode":"M104 S999"}'),('Metadata/plate_1.gcode','M104 S999'),('../secret','bad')])
def test_controlled_3mf_rejects_author_process_settings_and_gcode(tmp_path,extra):
    path=tmp_path/'model.3mf';controlled(path,extra)
    with pytest.raises(core.WorkflowError,match='only reviewed'):
        three_mf.inspect(path,2)


def test_controlled_3mf_rejects_unsupported_triangle_painting(tmp_path):
    path=tmp_path/'model.3mf';controlled(path,paint=True)
    with pytest.raises(core.WorkflowError,match='painting'):
        three_mf.inspect(path,2)


def test_reapproval_retains_original_plate_confirmation_time(workspace):
    p,jd=workspace
    old=confirmation.record('P001','Jtest',{'plate_clear':True},'clear','session A')
    original=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(minutes=29)).isoformat()
    old['recorded_at']=original;core.write_json(jd/'Confirmations'/(old['id']+'.json'),old)
    event=confirmation.record('P001','Jtest',{'print_authorized':True},'proceed','session B')
    receipt=core.approve('P001','Jtest',confirmation_event_id=event['id'])
    assert receipt['confirmation_facts']['plate_clear']['recorded_at']==original
    assert receipt['confirmation_event_id']==event['id']
    assert receipt['approved_at']==receipt['recorded_at'] and receipt['approved_at']>original


@pytest.mark.parametrize("infill_error", [None, "marker", "3MF", "G-code", "Slicer returned a failure"])
def test_controlled_3mf_input_is_snapshotted_and_bound_without_author_settings(workspace,monkeypatch,infill_error):
    p,jd=workspace
    model=p/'Exports/v001/model.3mf';controlled(model)
    manifest={'verified':True,'checks':{'watertight':True},
              'source_sha256':{f.relative_to(p).as_posix():core.digest(f) for f in (p/'Design/v001').iterdir()},
              'artifacts':{f'Exports/v001/{f.name}':core.digest(f) for f in [p/'Exports/v001/model.stl',model]}}
    core.write_json(p/'Exports/v001/build.json',manifest)
    machine=p/'machine.json';process=p/'process.json';filament=p/'filament.json';slicer=p/'fake-slicer'
    from printlab import slicer_guard
    core.write_json(machine,{'printer_model':'Bambu Lab X2D',**slicer_guard.official_templates(),'printable_area':[]})
    process_settings = {'sparse_infill_pattern': 'gyroid', 'different_settings_to_system': ['wall_loops']}
    core.write_json(process,process_settings);core.write_json(filament,{'filament_type':['PLA']});slicer.write_text('never executed')
    cfg=core.read_json(core.ROOT/'Runtime/config.json');cfg['slicer_path']=str(slicer);core.write_json(core.ROOT/'Runtime/config.json',cfg)
    caller_report = core.ROOT / 'result.json'
    caller_report.write_text('existing report', encoding='utf-8')
    monkeypatch.chdir(core.ROOT)
    scratch_dirs = []

    class Result:
        returncode = 1 if infill_error == 'Slicer returned a failure' else 0
        stdout = 'synthetic slicer'
        stderr = ''

    def fake_run(command,**kwargs):
        scratch = Path(kwargs['cwd'])
        scratch_dirs.append(scratch)
        (scratch / 'result.json').write_text('{}', encoding='utf-8')
        assert Path(command[-1]).parts[-2:] == ('Input', 'model.3mf')
        assert Path(command[-1]).read_bytes()==model.read_bytes()
        copied_process = Path(command[command.index('--load-settings')+1].split(';')[1])
        differences = core.read_json(copied_process)['different_settings_to_system']
        assert differences == ['wall_loops;sparse_infill_pattern', '', '', '']
        out=Path(command[command.index('--export-3mf')+1])
        with zipfile.ZipFile(jd/'job.gcode.3mf') as old, zipfile.ZipFile(out,'w') as new:
            for name in old.namelist():
                value=old.read(name)
                if name=='Metadata/slice_info.config':
                    value=value.replace(b'<filament id="1" group_id="0"/>',b'<filament id="1" group_id="0" used_g="2"/><filament id="2" group_id="0" used_g="2"/>')
                elif name == 'Metadata/project_settings.config':
                    settings = json.loads(value)
                    for field in ('filament_type', 'filament_map', 'nozzle_temperature_initial_layer', 'nozzle_temperature'):
                        settings[field] = settings[field] * 2
                    settings['different_settings_to_system'] = ['wall_loops', '', '', ''] if infill_error == 'marker' else differences
                    settings['sparse_infill_pattern'] = 'grid' if infill_error == '3MF' else 'gyroid'
                    value = json.dumps(settings).encode()
                elif name == 'Metadata/plate_1.gcode':
                    pattern = 'grid' if infill_error == 'G-code' else 'gyroid'
                    value = f'; CONFIG_BLOCK_START\r\n; sparse_infill_pattern = {pattern}\r\n; CONFIG_BLOCK_END\r\n'.encode() + value
                    value += b'\nM620 S1A\nT1\nM621 S1A\nM109 S220\nG1 X2 E1\n'
                new.writestr(name,value)
        return Result()
    monkeypatch.setattr(core.subprocess,'run',fake_run)
    def slice_controlled():
        try:
            return core.slice_project('P001',str(machine),str(process),[str(filament),str(filament)],mapping={'ams_mapping':[0,1]},bed_type='Textured PEI Plate',input_3mf='Exports/v001/model.3mf')
        finally:
            assert len(scratch_dirs) == 1 and not scratch_dirs[0].exists()
            assert caller_report.read_text(encoding='utf-8') == 'existing report'

    if infill_error is not None:
        with pytest.raises(core.WorkflowError, match=infill_error):
            slice_controlled()
        failed = next(path for path in (p/'Print').glob('J*/job.json') if path.parent != jd)
        assert core.read_json(failed)['state'] == 'slice_failed'
        assert (failed.parent / 'slicing.log').is_file()
        return

    job = slice_controlled()
    assert core.read_json(process) == process_settings
    attempt=core.job_path('P001',job['id'])
    assert (attempt / 'slicing.log').is_file()
    assert job['slice_input']['object_filament_assignments']=={'1':1,'2':2}
    assert job['input_hashes']=={'Input/model.3mf':core.digest(model)}
    core.job_fingerprint(p,attempt,job)
    (attempt/'Input/model.3mf').write_bytes(b'tampered')
    with pytest.raises(core.WorkflowError,match='snapshot changed'):
        core.job_fingerprint(p,attempt,job)


def test_retry_replaces_explicit_current_pointer_but_preserves_old_attempt(workspace):
    p,jd=workspace
    job=core.read_json(jd/'job.json');job['state']='failed';core.write_json(jd/'job.json',job)
    project=core.read_json(p/'project.json');project.update(current_job_id='Jtest',status='failed');core.write_json(p/'project.json',project)
    new=core.retry_job('P001','Jtest','Prepare new exact-byte attempt')
    assert core.read_json(p/'project.json')['current_job_id']==new['id']
    assert core.read_json(p/'project.json')['status']=='awaiting_approval'
    assert core.current_attempt(p)['id']==new['id'] and core.read_json(jd/'job.json')['state']=='failed'


@pytest.mark.parametrize('state',['running','staged_requires_reconciliation'])
def test_other_active_attempt_blocks_preparation(workspace,state):
    p,jd=workspace
    job=core.read_json(jd/'job.json');job['state']='failed';core.write_json(jd/'job.json',job)
    core.write_json(p/'Print/Jactive/job.json',{**job,'id':'Jactive','state':state})
    with pytest.raises(core.WorkflowError,match='Another active'):
        core.retry_job('P001','Jtest','blocked')


def test_controlled_3mf_rejects_material_partition_lost_by_slicer(workspace):
    p,jd=workspace
    with pytest.raises(core.WorkflowError,match='material usage differs'):
        three_mf.validate_slice_output(jd/'job.gcode.3mf',{'object_filament_assignments':{'1':1,'2':2}})


def test_old_message_timestamp_cannot_be_replayed_as_fresh_confirmation(workspace):
    past=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=1)).isoformat()
    event=confirmation.record('P001','Jtest',{'print_authorized':True,'plate_clear':True},'old quote','old thread',confirmed_at=past)
    approval=core.approve('P001','Jtest',confirmation_event_id=event['id'])
    for name in ('plate_clear','print_authorized'):
        fact=approval['confirmation_facts'][name]
        assert fact['recorded_at']==past and fact['fresh'] is False


def test_retry_preserves_target_project_when_other_projects_follow(workspace,monkeypatch):
    p,jd=workspace
    original_project=core.read_json(p/'project.json')
    original_project.update(summary='target summary',latest_session='Sessions/target.md')
    core.write_json(p/'project.json',original_project)
    other=core.ROOT/'Project/P008-other'
    other_data={'id':'P008','name':'other','slug':'other','current_revision':None,'summary':'must not overwrite target'}
    core.write_json(other/'project.json',other_data)
    monkeypatch.setattr(core,'list_projects',lambda:[original_project,other_data])
    old=core.read_json(jd/'job.json');old['state']='failed';core.write_json(jd/'job.json',old)
    new=core.retry_job('P001','Jtest','repeat original after failure')
    actual=core.read_json(p/'project.json')
    for key,value in original_project.items():
        if key not in {'current_job_id','status','updated_at'}:assert actual[key]==value
    assert actual['current_job_id']==new['id']
    assert core.read_json(other/'project.json')==other_data
    assert core.job_fingerprint(p,core.job_path('P001',new['id']),new)
