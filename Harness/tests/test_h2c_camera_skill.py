"""Offline and mock unit tests for the team `printlab-h2c-camera` skill."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
import sys

from PIL import Image
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO_ROOT / ".agents" / "skills" / "printlab-h2c-camera"
SCRIPT_PATH = SKILL_DIR / "scripts" / "capture_h2c_camera.py"

_SPEC = importlib.util.spec_from_file_location("capture_h2c_camera", SCRIPT_PATH)
assert _SPEC and _SPEC.loader
cam = importlib.util.module_from_spec(_SPEC)
sys.modules["capture_h2c_camera"] = cam
_SPEC.loader.exec_module(cam)

SYNTH_IP = "198.51.100.77"
SYNTH_CODE = "SYNTH-ACCESS-9988"
SYNTH_SERIAL = "SYNTHH2CSERIAL01"
SYNTH_SPS = b"\x67\x64\x10\x29\xac\x1b\x1a\xa0"
SYNTH_PPS = b"\x68\xee\x3c\xb0"


def _write_synth_creds(tmp_path: Path) -> Path:
    rt = tmp_path / "Runtime"
    creds_file = rt / "private" / "h2c-lan.json"
    creds_file.parent.mkdir(parents=True, exist_ok=True)
    creds_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "model": "Bambu Lab H2C",
                "serial": SYNTH_SERIAL,
                "ip": SYNTH_IP,
                "username": "bblp",
                "access_code": SYNTH_CODE,
                "mqtt_port": 8883,
                "ftps_port": 990,
            }
        ),
        encoding="utf-8",
    )
    return creds_file


def _rtp_packet(seq: int, ts: int, payload: bytes, *, marker: bool = False, ext: bytes = b"", pad_len: int = 0) -> bytes:
    b0 = 0x80 | (0x10 if ext else 0x00) | (0x20 if pad_len else 0x00)
    b1 = (0x80 if marker else 0x00) | 96
    hdr = struct.pack("!BBHII", b0, b1, seq & 0xFFFF, ts & 0xFFFFFFFF, 0x12345678)
    body = ext + payload
    if pad_len:
        body += b"\x00" * (pad_len - 1) + bytes([pad_len])
    return hdr + body


def _interleaved(ch: int, rtp_bytes: bytes) -> bytes:
    return struct.pack("!BBH", 0x24, ch, len(rtp_bytes)) + rtp_bytes


class _FakeTLSSocket:
    """In-memory mock TLS socket speaking LIVE555 RTSP Digest Auth + TCP interleaved RTP."""

    def __init__(self, stream_frames: list[bytes], *, status_override: dict[str, int] | None = None, sprop: bool = True):
        self.stream_frames = list(stream_frames)
        self.status_override = status_override or {}
        self.sprop = sprop
        self.sent_requests: list[tuple[str, str]] = []
        self.rx_buf = bytearray()
        self.tx_buf = bytearray()
        self.closed = False
        self.realm = "LIVE555 Streaming Media"
        self.nonce = "nonce-abc-123"
        self.timeout_val = 6.0

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def version(self) -> str:
        return "TLSv1.3"

    def settimeout(self, t: float) -> None:
        self.timeout_val = t

    def close(self) -> None:
        self.closed = True

    def _expected_auth(self, method: str, uri: str) -> str:
        ha1 = hashlib.md5(f"bblp:{self.realm}:{SYNTH_CODE}".encode()).hexdigest()
        ha2 = hashlib.md5(f"{method}:{uri}".encode()).hexdigest()
        return hashlib.md5(f"{ha1}:{self.nonce}:{ha2}".encode()).hexdigest()

    def sendall(self, data: bytes) -> None:
        self.tx_buf.extend(data)
        while b"\r\n\r\n" in self.tx_buf:
            idx = self.tx_buf.index(b"\r\n\r\n")
            raw_req = bytes(self.tx_buf[:idx]).decode("utf-8")
            del self.tx_buf[: idx + 4]
            self._handle_request(raw_req)

    def _handle_request(self, raw_req: str) -> None:
        lines = raw_req.splitlines()
        method, uri, _proto = lines[0].split(" ", 2)
        self.sent_requests.append((method, uri))
        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        cseq = headers.get("cseq", "1")

        if method in self.status_override:
            code = self.status_override[method]
            self.rx_buf.extend(f"RTSP/1.0 {code} Error\r\nCSeq: {cseq}\r\n\r\n".encode())
            return

        auth_hdr = headers.get("authorization", "")
        expected = self._expected_auth(method, uri)
        if f'response="{expected}"' not in auth_hdr:
            self.rx_buf.extend(
                (
                    f"RTSP/1.0 401 Unauthorized\r\n"
                    f"CSeq: {cseq}\r\n"
                    f'WWW-Authenticate: Digest realm="{self.realm}", nonce="{self.nonce}"\r\n\r\n'
                ).encode()
            )
            return

        if method == "DESCRIBE":
            fmtp = "a=fmtp:96 packetization-mode=1;profile-level-id=641029"
            if self.sprop:
                sprop_val = f"{base64.b64encode(SYNTH_SPS).decode()},{base64.b64encode(SYNTH_PPS).decode()}"
                fmtp += f";sprop-parameter-sets={sprop_val}"
            sdp = (
                f"v=0\r\no=- 1 1 IN IP4 {SYNTH_IP}\r\ns=rtsp stream server\r\n"
                f"m=video 0 RTP/AVP 96\r\na=rtpmap:96 H264/90000\r\n{fmtp}\r\na=control:track1\r\n"
            )
            self.rx_buf.extend(
                (
                    f"RTSP/1.0 200 OK\r\n"
                    f"CSeq: {cseq}\r\n"
                    f"Content-Base: rtsps://{SYNTH_IP}:322/streaming/live/1/\r\n"
                    f"Content-Type: application/sdp\r\n"
                    f"Content-Length: {len(sdp)}\r\n\r\n{sdp}"
                ).encode()
            )
        elif method == "SETUP":
            self.rx_buf.extend(
                (
                    f"RTSP/1.0 200 OK\r\n"
                    f"CSeq: {cseq}\r\n"
                    f"Session: SESS42;timeout=65\r\n"
                    f"Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n\r\n"
                ).encode()
            )
        elif method == "PLAY":
            # Include one interleaved RTCP frame right before the RTSP reply to verify skipping.
            self.rx_buf.extend(_interleaved(1, b"\x80\xc8\x00\x01"))
            self.rx_buf.extend(f"RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nSession: SESS42\r\n\r\n".encode())
            for frame in self.stream_frames:
                self.rx_buf.extend(frame)
        elif method == "TEARDOWN":
            self.rx_buf.extend(f"RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\n\r\n".encode())
        else:
            raise AssertionError(f"Unexpected non-readonly RTSP method: {method}")

    def recv(self, size: int) -> bytes:
        if not self.rx_buf:
            return b""
        chunk = bytes(self.rx_buf[:size])
        del self.rx_buf[:size]
        return chunk


def test_digest_auth_and_buffered_reader_mixed_interleaved():
    realm, nonce = cam.parse_www_auth('Digest realm="LIVE555", nonce="abc123"')
    assert (realm, nonce) == ("LIVE555", "abc123")
    hdr = cam.digest_header("bblp", SYNTH_CODE, realm, nonce, "DESCRIBE", "rtsps://example/live")
    assert 'username="bblp"' in hdr and 'nonce="abc123"' in hdr and SYNTH_CODE not in hdr

    class _ChunkSock:
        def __init__(self):
            self.chunks = [
                _interleaved(1, b"\x00\x01\x02\x03") + b"RTSP/1.0 200 OK\r\nCSeq: 3\r\n\r\n",
                _interleaved(0, b"VIDEO_FRAME"),
            ]

        def settimeout(self, _t):
            pass

        def recv(self, _n):
            return self.chunks.pop(0) if self.chunks else b""

    reader = cam.BufferedRTSPReader(_ChunkSock())
    status, headers, _body = reader.read_rtsp_response()
    assert status == 200 and headers["cseq"] == "3"
    kind, ch, payload = reader.read_packet()
    assert (kind, ch, payload) == ("frame", 0, b"VIDEO_FRAME")


def test_h264_rtp_depacketizer_single_stapa_fua_and_seq_gap():
    state = {"expected_seq": None, "fu_buf": None}

    # Single NAL with RTP extension + padding
    single_nal = b"\x67\x42\x00\x1e"
    ext = struct.pack("!HH", 0xBEDE, 1) + b"\x11\x22\x33\x44"
    res1 = cam.depacketize_h264_rtp(_rtp_packet(10, 1000, single_nal, ext=ext, pad_len=2), state)
    assert res1["nals"] == [single_nal] and res1["seq_gap"] is False

    # STAP-A (type 24) carrying SPS + PPS
    stapa_payload = b"\x78" + struct.pack("!H", len(SYNTH_SPS)) + SYNTH_SPS + struct.pack("!H", len(SYNTH_PPS)) + SYNTH_PPS
    res2 = cam.depacketize_h264_rtp(_rtp_packet(11, 1000, stapa_payload), state)
    assert res2["nals"] == [SYNTH_SPS, SYNTH_PPS] and res2["seq_gap"] is False

    # FU-A (type 28) fragmented IDR NAL: (0x65 -> F/NRI=0x60, type=5)
    idr_full = b"\x65" + b"\xaa\xbb\xcc\xdd\xee\xff"
    frag1 = bytes([0x60 | 28, 0x80 | 5]) + idr_full[1:4]  # S=1
    frag2 = bytes([0x60 | 28, 0x40 | 5]) + idr_full[4:]   # E=1
    assert cam.depacketize_h264_rtp(_rtp_packet(12, 2000, frag1), state)["nals"] == []
    res3 = cam.depacketize_h264_rtp(_rtp_packet(13, 2000, frag2), state)
    assert res3["nals"] == [idr_full] and res3["seq_gap"] is False

    # Sequence gap resets in-progress FU-A buffer
    assert cam.depacketize_h264_rtp(_rtp_packet(14, 3000, frag1), state)["nals"] == []
    res4 = cam.depacketize_h264_rtp(_rtp_packet(16, 3000, frag2), state)  # skipped seq 15
    assert res4["seq_gap"] is True and res4["nals"] == []


def test_capture_h264_idr_multi_slice_and_sprop_fallback_and_packet_drop(tmp_path):
    creds_file = _write_synth_creds(tmp_path)
    creds = cam.load_credentials(creds_file)

    # Case 1: Broken IDR due to seq drop (seq 1 -> seq 3), followed by clean 2-slice IDR at ts=9000, relying on sprop SPS/PPS
    idr_slice_a = b"\x65\x11\x22\x33"
    idr_slice_b = b"\x65\x44\x55\x66"
    p_frame = b"\x41\x99\x88"
    frames = [
        _interleaved(0, _rtp_packet(1, 5000, b"\x65\x00\x01")),
        _interleaved(0, _rtp_packet(3, 5000, b"\x65\x00\x02")),  # seq 2 missing -> discard broken ts=5000!
        _interleaved(0, _rtp_packet(4, 9000, idr_slice_a)),
        _interleaved(0, _rtp_packet(5, 9000, idr_slice_b)),
        _interleaved(0, _rtp_packet(6, 12000, p_frame)),         # next frame triggers immediate completion
    ]
    fake_sock = _FakeTLSSocket(frames, sprop=True)
    res = cam.capture_h264_idr(creds, stream_timeout=5.0, connect_fn=lambda *_args: fake_sock)

    assert [m for m, _u in fake_sock.sent_requests] == ["DESCRIBE", "DESCRIBE", "SETUP", "PLAY", "TEARDOWN"]
    assert res["idr_slices"] == 2
    expected_annexb = b"".join(b"\x00\x00\x00\x01" + n for n in (SYNTH_SPS, SYNTH_PPS, idr_slice_a, idr_slice_b))
    assert res["annexb"] == expected_annexb


def test_probe_only_and_secret_redaction_and_symlink_rejection(tmp_path, monkeypatch):
    creds_file = _write_synth_creds(tmp_path)

    # Probe-only sends ONLY DESCRIBE and writes no files
    probe_sock = _FakeTLSSocket([])
    out = cam.run_capture(probe_only=True, creds_path=creds_file, connect_fn=lambda *_args: probe_sock)
    assert out["ok"] is True and out["readonly"] is True and out["probe_only"] is True
    assert [m for m, _u in probe_sock.sent_requests] == ["DESCRIBE", "DESCRIBE"]

    # Error path must redact IP, access_code, and serial
    def _boom(_ip, _port, _timeout):
        raise OSError(f"Cannot reach {SYNTH_IP} for {SYNTH_SERIAL} with {SYNTH_CODE}")

    with pytest.raises(cam.CameraCaptureError) as exc_info:
        cam.run_capture(probe_only=True, creds_path=creds_file, connect_fn=_boom)
    msg = str(exc_info.value)
    assert SYNTH_IP not in msg and SYNTH_CODE not in msg and SYNTH_SERIAL not in msg
    assert "[REDACTED]" in msg

    # Reject symlinked credentials file (monkeypatched without creating OS symlinks)
    orig_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == creds_file.resolve() or self == creds_file else orig_is_symlink(self))
    with pytest.raises(cam.CameraCaptureError, match="symlink"):
        cam.load_credentials(creds_file)


def test_project_output_paths_non_overwrite_crops_and_low_light(tmp_path, monkeypatch):
    creds_file = _write_synth_creds(tmp_path)
    ws = tmp_path / "Workspace"
    pdir = ws / "Project" / "P001-Camera-Test"
    pdir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("PRINTLAB_ROOT", str(ws))
    monkeypatch.setenv("PRINTLAB_RUNTIME_ROOT", str(tmp_path / "Runtime"))

    # Path traversal and invalid labels must be rejected
    with pytest.raises(cam.CameraCaptureError):
        cam.resolve_output_path(mode="photo", workspace_root=ws, runtime_root=tmp_path / "Runtime", project="../etc", now_dt=dt.datetime(2026, 12, 15, 10, 0, 0))
    with pytest.raises(cam.CameraCaptureError):
        cam.resolve_output_path(mode="photo", workspace_root=ws, runtime_root=tmp_path / "Runtime", project="P001", label="bad/label", now_dt=dt.datetime(2026, 12, 15, 10, 0, 0))
    with pytest.raises(cam.CameraCaptureError):
        cam.resolve_output_path(mode="photo", workspace_root=ws, runtime_root=tmp_path / "Runtime", project="P999", now_dt=dt.datetime(2026, 12, 15, 10, 0, 0))

    # Photo capture -> Project Review/camera-photos, no crops by default, bright image => low_light_warning False
    frames = [
        _interleaved(0, _rtp_packet(1, 1000, SYNTH_SPS)),
        _interleaved(0, _rtp_packet(2, 1000, SYNTH_PPS)),
        _interleaved(0, _rtp_packet(3, 2000, b"\x65\x11\x22")),
        _interleaved(0, _rtp_packet(4, 3000, b"\x41\x01\x02")),
    ]
    fixed_ts = dt.datetime(2026, 12, 15, 23, 5, 10, tzinfo=dt.timezone.utc)
    res_photo = cam.run_capture(
        mode="photo",
        project="P001",
        subdir="review",
        label="first-layer",
        creds_path=creds_file,
        connect_fn=lambda *_args: _FakeTLSSocket(frames, sprop=False),
        decoder_fn=lambda _raw: (Image.new("RGB", (1680, 1080), (130, 130, 130)), "mock-decoder"),
        now_dt=fixed_ts,
    )
    snap = Path(res_photo["snapshot_path"])
    assert snap.is_file()
    assert snap.parent == pdir / "Review" / "camera-photos"
    assert snap.name == "h2c-photo-20261215-230510-first-layer.png"
    assert res_photo["crops"] == []
    assert res_photo["low_light_warning"] is False

    # Same-second duplicate / existing target refuses overwrite
    with pytest.raises(FileExistsError, match="overwrite"):
        cam.run_capture(
            mode="photo",
            project="P001",
            subdir="review",
            label="first-layer",
            creds_path=creds_file,
            connect_fn=lambda *_args: _FakeTLSSocket(frames, sprop=False),
            decoder_fn=lambda _raw: (Image.new("RGB", (1680, 1080), (130, 130, 130)), "mock-decoder"),
            now_dt=fixed_ts,
        )

    # Dark bed-check generates 2 crops and sets low_light_warning True
    res_bed = cam.run_capture(
        mode="bed-check",
        creds_path=creds_file,
        connect_fn=lambda *_args: _FakeTLSSocket(frames, sprop=False),
        decoder_fn=lambda _raw: (Image.new("RGB", (1680, 1080), (5, 5, 5)), "mock-decoder"),
        now_dt=fixed_ts,
    )
    assert res_bed["low_light_warning"] is True
    assert res_bed["mean_luma"] == 5.0
    assert Path(res_bed["snapshot_path"]).parent == tmp_path / "Runtime" / "camera-checks"
    assert len(res_bed["crops"]) == 2
    assert all(Path(c).is_file() for c in res_bed["crops"])
    assert len(res_bed["camera_blind_spots"]) >= 2

    # Ensure serialized output contains zero sensitive values
    serialized = json.dumps({"photo": res_photo, "bed": res_bed}, ensure_ascii=False)
    for sec in (SYNTH_IP, SYNTH_CODE, SYNTH_SERIAL):
        assert sec not in serialized


def test_skill_frontmatter_links_and_cli_help():
    skill_md = SKILL_DIR / "SKILL.md"
    assert skill_md.is_file()
    text = skill_md.read_text(encoding="utf-8")
    fm = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.S)
    assert fm is not None
    assert re.search(r"^name:\s*printlab-h2c-camera\s*$", fm.group(1), re.M)
    assert re.search(r"^description:\s*", fm.group(1), re.M)
    for m in re.finditer(r"\[[^\]]+\]\(([^)#]+)", text):
        href = m.group(1).strip()
        if not href.startswith(("http://", "https://")):
            assert (skill_md.parent / href).resolve().exists(), f"Broken link: {href}"

    parsed = cam.build_parser().parse_args(["--mode", "photo", "--project", "P001", "--subdir", "makerworld", "--label", "completed"])
    assert (parsed.mode, parsed.project, parsed.subdir, parsed.label) == ("photo", "P001", "makerworld", "completed")
