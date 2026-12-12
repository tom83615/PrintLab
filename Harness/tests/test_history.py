import json

import httpx

from printlab import core, history, supplies


def archive(aid=1, **kw):
    return dict(id=aid, printer_id=1, print_name='模型', status='completed',
                started_at='2026-11-01T00:00:00', **kw)


def test_reprints_are_retained_and_archive_is_not_double_counted():
    a = archive()
    runs = [dict(id=1, archive_id=1, printer_id=1, started_at=a['started_at'], status='failed'),
            dict(id=2, archive_id=1, printer_id=1, started_at='2026-11-02T00:00:00', status='completed')]
    result = history.combine([a], runs, [])
    assert len(result) == 2
    assert {x['status'] for x in result} == {'failed', 'completed'}
    assert result[0]['started_at'].endswith('+00:00')
    assert all(x['physical_review'] == 'not_verified' for x in result)


def test_missing_archive_and_import_only_are_kept():
    a = archive(); a.update(started_at=None, status='archived')
    r = dict(id=2, archive_id=None, printer_id=1, status='failed', started_at='2026-11-01T00:00:00')
    items = history.combine([a], [r], [])
    assert len(items) == 2
    assert sum(x['is_print_event'] for x in items) == 1


def test_link_requires_device_and_exact_identity_not_similar_titles():
    job = dict(id='J20261101-123456-abcdef', printer_id=1, archive_ids={2}, project_id='P001', project_name='作品')
    a = archive(); a['print_name'] = 'checked-uuid-J20261101-123456-abcdef'
    assert history.association(a, [job])['project_id'] == 'P001'
    a['printer_id'] = 2
    assert history.association(a, [job])['project_id'] is None
    a.update(printer_id=1, print_name='作品')
    assert history.association(a, [job])['project_id'] is None
    a['id'] = 2
    assert history.association(a, [job])['project_id'] == 'P001'
    conflict = {**job, 'project_id': 'P002'}
    assert history.association(a, [job, conflict])['project_id'] is None


def test_private_telemetry_and_urls_never_escape():
    a = archive(extra_data={'_print_data': {'raw_data': {'design_id': '123', 'access_code': 'SECRET', 'ipcam': {'rtsp_url': 'SECRET'}}}},
                file_path='/private/SECRET.3mf', makerworld_url='javascript:SECRET')
    row = history.normalize(a, None, [])
    assert 'SECRET' not in json.dumps(row)
    assert row['makerworld_url'] == 'https://makerworld.com.cn/zh/models/123'
    assert row['launch_app'] is None


def test_pagination_and_identity_dedup(monkeypatch):
    monkeypatch.setattr(history, 'PAGE_SIZE', 2)
    class Client:
        def get(self, path):
            return [{'id': 1}, {'id': 2}] if 'offset=0' in path else [{'id': 3}]
    assert len(history.pages(Client(), 'archives', 1)) == 3


def test_openspoolman_history_reads_records_and_keeps_only_same_source_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    config = {'printer_id': None, 'openspoolman_url': 'https://spool.example'}
    monkeypatch.setattr(core, 'config', lambda: config)
    url = 'https://spool.example/print_history'

    def card(record_id, date, preview_path):
        return f'''<div id="print_{record_id}">
            <div class="label-print-value"><span class="label-print-inline">Date:</span>
                <div class="label-print-stacked">Date</div><div>{date}</div></div>
            <div class="label-print-value"><span class="label-print-inline">File:</span>
                <div class="label-print-stacked">File</div><div>Same &amp; <b>model</b></div></div>
            <div class="label-print-value"><span class="label-print-inline">Type:</span>
                <div class="label-print-stacked">Type</div><div>cloud</div></div>
            <img src="{preview_path}"><a href="/private/spool">Assign Spool</a>
        </div>'''

    body = '<div class="print-history">' + ''.join((
        card(6, '2026-12-08 09:30:00', '//other.example/static/prints/6.png'),
        card(7, '2026-12-08 10:30:00', '/static/prints/plate-1.png'),
        card(8, '2026-12-08 11:30:00', '/static/prints/plate-2.png'),
    )) + '</div>'
    calls = []

    def get(source):
        calls.append(source)
        if body is None:
            raise httpx.ConnectError('Connection refused')
        return httpx.Response(200, text=body)

    monkeypatch.setattr(supplies, '_get', get)
    result = history.view()
    assert result['state'] == 'current'
    assert result['provider'] == 'openspoolman'
    assert result['source_url'] == url
    assert result['counts']['prints'] == 3
    assert 'completed' not in result['counts']
    assert [row['record_id'] for row in result['items']] == ['8', '7', '6']
    assert result['items'][0] == {
        'id': 'openspoolman-8', 'record_id': '8', 'name': 'Same & model',
        'created_at': '2026-12-08T11:30:00', 'record_type': 'cloud',
        'status': 'unresolved', 'origin': 'external', 'is_print_event': True,
        'model_preview': {'url': 'https://spool.example/static/prints/plate-2.png'},
    }
    assert result['items'][1]['model_preview']['url'] == 'https://spool.example/static/prints/plate-1.png'
    assert 'model_preview' not in result['items'][2]
    assert history.view() == result
    assert calls == [url]

    body = '<h1>Login</h1>'
    failed = history.view(force=True)
    assert failed['stale'] and failed['state'] == 'unavailable'
    assert failed['items'] == result['items']
    body = None
    assert history.view(force=True)['items'] == result['items']
    config['openspoolman_url'] = 'https://other.example'
    assert history.view(force=True)['items'] == []

    body = '<div class="print-history"></div>'
    empty = history.view(force=True)
    assert empty['state'] == 'current' and empty['counts']['prints'] == 0

    config['printer_id'] = 42
    class Bambuddy:
        def get(self, path):
            assert 'printer_id=42' in path
            return []
        def close(self): pass
    assert history.view(force=True, client_factory=Bambuddy)['printer_id'] == 42
    assert calls[-1] == 'https://other.example/print_history'


def test_archive_photo_is_verified_cached_and_rejects_paths(tmp_path, monkeypatch):
    import io
    from PIL import Image
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    image = io.BytesIO()
    Image.new('RGB', (2, 2), 'red').save(image, format='PNG')
    data = image.getvalue()
    class Http:
        def get(self, path):
            assert path == 'archives/1/photos/photo.png'
            return httpx.Response(200, content=data, request=httpx.Request('GET', 'http://localhost/'))
    class Client:
        http = Http()
    url = history.archive_photo(Client(), {'id': 1, 'photos': ['photo.png']})
    assert (tmp_path / url.removeprefix('/api/documents/')).read_bytes() == data
    class Offline:
        def get(self, path): raise AssertionError('cached image should not be fetched')
    Client.http = Offline()
    assert history.archive_photo(Client(), {'id': 1, 'photos': ['photo.png']}) == url
    assert history.archive_photo(Client(), {'id': 1, 'photos': ['../photo.png']}) is None


def test_model_preview_requires_exact_task_and_uses_requested_plate(tmp_path, monkeypatch):
    import io
    import zipfile
    from PIL import Image
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    pid, jid = 'P001', 'J20261107-110346-b4156a'
    project = tmp_path / 'Project/P001-example'
    core.write_json(project / 'project.json', {'id': pid})
    jd = project / 'Print' / jid
    jd.mkdir(parents=True)
    buf = io.BytesIO()
    Image.new('RGB', (3, 3), 'red').save(buf, format='PNG')
    with zipfile.ZipFile(jd / 'slice.3mf', 'w') as z:
        z.writestr('Metadata/plate_2.png', buf.getvalue())
    job = {'id': jid, 'project_id': pid, 'printer_id': 1, 'archive_ids': set(),
           'artifact': 'slice.3mf', 'plate': 2, 'revision': 'v001'}
    core.write_json(jd / 'job.json', {'id': jid})
    a = archive(); a['print_name'] = jid
    result = history.model_preview(a, [job])
    assert result['job_id'] == jid and result['revision'] == 'v001'
    assert (tmp_path / result['url'].removeprefix('/api/documents/')).read_bytes() == buf.getvalue()
    assert history.model_preview({**a, 'print_name': 'similar name'}, [job]) is None
    assert history.model_preview({**a, 'printer_id': 2}, [job]) is None


def test_cache_survives_network_failure_without_claiming_freshness(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 1})
    class Client:
        def get(self, path):
            if path.startswith('archives'):
                a = archive(); a['status'] = 'printing'
                return [a]
            if path.startswith('print-log'):
                return {'items': []}
            return {'connected': False, 'state': 'FINISH'}
        def close(self): pass
    result = history.view(force=True, client_factory=Client)
    assert result['counts']['prints'] == 1
    assert result['items'][0]['status'] == 'unresolved'
    class Offline(Client):
        def get(self, path): raise httpx.ConnectError('SECRET endpoint')
    failed = history.view(force=True, client_factory=Offline)
    assert failed['stale'] and failed['state'] == 'unavailable'
    assert failed['items'] == result['items']
    assert 'SECRET' not in json.dumps(failed)
    assert core.read_json(tmp_path / 'Runtime/history/latest.json')['state'] == 'current'


def test_live_status_requires_matching_archive_and_fresh_telemetry(tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 1})
    class Client:
        def get(self, path):
            if path.startswith('archives'):
                a = archive(); a['status'] = 'printing'
                return [a]
            if path.startswith('print-log'): return {'items': []}
            return {'connected': True, 'state': 'PAUSE', 'current_archive_id': 1, 'last_ams_update': time.time(), 'progress': 86}
        def close(self): pass
    row = history.view(force=True, client_factory=Client)['items'][0]
    assert row['status'] == 'paused' and row['progress'] == 86


def test_history_api_has_no_write_route(monkeypatch):
    from fastapi.testclient import TestClient
    from printlab.api import app
    monkeypatch.setattr(history, 'view', lambda: {'items': [], 'stale': False})
    client = TestClient(app)
    assert client.get('/api/history').json() == {'items': [], 'stale': False}
    assert client.post('/api/history').status_code == 405


def test_detach_deleted_project_preserves_offline_print_history(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    path = tmp_path / 'Runtime/history/latest.json'
    photo = '/api/documents/Library/References/PrintHistory/photo.png'
    sibling = {'project_id': 'P002', 'origin': 'linked_project', 'is_print_event': True}
    core.write_json(path, {'updated_at': 'original time', 'counts': {'prints': 2}, 'items': [
        {'project_id': 'P001', 'project_name': 'Example', 'origin': 'linked_project',
         'is_print_event': True, 'archive_photo_url': photo},
        {'project_id': 'P001', 'origin': 'linked_project', 'is_print_event': False}, sibling]})
    with core.lock('print-history'):
        history.detach_project('P001')
        history.detach_project('P001')
    result = core.read_json(path)
    assert result['counts'] == {'prints': 2, 'linked': 1, 'external': 1}
    assert result['updated_at'] == 'original time'
    event, archive, other = result['items']
    assert event['project_id'] is None and event['project_name'] is None
    assert event['origin'] == archive['origin'] == 'external'
    assert event['archive_photo_url'] == photo and other == sibling
