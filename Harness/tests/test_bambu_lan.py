"""Offline and mock tests for H2C LAN Direct (pure stdlib MQTTS 8883 + Implicit FTPS 990).

Zero physical printer actions, zero real credentials, and zero Windows symlinks.
"""
from __future__ import annotations

import copy
import ftplib
import hashlib
import io
import json
from pathlib import Path
import ssl
import struct
import time
import zipfile

import pytest

from printlab import bambu_lan, bambu_lan_transport, bambuddy, cli, core, dispatch_plan, lan_sender, official, prepared, slicer_guard, supplies, workbench, workspace


SYNTHETIC_IP = "198.51.100.77"
SYNTHETIC_ACCESS_CODE = "SYNTHETIC_SECRET_999"
SYNTHETIC_SERIAL = "31B8AP5A9999999"


def _h2c_raw_print(*, state: str = "FINISH", subtask: str = "prior-job", task_id: str = "101", hms: list | None = None) -> dict:
    return {
        "command": "push_status",
        "gcode_state": state,
        "print_error": 0,
        "fail_reason": 0,
        "hms": [] if hms is None else hms,
        "sdcard": True,
        "subtask_name": subtask,
        "task_id": task_id,
        "lan_task_id": "0",
        "gcode_file": "/data/Metadata/plate_1.gcode",
        "mc_percent": 100 if state == "FINISH" else 15,
        "mc_remaining_time": 0 if state == "FINISH" else 42,
        "layer_num": 1 if state == "RUNNING" else 0,
        "total_layer_num": 240,
        "bed_temper": 35.0,
        "bed_target_temper": 0.0,
        "nozzle_temper": 40.0,
        "nozzle_target_temper": 0.0,
        "device": {
            "ctc": {"info": {"temp": 34}},
            "plate": {"cur_id": "P0102"},
            "extruder": {
                "info": [
                    {"id": 0, "temp": 40, "hnow": 0, "htar": 0, "stat": 0},
                    {"id": 1, "temp": 39, "hnow": 1, "htar": 1, "stat": 0},
                ]
            },
            "nozzle": {
                "info": [
                    {"id": 0, "diameter": 0.4, "type": "HS01", "stat": 0, "sn": "20D06A590000001"},
                    {"id": 1, "diameter": 0.4, "type": "HS01", "stat": 1, "sn": "N/A"},
                    {"id": 17, "diameter": 0.4, "type": "HS01", "stat": 0, "sn": "20D06A590000017"},
                    {"id": 18, "diameter": 0.4, "type": "HS01", "stat": 0, "sn": "20D06A590000018"},
                    {"id": 19, "diameter": 0.4, "type": "HS01", "stat": 0, "sn": "20D06A590000019"},
                    {"id": 20, "diameter": 0.4, "type": "HS01", "stat": 0, "sn": "20D06A590000020"},
                ]
            },
        },
        "ams": {
            "ams_exist_bits": "13",
            "tray_exist_bits": "100ff",
            "ams": [
                {
                    "id": "0",
                    "humidity": "5",
                    "temp": "31.2",
                    "dry_time": 0,
                    "tray": [
                        {"id": "0", "tray_type": "PETG", "tray_color": "00AE42FF", "tray_sub_brands": "", "tray_info_idx": "GFG99", "remain": -1, "state": 11},
                        {"id": "1", "tray_type": "PETG", "tray_color": "000000FF", "tray_sub_brands": "", "tray_info_idx": "P3a65f30", "remain": -1, "state": 11, "tag_uid": "SECRET_TAG_UID_1"},
                        {"id": "2", "tray_type": "PLA", "tray_color": "FFFFFFFF", "tray_sub_brands": "PLA Basic", "tray_info_idx": "GFA00", "remain": 80, "state": 11},
                        {"id": "3", "tray_type": "PLA", "tray_color": "FF0000FF", "tray_sub_brands": "", "tray_info_idx": "GFS05", "remain": 60, "state": 11},
                    ],
                },
                {
                    "id": "1",
                    "humidity": "5",
                    "temp": "31.0",
                    "dry_time": 0,
                    "tray": [
                        {"id": "0", "tray_type": "PETG", "tray_color": "FFFFFFFF", "tray_sub_brands": "", "tray_info_idx": "P3a65f30", "remain": -1, "state": 11},
                        {"id": "1", "tray_type": "PETG", "tray_color": "9AD1EAFF", "tray_sub_brands": "", "tray_info_idx": "P3a65f30", "remain": -1, "state": 11},
                        {"id": "2", "tray_type": "PLA", "tray_color": "FFFFFFFF", "tray_sub_brands": "", "tray_info_idx": "Pe6f1e06", "remain": -1, "state": 11},
                        {"id": "3", "tray_type": "PETG", "tray_color": "FDDB00FF", "tray_sub_brands": "", "tray_info_idx": "P3a65f30", "remain": -1, "state": 11},
                    ],
                },
                {
                    "id": "128",
                    "humidity": "3",
                    "temp": "29.1",
                    "dry_time": 0,
                    "tray": [
                        {"id": "0", "tray_type": "PC", "tray_color": "00000000", "tray_sub_brands": "", "tray_info_idx": "Pf5f9f0e", "remain": -1, "state": 11, "tray_uuid": "SECRET_TRAY_UUID"},
                    ],
                },
            ],
        },
        "vir_slot": [
            {"id": "254", "tray_type": "PETG", "tray_color": "00AE42FF", "tray_sub_brands": "", "tray_info_idx": "GFG99", "remain": 0},
            {"id": "255", "tray_type": "TPU", "tray_color": "000000FF", "tray_sub_brands": "", "tray_info_idx": "P3411308", "remain": 0},
        ],
    }


def _h2c_modules() -> list[dict]:
    return [
        {"name": "ota", "product_name": "Bambu Lab H2C", "sn": SYNTHETIC_SERIAL, "sw_ver": "01.02.00.00", "hw_ver": "N/A", "visible": True},
        {"name": "n3f/0", "product_name": "AMS 2 Pro (1)", "sw_ver": "04.00.22.04", "hw_ver": "N3F05", "sn": "SECRET_AMS0", "visible": True},
        {"name": "n3f/1", "product_name": "AMS 2 Pro (2)", "sw_ver": "04.00.22.04", "hw_ver": "N3F05", "sn": "SECRET_AMS1", "visible": True},
        {"name": "n3s/128", "product_name": "AMS HT (1)", "sw_ver": "04.00.21.94", "hw_ver": "N3S05", "sn": "SECRET_AMS128", "visible": True},
    ]


def _make_h2c_3mf(
    dest: Path,
    templates: dict,
    *,
    filament_types: list[str] | None = None,
    filament_map: list[str] | None = None,
    filament_ids: list[str] | None = None,
    is_support: list[str] | None = None,
    bed_type: str = "Textured PEI Plate",
) -> Path:
    types = filament_types or ["PETG"]
    fmap = filament_map or ["1"] * len(types)
    fids = filament_ids or ["GFG99"] * len(types)
    supp = is_support or ["0"] * len(types)
    phys_map = [1, 0]
    temps = ["255" if t == "PETG" else "220" for t in types]
    first_nozzle = phys_map[int(fmap[0]) - 1]
    gcode_lines = [
        "; SYNTHETIC H2C TEST GCODE — NEVER PRINT",
        f"; filament_colour = {';'.join('#00AE42' for _ in types)}",
        f"; filament_map = {','.join(fmap)}",
        "M620 S0A",
        "T0",
        "M621 S0A",
        f"M109 T{first_nozzle} S{temps[0]}",
        "; CHANGE_LAYER",
        "G1 X10 Y10 E1",
    ]
    for i in range(1, len(types)):
        nozzle_i = phys_map[int(fmap[i]) - 1]
        gcode_lines.append(f"M620.17 T{nozzle_i} S{temps[i]} L{i}")
    gcode_bytes = ("\n".join(gcode_lines) + "\n").encode("utf-8")
    gcode_md5 = hashlib.md5(gcode_bytes).hexdigest()
    settings = {
        **templates,
        "printer_model": "Bambu Lab H2C",
        "curr_bed_type": bed_type,
        "nozzle_diameter": ["0.4", "0.4"],
        "nozzle_volume_type": ["Standard", "Standard"],
        "extruder_type": ["Direct Drive", "Direct Drive"],
        "physical_extruder_map": ["1", "0"],
        "filament_map": fmap,
        "filament_type": types,
        "filament_ids": fids,
        "filament_is_support": supp,
        "nozzle_temperature_initial_layer": temps,
        "nozzle_temperature": temps,
    }
    filaments_xml = "".join(
        f'<filament id="{i + 1}" tray_info_idx="{fids[i]}" type="{types[i]}" color="#00AE42" used_g="11.69" group_id="{i}"/>'
        for i in range(len(types))
    )
    nozzles_xml = "".join(f'<nozzle id="{i}" extruder_id="{fmap[i]}"/>' for i in range(len(types)))
    plate_xml = (
        f'<config><plate><metadata key="index" value="1"/><metadata key="prediction" value="3566"/>'
        f'<metadata key="weight" value="{11.69 * len(types):.2f}"/>'
        f'<metadata key="filament_maps" value="{" ".join(fmap)}"/>'
        f"{nozzles_xml}{filaments_xml}</plate></config>"
    )
    plate_json = {
        "bed_type": bambu_lan.BED_TYPE_WIRE_MAP[bed_type],
        "filament_ids": list(range(len(types))),
    }
    with zipfile.ZipFile(dest, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_bytes)
        zf.writestr("Metadata/plate_1.gcode.md5", gcode_md5.upper())
        zf.writestr("Metadata/project_settings.config", json.dumps(settings))
        zf.writestr("Metadata/slice_info.config", plate_xml)
        zf.writestr("Metadata/plate_1.json", json.dumps(plate_json))
    return dest


@pytest.fixture
def h2c_workspace(tmp_path, monkeypatch):
    templates = {key: f"SYNTHETIC_{key}" for key in slicer_guard.FIELDS}
    monkeypatch.setattr(slicer_guard, "official_templates", lambda: templates)
    monkeypatch.setattr(
        bambu_lan.machine_profiles,
        "for_settings",
        lambda settings: {"settings": templates},
    )
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(core, "DEVICE_CARD", tmp_path / core.DEVICE_CARD_PATH)
    core.write_json(
        tmp_path / "Runtime/config.json",
        {
            "printer_id": None,
            "studio_printer_name": "Studio H2C",
            "studio_printer_model": "Bambu Lab H2C",
            "studio_printer_serial": SYNTHETIC_SERIAL,
        },
    )
    core.write_json(
        tmp_path / "Runtime/private/h2c-lan.json",
        {
            "schema_version": 1,
            "model": "Bambu Lab H2C",
            "serial": SYNTHETIC_SERIAL,
            "ip": SYNTHETIC_IP,
            "username": "bblp",
            "access_code": SYNTHETIC_ACCESS_CODE,
            "mqtt_port": 8883,
            "ftps_port": 990,
            "saved_at": "2026-12-14T16:30:00+00:00",
        },
    )
    core.write_json(
        tmp_path / "Library/Devices/H2C/device.json",
        {"user_confirmed": {"model": "Bambu Lab H2C", "build_plate_description": "Textured PEI Plate"}},
    )
    core.new_project("H2C LAN Fixture")
    p = core.project_path("P001")
    (p / "Design/v001").mkdir(parents=True, exist_ok=True)
    (p / "Exports/v001").mkdir(parents=True, exist_ok=True)
    (p / "Preview/v001").mkdir(parents=True, exist_ok=True)
    (p / "Design/v001/model.py").write_text("# synthetic test source\n", encoding="utf-8")
    (p / "Exports/v001/model.stl").write_text("solid synthetic", encoding="utf-8")
    (p / "Preview/v001/cover.png").write_bytes(b"png")
    core.write_json(p / "project.json", {**core.read_json(p / "project.json"), "current_revision": "v001"})

    jd = p / "Print/Jlan1"
    (jd / "Profiles").mkdir(parents=True, exist_ok=True)
    core.write_json(jd / "Profiles/machine.json", {"printer_model": "Bambu Lab H2C"})
    artifact = _make_h2c_3mf(jd / "job.gcode.3mf", templates)
    binding = bambu_lan.public_binding()
    job = {
        "id": "Jlan1",
        "project_id": "P001",
        "revision": "v001",
        "state": "awaiting_approval",
        "plate": 1,
        "printer_id": f"lan:{SYNTHETIC_SERIAL}",
        "printer_provider": "bambu_lan",
        "lan_device_binding": binding,
        "studio_device_binding": None,
        "bambuddy_url": None,
        "sliced_printer_model": "Bambu Lab H2C",
        "sliced_filament_types": ["PETG"],
        "requested_bed_type": "Textured PEI Plate",
        "curr_bed_type": "Textured PEI Plate",
        "trial_only": False,
        "mapping": {"transport": "bambu_lan", "use_ams": True, "ams_mapping": [0], "remote_dir": "/"},
        "source_hashes": core.revision_files(p, "v001"),
        "profile_hashes": {"Profiles/machine.json": core.digest(jd / "Profiles/machine.json")},
        "artifact": "job.gcode.3mf",
        "artifact_sha256": core.digest(artifact),
    }
    core.write_json(jd / "job.json", job)
    return p, jd, templates


def _fake_inspector(jd, job):
    with zipfile.ZipFile(jd / job["artifact"]) as zf:
        settings = json.loads(zf.read("Metadata/project_settings.config"))
    fmap = settings.get("filament_map", ["1"])
    phys = settings.get("physical_extruder_map", ["1", "0"])
    return {
        "ok": True,
        "executed": False,
        "phase": "offline_inspection",
        "inspection": {
            "model": "h2c",
            "nozzleDiameters": [0.4, 0.4],
            "nozzleFlows": ["standard", "standard"],
            "filamentNozzleIndices": [int(phys[int(m) - 1]) for m in fmap],
        },
    }


def _mqtt_publish_frame(topic: str, payload: dict, qos: int = 0, packet_id: int | None = None) -> bytes:
    return bambu_lan_transport.build_publish_packet(
        topic, json.dumps(payload, separators=(",", ":")).encode("utf-8"), qos=qos, packet_id=packet_id
    )


class _ScriptedSocket:
    """In-memory socket simulating chunked TLS/MQTT packet framing."""

    def __init__(self, rx_bytes: bytes = b""):
        self._rx = bytearray(rx_bytes)
        self.tx = bytearray()
        self.closed = False
        self.timeouts: list[float | None] = []

    def settimeout(self, value: float | None) -> None:
        self.timeouts.append(value)

    def sendall(self, data: bytes) -> None:
        if self.closed:
            raise OSError("socket closed")
        self.tx.extend(data)

    def recv(self, size: int) -> bytes:
        if not self._rx:
            return b""
        chunk = bytes(self._rx[:size])
        del self._rx[:size]
        return chunk

    def version(self) -> str:
        return "TLSv1.3"

    def cipher(self) -> tuple[str, str, int]:
        return ("TLS_AES_256_GCM_SHA384", "TLSv1.3", 256)

    def close(self) -> None:
        self.closed = True


class _PassthroughSSLContext:
    def __init__(self):
        self.wrapped = []

    def wrap_socket(self, sock, server_hostname=None):
        self.wrapped.append(server_hostname)
        return sock


# 1. MQTT 3.1.1 protocol and packet framing tests
@pytest.mark.parametrize("length", [0, 127, 128, 16383, 16384, 31743, 65536])
def test_mqtt_remaining_length_roundtrip(length):
    encoded = bambu_lan_transport.encode_remaining_length(length)
    stream = iter(encoded)
    decoded = bambu_lan_transport.decode_remaining_length(lambda: next(stream))
    assert decoded == length


def test_mqtts_large_32kb_payload_and_delta_deep_merge():
    # Pad raw_print over 32 KB (exceeding observed H2C 31,743 bytes packet).
    large_print = _h2c_raw_print()
    large_print["pad"] = "X" * 33000
    delta_print = {"command": "push_status", "mc_percent": 42, "device": {"bed": {"info": {"temp": 70}}}}
    topic = f"device/{SYNTHETIC_SERIAL}/report"
    rx = b"".join([
        b"\x20\x02\x00\x00",  # CONNACK rc=0
        b"\x90\x03\x00\x01\x00",  # SUBACK pid=1 rc=0
        _mqtt_publish_frame(topic, {"print": large_print}),
        _mqtt_publish_frame(topic, {"print": delta_print}),
        _mqtt_publish_frame(topic, {"info": {"command": "get_version", "module": _h2c_modules()}}, qos=1, packet_id=77),
    ])
    sock = _ScriptedSocket(rx)
    # Force tiny reads to exercise multi-chunk recv_exact reassembly.
    orig_recv = sock.recv
    sock.recv = lambda n: orig_recv(min(n, 512))  # type: ignore[method-assign]
    client = bambu_lan_transport.MQTTSClient(
        SYNTHETIC_IP,
        8883,
        "bblp",
        SYNTHETIC_ACCESS_CODE,
        SYNTHETIC_SERIAL,
        ssl_context=_PassthroughSSLContext(),  # type: ignore[arg-type]
        socket_factory=lambda *a, **kw: sock,
    )
    snap = client.fetch_snapshot(timeout=5.0)
    assert snap["max_payload_bytes"] > 32768
    assert snap["raw_print"]["mc_percent"] == 42
    # Small delta did NOT wipe device.nozzle or ams.ams from the full snapshot!
    assert len(snap["raw_print"]["device"]["nozzle"]["info"]) == 6
    assert snap["raw_print"]["device"]["bed"]["info"]["temp"] == 70
    assert len(snap["raw_print"]["ams"]["ams"]) == 3
    # Verify QoS 1 PUBACK was emitted for packet_id=77.
    assert bambu_lan_transport.build_puback_packet(77) in bytes(sock.tx)


def test_mqtts_publish_and_watch_captures_zero_sequence_refusal():
    topic = f"device/{SYNTHETIC_SERIAL}/report"
    refusal_msg = {
        "print": {
            "command": "project_file",
            "sequence_id": "0",
            "err_code": 0x05024007,
            "result": "fail",
            "reason": "command verification failed",
        }
    }
    rx = b"".join([
        b"\x20\x02\x00\x00",  # CONNACK rc=0
        b"\x90\x03\x00\x01\x00",  # SUBACK pid=1 rc=0
        b"\x40\x02\x00\x02",  # PUBACK pid=2 for QoS 1 publish
        _mqtt_publish_frame(topic, refusal_msg),
    ])
    sock = _ScriptedSocket(rx)
    client = bambu_lan_transport.MQTTSClient(
        SYNTHETIC_IP,
        8883,
        "bblp",
        SYNTHETIC_ACCESS_CODE,
        SYNTHETIC_SERIAL,
        ssl_context=_PassthroughSSLContext(),  # type: ignore[arg-type]
        socket_factory=lambda *a, **kw: sock,
    )
    watch = client.publish_and_watch(
        {"print": {"command": "project_file", "sequence_id": "200"}},
        sequence_id="200",
        expected_subtask_names=("Jlan1.gcode",),
        expected_task_id="123",
        watch_timeout=2.0,
    )
    assert watch["verdict"] == "rejected"
    assert watch["firmware_rejection"]["is_authorization_refusal"] is True
    assert watch["firmware_rejection"]["err_code_hex"] == "0x05024007"


def test_mqtts_qos1_timeout_closes_socket_and_redacts_secrets():
    class _TimeoutOnPuback(_ScriptedSocket):
        def recv(self, size: int) -> bytes:
            # First two reads serve CONNACK and SUBACK, then simulate timeout during PUBACK wait.
            if self._rx:
                return super().recv(size)
            raise TimeoutError(f"timed out talking to {SYNTHETIC_IP} with {SYNTHETIC_ACCESS_CODE}")

    rx = b"\x20\x02\x00\x00\x90\x03\x00\x01\x00"
    sock = _TimeoutOnPuback(rx)
    client = bambu_lan_transport.MQTTSClient(
        SYNTHETIC_IP,
        8883,
        "bblp",
        SYNTHETIC_ACCESS_CODE,
        SYNTHETIC_SERIAL,
        ssl_context=_PassthroughSSLContext(),  # type: ignore[arg-type]
        socket_factory=lambda *a, **kw: sock,
    )
    client.connect()
    client.subscribe_report()
    with pytest.raises(bambu_lan_transport.LanTransportError) as exc_info:
        client.publish_json(f"device/{SYNTHETIC_SERIAL}/request", {"print": {"command": "project_file"}}, qos=1, ack_timeout=0.5)
    assert sock.closed is True
    assert SYNTHETIC_IP not in str(exc_info.value)
    assert SYNTHETIC_ACCESS_CODE not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)


# 2. Implicit FTPS 990 mock tests
def test_implicit_ftps_immediate_tls_session_reuse_and_unwrap_tolerance(tmp_path, monkeypatch):
    events: list[str] = []
    session_token = object()

    class _FakeControlSock:
        def __init__(self):
            self.session = session_token
            self.family = 2
            self.lines = [b"220 (vsFTPd 3.0.5)\r\n"]

        def makefile(self, *a, **kw):
            return io.StringIO("220 (vsFTPd 3.0.5)\r\n230 Login successful.\r\n200 PBSZ=0\r\n200 PROT now Private.\r\n200 TYPE I\r\n226 Transfer complete.\r\n213 9\r\n221 Goodbye.\r\n")

        def sendall(self, data):
            events.append(data.decode("utf-8", errors="replace").strip())

        def version(self):
            return "TLSv1.2"

        def cipher(self):
            return ("ECDHE-RSA-AES256-GCM-SHA384", "TLSv1.2", 256)

        def close(self):
            pass

    class _FakeDataSock:
        def __init__(self):
            self.sent = bytearray()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.close()

        def sendall(self, data):
            self.sent.extend(data)

        def unwrap(self):
            raise ssl.SSLError("EOF occurred in violation of protocol")

        def close(self):
            events.append("data_closed")

    data_sock = _FakeDataSock()
    ctrl_sock = _FakeControlSock()

    class _FakeSSLContext:
        def wrap_socket(self, sock, server_hostname=None, session=None):
            if sock is ctrl_sock:
                events.append(f"wrap_ctrl:{server_hostname}")
                return ctrl_sock
            assert session is session_token
            events.append(f"wrap_data_reused_session:{server_hostname}")
            return data_sock

    monkeypatch.setattr(bambu_lan_transport.socket, "create_connection", lambda *a, **kw: ctrl_sock)
    monkeypatch.setattr(ftplib.FTP, "ntransfercmd", lambda self, cmd, rest=None: (data_sock, None))

    ftps = bambu_lan_transport.ImplicitFTPSClient(
        SYNTHETIC_IP, 990, "bblp", SYNTHETIC_ACCESS_CODE, ssl_context=_FakeSSLContext()  # type: ignore[arg-type]
    )
    ftps.open()
    assert f"wrap_ctrl:{SYNTHETIC_IP}" in events

    sample = tmp_path / "Jtest.gcode.3mf"
    sample.write_bytes(b"123456789")
    nlst_calls = [0]

    def fake_list_dir(remote_dir="/"):
        nlst_calls[0] += 1
        return [] if nlst_calls[0] == 1 else ["Jtest.gcode.3mf"]

    monkeypatch.setattr(ftps, "list_dir", fake_list_dir)
    monkeypatch.setattr(ftps, "voidcmd", lambda cmd: "200 ok")
    monkeypatch.setattr(ftps, "voidresp", lambda: "226 Transfer complete.")
    monkeypatch.setattr(ftps, "size", lambda path: 9)

    res = ftps.upload_file(sample, "/Jtest.gcode.3mf", expected_sha256=hashlib.sha256(b"123456789").hexdigest())
    assert res["bytes_sent"] == 9
    assert f"wrap_data_reused_session:{SYNTHETIC_IP}" in events
    assert "data_closed" in events
    ftps.close()


def test_implicit_ftps_refuses_overwrite_and_rejects_bad_paths(tmp_path, monkeypatch):
    with pytest.raises(bambu_lan_transport.LanTransportError):
        bambu_lan_transport.normalize_remote_path("/ipcam", "foo.gcode.3mf")
    with pytest.raises(bambu_lan_transport.LanTransportError):
        bambu_lan_transport.normalize_remote_path("/", "../escape.gcode.3mf")
    assert bambu_lan_transport.normalize_remote_path("/cache", "ok.gcode.3mf") == "/cache/ok.gcode.3mf"

    sample = tmp_path / "dup.gcode.3mf"
    sample.write_bytes(b"abc")
    ftps = bambu_lan_transport.ImplicitFTPSClient(SYNTHETIC_IP, 990, "bblp", SYNTHETIC_ACCESS_CODE)
    monkeypatch.setattr(ftps, "list_dir", lambda d="/": ["DUP.gcode.3mf"])
    with pytest.raises(bambu_lan_transport.LanTransportError, match="Refusing to overwrite"):
        ftps.upload_file(sample, "/dup.gcode.3mf")


# 3. H2C telemetry normalization, dual nozzles, AMS/AMS HT/vir_slot, and non-RFID tolerance
def test_h2c_telemetry_normalization_and_slot_mappings(h2c_workspace):
    _, jd, templates = h2c_workspace
    binding = bambu_lan.public_binding()
    assert binding is not None
    status = bambu_lan.normalize_status(
        {"raw_print": _h2c_raw_print(), "info_modules": _h2c_modules(), "received_at": time.time()},
        binding,
    )
    # 2 active nozzles (<16), 4 rack nozzles (>=16); serials stripped from both.
    assert [n["id"] for n in status["nozzles"]] == [0, 1]
    assert [n["id"] for n in status["rack_nozzles"]] == [17, 18, 19, 20]
    assert "sn" not in json.dumps(status["nozzles"]) and "sn" not in json.dumps(status["rack_nozzles"])
    # AMS 0/1 (slots 0..7), AMS HT 128 (bit 16 of 0x100ff -> exists=True), external 254/255.
    assert status["trays_by_slot"][128]["tray_type"] == "PC"
    assert status["trays_by_slot"][128]["exists"] is True
    assert status["trays_by_slot"][254]["tray_type"] == "PETG"
    assert status["trays_by_slot"][255]["tray_type"] == "TPU"
    assert "SECRET_TAG_UID_1" not in json.dumps(status)
    assert "SECRET_TRAY_UUID" not in json.dumps(status)

    # AMS HT 128 mapping -> ams_mapping=[128], ams_mapping2=[{"ams_id": 128, "slot_id": 0}]
    ht_3mf = _make_h2c_3mf(jd / "ht.gcode.3mf", templates, filament_types=["PC"], filament_map=["2"], filament_ids=["GFC00"])
    ht_job = {
        **core.read_json(jd / "job.json"),
        "artifact": "ht.gcode.3mf",
        "artifact_sha256": core.digest(ht_3mf),
        "mapping": {"transport": "bambu_lan", "use_ams": True, "ams_mapping": [128], "remote_dir": "/cache"},
    }
    ht_pkg = bambu_lan.inspect_package(jd, ht_job, inspector=_fake_inspector)
    cmd_ht = bambu_lan.build_project_file_command(
        jd, ht_job, package_info=ht_pkg, submission_id="1234", sequence_id="200", remote_filename="Jlan1.gcode.3mf", remote_dir="/cache"
    )
    assert cmd_ht["print"]["url"] == "ftp:///cache/Jlan1.gcode.3mf"
    assert cmd_ht["print"]["ams_mapping"] == [128]
    assert cmd_ht["print"]["ams_mapping2"] == [{"ams_id": 128, "slot_id": 0}]
    bambu_lan.validate_live_ready(status, jd, ht_job, ht_pkg)

    # External 254 (nozzle 1) & 255 (nozzle 0) -> flat -1, ams_mapping2 {254/255, 0}; wrong nozzle rejected.
    dual_3mf = _make_h2c_3mf(
        jd / "dual.gcode.3mf", templates, filament_types=["PETG", "TPU"], filament_map=["1", "2"], filament_ids=["GFG99", "GFU01"]
    )
    dual_job = {
        **core.read_json(jd / "job.json"),
        "artifact": "dual.gcode.3mf",
        "artifact_sha256": core.digest(dual_3mf),
        "mapping": {"transport": "bambu_lan", "use_ams": False, "ams_mapping": [254, 255]},
    }
    dual_pkg = bambu_lan.inspect_package(jd, dual_job, inspector=_fake_inspector)
    cmd_dual = bambu_lan.build_project_file_command(
        jd, dual_job, package_info=dual_pkg, submission_id="5678", sequence_id="200", remote_filename="Jlan1.gcode.3mf"
    )
    assert cmd_dual["print"]["ams_mapping"] == [-1, -1]
    assert cmd_dual["print"]["ams_mapping2"] == [{"ams_id": 254, "slot_id": 0}, {"ams_id": 255, "slot_id": 0}]
    assert cmd_dual["print"]["nozzle_offset_cali"] == 2
    bambu_lan.validate_live_ready(status, jd, dual_job, dual_pkg)

    wrong_ext = copy.deepcopy(dual_job)
    wrong_ext["mapping"]["ams_mapping"] = [255, 254]
    with pytest.raises(core.WorkflowError, match="does not feed physical nozzle"):
        bambu_lan.build_ams_mappings(wrong_ext, dual_pkg)

    # Non-RFID PETG with empty tray_sub_brands and remain=-1 passes when material matches, blocks on wrong type/support.
    job_non_rfid = core.read_json(jd / "job.json")
    pkg_non_rfid = bambu_lan.inspect_package(jd, job_non_rfid, inspector=_fake_inspector)
    bambu_lan.validate_live_ready(status, jd, job_non_rfid, pkg_non_rfid)

    bad_type = copy.deepcopy(job_non_rfid)
    bad_type["mapping"]["ams_mapping"] = [2]  # Slot 2 is PLA vs PETG slice
    with pytest.raises(core.WorkflowError, match="differs from sliced filament"):
        bambu_lan.validate_live_ready(status, jd, bad_type, pkg_non_rfid)

    # GFS05 support spool in slot 3 must not satisfy non-support PLA slice.
    pla_3mf = _make_h2c_3mf(jd / "pla.gcode.3mf", templates, filament_types=["PLA"], filament_map=["1"], filament_ids=["GFA00"])
    pla_job = {
        **job_non_rfid,
        "artifact": "pla.gcode.3mf",
        "artifact_sha256": core.digest(pla_3mf),
        "mapping": {"transport": "bambu_lan", "use_ams": True, "ams_mapping": [3]},
    }
    pla_pkg = bambu_lan.inspect_package(jd, pla_job, inspector=_fake_inspector)
    with pytest.raises(core.WorkflowError, match="support-material"):
        bambu_lan.validate_live_ready(status, jd, pla_job, pla_pkg)


# 4. Secret hygiene & redaction
def test_secret_hygiene_across_cli_errors_and_persisted_files(h2c_workspace, capsys, monkeypatch):
    _, jd, _ = h2c_workspace

    class _ErrorMqtt:
        def __init__(self, *a, **kw):
            pass

        def fetch_snapshot(self, *a, **kw):
            raise bambu_lan_transport.LanTransportError(
                bambu_lan_transport.redact_secrets(
                    f"Connect failed for {SYNTHETIC_IP} auth={SYNTHETIC_ACCESS_CODE}",
                    (SYNTHETIC_IP, SYNTHETIC_ACCESS_CODE),
                )
            )

    monkeypatch.setattr(bambu_lan, "MQTTSClient", _ErrorMqtt)
    assert cli.main(["lan", "status"]) == 0
    out_status = capsys.readouterr().out
    assert SYNTHETIC_IP not in out_status and SYNTHETIC_ACCESS_CODE not in out_status

    conn_json = json.dumps(workspace.connection(), ensure_ascii=False)
    assert SYNTHETIC_IP not in conn_json and SYNTHETIC_ACCESS_CODE not in conn_json
    assert workspace.connection()["lan_direct_configured"] is True

    with pytest.raises(core.WorkflowError) as exc_info:
        bambu_lan.check("P001", "Jlan1", inspector=_fake_inspector)
    assert SYNTHETIC_IP not in str(exc_info.value) and SYNTHETIC_ACCESS_CODE not in str(exc_info.value)

    for path in jd.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert SYNTHETIC_IP not in text
        assert SYNTHETIC_ACCESS_CODE not in text


# 5. Approval fingerprint, non-retryable receipts, upload failure, unknown timeout, firmware refusal
class _MockMQTT:
    def __init__(self, raw_print=None, *, publish_verdict="started", rejection=None, publish_exc=None, disconnect_on_fetch=False):
        self.raw_print = raw_print if raw_print is not None else _h2c_raw_print()
        self.publish_verdict = publish_verdict
        self.rejection = rejection
        self.publish_exc = publish_exc
        self.disconnect_on_fetch = disconnect_on_fetch
        self.published = []

    def __call__(self, *a, **kw):
        return self

    def connect(self):
        pass

    def subscribe_report(self):
        pass

    def fetch_snapshot(self, *a, **kw):
        if self.disconnect_on_fetch:
            raise bambu_lan_transport.LanTransportError("MQTTS offline")
        return {
            "raw_print": copy.deepcopy(self.raw_print),
            "info_modules": _h2c_modules(),
            "requested_at": time.time(),
            "received_at": time.time(),
            "packets_received": 2,
            "max_payload_bytes": 31743,
            "tls_version": "TLSv1.3",
        }

    def publish_and_watch(self, payload, **kw):
        self.published.append(payload)
        if self.publish_exc is not None:
            raise self.publish_exc
        if self.publish_verdict == "started":
            self.raw_print = _h2c_raw_print(
                state="RUNNING",
                subtask=payload["print"]["subtask_name"],
                task_id=payload["print"]["task_id"],
            )
        return {
            "verdict": self.publish_verdict,
            "raw_print": copy.deepcopy(self.raw_print),
            "firmware_rejection": self.rejection,
            "observed_at": time.time(),
        }

    def close(self):
        pass


class _MockFTPS:
    def __init__(self, *, existing=None, upload_exc=None):
        self.existing = list(existing or [])
        self.upload_exc = upload_exc
        self.uploads = []

    def __call__(self, *a, **kw):
        return self

    def open(self):
        return {"tls_version": "TLSv1.2"}

    def list_dir(self, remote_dir="/"):
        return list(self.existing)

    def upload_file(self, local_path, remote_path, *, expected_sha256=None):
        if self.upload_exc is not None:
            raise self.upload_exc
        self.uploads.append((str(local_path), remote_path, expected_sha256))
        return {"remote_path": remote_path, "bytes_sent": Path(local_path).stat().st_size}

    def close(self):
        pass


def test_fingerprint_invalidation_and_dry_run_submit(h2c_workspace):
    p, jd, _ = h2c_workspace
    approval = core.approve("P001", "Jlan1")
    mqtt = _MockMQTT()
    ftps = _MockFTPS()
    dry = bambu_lan.submit("P001", "Jlan1", execute=False, mqtt_factory=mqtt, ftps_factory=ftps, inspector=_fake_inspector)
    assert dry["ready"] is True and dry["executed"] is False
    assert not ftps.uploads and not mqtt.published
    assert not (jd / "dispatch.json").exists()

    # Changing H2C LAN serial invalidates existing approval.
    creds_path = core.runtime_root() / "private/h2c-lan.json"
    creds = core.read_json(creds_path)
    core.write_json(creds_path, {**creds, "serial": "31B8AP5A0000000"})
    with pytest.raises(core.WorkflowError, match="H2C LAN"):
        core.job_fingerprint(p, jd, core.read_json(jd / "job.json"))
    with pytest.raises(core.WorkflowError, match="H2C"):
        bambu_lan.submit("P001", "Jlan1", execute=True, mqtt_factory=mqtt, ftps_factory=ftps, inspector=_fake_inspector)
    assert approval["fingerprint"] != ""


def test_execute_success_ftps_failure_timeout_and_firmware_refusal(h2c_workspace):
    p, jd, _ = h2c_workspace
    core.approve("P001", "Jlan1")
    mqtt = _MockMQTT(publish_verdict="started")
    ftps = _MockFTPS()

    res = bambu_lan.submit("P001", "Jlan1", execute=True, mqtt_factory=mqtt, ftps_factory=ftps, inspector=_fake_inspector)
    assert len(ftps.uploads) == 1 and ftps.uploads[0][1] == "/Jlan1.gcode.3mf"
    assert len(mqtt.published) == 1
    assert mqtt.published[0]["print"]["url"] == "ftp:///Jlan1.gcode.3mf"
    assert res["matching_task"] is True and res["job_state"] == "printing"
    assert core.read_json(jd / "dispatch.json")["state"] == "submitted"
    assert core.read_json(jd / "lan-observation.json")["matching_task"] is True
    with pytest.raises(core.WorkflowError, match="already"):
        bambu_lan.submit("P001", "Jlan1", execute=True, mqtt_factory=mqtt, ftps_factory=ftps, inspector=_fake_inspector)

    # Upload failure leaves upload_failed receipt with command_sent=False and never sends MQTT.
    (jd / "dispatch.json").unlink()
    job = core.read_json(jd / "job.json")
    job["state"] = "approved"
    core.write_json(jd / "job.json", job)
    mqtt_fail_upload = _MockMQTT()
    ftps_fail = _MockFTPS(upload_exc=bambu_lan_transport.LanTransportError("FTPS broken pipe"))
    with pytest.raises(core.WorkflowError, match="FTPS upload failed"):
        bambu_lan.submit("P001", "Jlan1", execute=True, mqtt_factory=mqtt_fail_upload, ftps_factory=ftps_fail, inspector=_fake_inspector)
    receipt = core.read_json(jd / "dispatch.json")
    assert receipt["state"] == "upload_failed" and receipt["command_sent"] is False
    assert not mqtt_fail_upload.published
    assert core.read_json(jd / "job.json")["state"] == "dispatch_unknown"

    # MQTT disconnect/timeout after start_requested marks dispatch_unknown and forbids automatic retry.
    (jd / "dispatch.json").unlink()
    job["state"] = "approved"
    core.write_json(jd / "job.json", job)
    mqtt_timeout = _MockMQTT(publish_exc=bambu_lan_transport.LanTransportError("PUBACK timeout"))
    with pytest.raises(core.WorkflowError, match="no retry sent"):
        bambu_lan.submit("P001", "Jlan1", execute=True, mqtt_factory=mqtt_timeout, ftps_factory=_MockFTPS(), inspector=_fake_inspector)
    assert core.read_json(jd / "dispatch.json")["state"] == "unknown"
    assert core.read_json(jd / "job.json")["state"] == "dispatch_unknown"
    with pytest.raises(core.WorkflowError):
        bambu_lan.submit("P001", "Jlan1", execute=True, mqtt_factory=mqtt_timeout, ftps_factory=_MockFTPS(), inspector=_fake_inspector)

    # Firmware authorization refusal (err_code 0x05024007 or HMS 0500-0500-0001-0007).
    for rejection in (
        {"command": "project_file", "err_code": 0x05024007, "err_code_hex": "0x05024007", "is_authorization_refusal": True},
        {"command": "project_file", "hms_hex": "0500-0500-0001-0007", "is_authorization_refusal": True},
    ):
        (jd / "dispatch.json").unlink()
        job["state"] = "approved"
        core.write_json(jd / "job.json", job)
        mqtt_refuse = _MockMQTT(publish_verdict="rejected", rejection=rejection)
        with pytest.raises(core.WorkflowError, match="Developer Mode"):
            bambu_lan.submit("P001", "Jlan1", execute=True, mqtt_factory=mqtt_refuse, ftps_factory=_MockFTPS(), inspector=_fake_inspector)
        assert core.read_json(jd / "dispatch.json")["state"] == "rejected"
        assert core.read_json(jd / "dispatch.json")["firmware_rejection"]["is_authorization_refusal"] is True
        assert core.read_json(jd / "job.json")["state"] == "dispatch_rejected"


# 6. Safe reconciliation, no generic gcode_file match, coexistence with official Studio, and real Benchy offline audit
def test_safe_reconciliation_and_active_jobs_without_bambuddy(h2c_workspace, monkeypatch):
    _, jd, _ = h2c_workspace
    job = core.read_json(jd / "job.json")
    job["state"] = "submitted"
    core.write_json(jd / "job.json", job)
    core.write_json(
        jd / "dispatch.json",
        {
            "job_id": "Jlan1",
            "transport": "bambu_lan",
            "subtask_name": "Jlan1.gcode",
            "submission_id": "999999",
            "state": "submitted",
        },
    )

    # Generic gcode_file "/data/Metadata/plate_1.gcode" with unrelated subtask_name must NOT match!
    unrelated = _h2c_raw_print(state="RUNNING", subtask="someone-elses-job", task_id="111111")
    res = bambu_lan.reconcile("P001", "Jlan1", mqtt_factory=_MockMQTT(unrelated))
    assert res["matching_task"] is False
    assert res["job_state"] == "submitted"

    # Disconnected device preserves previous job state and sets reconciliation.state="unavailable".
    offline_res = bambu_lan.reconcile("P001", "Jlan1", mqtt_factory=_MockMQTT(disconnect_on_fetch=True))
    assert offline_res["unavailable"] is True
    assert offline_res["job_state"] == "submitted"
    assert core.read_json(jd / "job.json")["reconciliation"]["state"] == "unavailable"

    # bambuddy.reconcile_active_jobs reconciles bambu_lan without creating Bambuddy Client.
    # Also verify an "unknown" receipt transitions to "observed" on exact match.
    receipt = core.read_json(jd / "dispatch.json")
    core.write_json(jd / "dispatch.json", {**receipt, "state": "unknown"})
    matched = _h2c_raw_print(state="FINISH", subtask="Jlan1.gcode", task_id="999999")
    monkeypatch.setattr(bambu_lan, "MQTTSClient", _MockMQTT(matched))
    monkeypatch.setattr(bambuddy, "Client", lambda *a, **kw: pytest.fail("must not contact Bambuddy for bambu_lan"))
    outcomes = bambuddy.reconcile_active_jobs()
    assert outcomes == [{"project_id": "P001", "job_id": "Jlan1", "state": "awaiting_physical_review"}]
    assert core.read_json(jd / "dispatch.json")["state"] == "observed"


def test_coexistence_with_windows_manual_studio_and_workbench(h2c_workspace, monkeypatch):
    p, jd, templates = h2c_workspace
    # Manual Studio job coexists in the same workspace alongside h2c-lan.json.
    studio_dir = p / "Print/Jstudio1"
    (studio_dir / "Profiles").mkdir(parents=True, exist_ok=True)
    core.write_json(studio_dir / "Profiles/machine.json", {"printer_model": "Bambu Lab H2C"})
    art = _make_h2c_3mf(studio_dir / "job.gcode.3mf", templates)
    studio_job = {
        "id": "Jstudio1",
        "project_id": "P001",
        "revision": "v001",
        "state": "awaiting_approval",
        "plate": 1,
        "printer_id": f"studio:{SYNTHETIC_SERIAL}",
        "printer_provider": "official_studio",
        "studio_device_binding": core.studio_device_binding(),
        "bambuddy_url": None,
        "sliced_printer_model": "Bambu Lab H2C",
        "requested_bed_type": "Textured PEI Plate",
        "curr_bed_type": "Textured PEI Plate",
        "mapping": {"transport": "bambu_studio", "use_ams": True, "ams_mapping": [0]},
        "source_hashes": core.revision_files(p, "v001"),
        "profile_hashes": {"Profiles/machine.json": core.digest(studio_dir / "Profiles/machine.json")},
        "artifact": "job.gcode.3mf",
        "artifact_sha256": core.digest(art),
    }
    core.write_json(studio_dir / "job.json", studio_job)
    core.approve("P001", "Jstudio1")
    studio_res = official.submit("P001", "Jstudio1", True, client_factory=lambda: pytest.fail("no bambuddy"), inspector=lambda *a: {"ok": True})
    assert studio_res["transport"] == "bambu_studio_manual"

    # Workbench capability & prepared.check work for bambu_lan.
    monkeypatch.setattr(bambu_lan, "MQTTSClient", _MockMQTT(_h2c_raw_print()))
    prepared.register("P001", "Jlan1")
    report = prepared.check("P001", "Jlan1", inspector=lambda *a: _fake_inspector(a[0], a[1]))
    assert report["ready"] is True
    cap = workbench.capability(report)
    assert cap["available"] is True and cap["kind"] == "bambu_lan"

    # dispatch_plan chooses bambu_lan for H2C unless keep_cloud or declined.
    plan_lan = dispatch_plan.plan(model="Bambu Lab H2C", feeding="ams")
    assert plan_lan["preferred_route"] == "bambu_lan"
    plan_cloud = dispatch_plan.plan(model="Bambu Lab H2C", feeding="ams", keep_cloud=True)
    assert plan_cloud["preferred_route"] == "official_studio"

    # supplies.device keeps official OpenSpoolMan when configured; uses bambu_lan when unconfigured.
    monkeypatch.setattr(core, "config", lambda: {"printer_id": None, "openspoolman_url": "https://openspoolman2.local"})
    assert supplies.sources()["openspoolman_url"] == "https://openspoolman2.local"
    monkeypatch.setattr(core, "config", lambda: {"printer_id": None})
    assert supplies.device()["source"] == "bambu_lan"


def test_real_benchy_3mf_offline_audit_and_command_builder(tmp_path, monkeypatch):
    benchy = Path(r"C:\Users\tom83\AppData\Local\PrintLab\production\Runtime\bambu-connect-trial\3DBenchy-H2C-0.20mm-PETG-Textured-PEI.gcode.3mf")
    if not benchy.is_file():
        pytest.skip("Local real Benchy H2C 3MF fixture unavailable")
    prod_cfg = Path(r"C:\Users\tom83\AppData\Local\PrintLab\production\Runtime\config.json")
    slicer_profiles = core.read_json(prod_cfg, {}).get("slicer_profiles_path")
    if not slicer_profiles or not Path(slicer_profiles).is_dir():
        pytest.skip("Installed Bambu Studio profiles unavailable")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    core.write_json(tmp_path / "Runtime/config.json", {"slicer_profiles_path": slicer_profiles})
    jd = tmp_path / "job"
    jd.mkdir()
    local_copy = jd / benchy.name
    local_copy.write_bytes(benchy.read_bytes())
    job = {
        "id": "Jbenchy",
        "plate": 1,
        "artifact": benchy.name,
        "artifact_sha256": core.digest(local_copy),
        "mapping": {"transport": "bambu_lan", "use_ams": True, "ams_mapping": [0], "remote_dir": "/"},
    }
    pkg = bambu_lan.inspect_package(jd, job)
    assert pkg["wire_bed_type"] == "textured_plate"
    assert pkg["used_filament_positions"] == [0]
    assert pkg["filament_nozzle_indices"] == [1]
    assert pkg["gcode_md5"] == "549e5e464b1126660acff48709be7396"

    cmd_root = bambu_lan.build_project_file_command(
        jd, job, package_info=pkg, submission_id="1001", sequence_id="200", remote_filename="Jbenchy.gcode.3mf", remote_dir="/"
    )
    assert cmd_root["print"]["url"] == "ftp:///Jbenchy.gcode.3mf"
    assert cmd_root["print"]["ams_mapping"] == [0]
    assert cmd_root["print"]["ams_mapping2"] == [{"ams_id": 0, "slot_id": 0}]
    assert cmd_root["print"]["nozzle_offset_cali"] == 0

    cmd_cache = bambu_lan.build_project_file_command(
        jd, job, package_info=pkg, submission_id="1001", sequence_id="200", remote_filename="Jbenchy.gcode.3mf", remote_dir="/cache"
    )
    assert cmd_cache["print"]["url"] == "ftp:///cache/Jbenchy.gcode.3mf"
