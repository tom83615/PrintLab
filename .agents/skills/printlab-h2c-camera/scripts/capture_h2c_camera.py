"""Read-only Bambu Lab H2C RTSPS (port 322) camera capture for pre-print checks & photos.

Connects read-only to the H2C RTSPS stream (`DESCRIBE`/`SETUP`/`PLAY`/`TEARDOWN`),
depacketizes one complete H.264 IDR keyframe over TCP interleaved RTP, and decodes it
locally via Bambu Studio's bundled FFmpeg 7 DLLs (with ffmpeg stdin and Blender fallbacks).
Never sends printer control commands, never overwrites existing image files, and strictly
redacts LAN IP, access_code, and printer serial from all output and errors.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable
from urllib.parse import urljoin

from PIL import Image

CODE_ROOT = Path(__file__).resolve().parents[4]
BAMBU_DLL_DIR = Path(r"D:\Program Files\Bambu Studio")
BLENDER_EXE = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
DEFAULT_RTSP_PORT = 322
LOW_LIGHT_LUMA_THRESHOLD = 25.0

_VALID_LABEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_VALID_PROJECT_TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_SUBDIR_MAP: dict[str, Path] = {
    "review": Path("Review") / "camera-photos",
    "preview": Path("Preview") / "camera-photos",
    "makerworld": Path("MakerWorld") / "photos",
}
CAMERA_BLIND_SPOTS: list[str] = [
    "固定斜視角會裁切熱床最前緣與右側極邊界，無法涵蓋前緣 Purge 線與近門框角落。",
    "深色紋理 PEI 表面在頂燈照射下可能產生帶狀高光反光，且極薄透明／半透明殘膜難以僅靠單張圖 100% 區分。",
    "單一機箱固定角度實拍照不可冒充 MakerWorld 多角度成品相簿，也不可單憑鏡頭畫面判定零件實體尺寸驗收。",
]


class CameraCaptureError(RuntimeError):
    """Error raised during H2C camera capture with sanitized message."""


def redact_secrets(text: Any, secrets: tuple[str | None, ...] | list[str | None] = ()) -> str:
    """Replace any non-empty sensitive literal (IP, access_code, serial) with [REDACTED]."""
    out = str(text)
    for item in secrets:
        if isinstance(item, str) and item.strip():
            out = out.replace(item.strip(), "[REDACTED]")
    return out


def _assert_no_symlink_under(root: Path, target: Path) -> None:
    cur = target
    root_resolved = root.resolve()
    while True:
        if cur.is_symlink():
            raise CameraCaptureError(f"Refusing symlink path component: {cur.name}")
        if cur == root_resolved or cur == cur.parent:
            break
        cur = cur.parent


def resolve_workspace_root() -> Path:
    """Resolve active PrintLab design workspace (matching PrintLab's external workspace convention)."""
    env_root = os.environ.get("PRINTLAB_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser().resolve()
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        loc_file = Path(local_app) / "PrintLab" / "production" / "workspace-path.txt"
        if loc_file.is_file() and not loc_file.is_symlink():
            configured = loc_file.read_text(encoding="utf-8").strip()
            if configured and Path(configured).is_dir() and not Path(configured).is_symlink():
                return Path(configured).expanduser().resolve()
    return CODE_ROOT


def resolve_runtime_root() -> Path:
    """Resolve active PrintLab Runtime root."""
    env_rt = os.environ.get("PRINTLAB_RUNTIME_ROOT", "").strip()
    if env_rt:
        return Path(env_rt).expanduser().resolve()
    env_root = os.environ.get("PRINTLAB_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser().resolve() / "Runtime"
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        prod_dir = Path(local_app) / "PrintLab" / "production"
        loc_file = prod_dir / "workspace-path.txt"
        if loc_file.is_file() and not loc_file.is_symlink():
            configured = loc_file.read_text(encoding="utf-8").strip()
            if configured and Path(configured).is_dir():
                return (prod_dir / "Runtime").resolve()
    return (CODE_ROOT / "Runtime").resolve()


def load_credentials(creds_path: Path | str | None = None) -> dict[str, Any]:
    """Load H2C LAN credentials strictly from non-symlink Runtime/private/h2c-lan.json."""
    rt = resolve_runtime_root()
    if creds_path is not None:
        path = Path(creds_path).expanduser()
        if path.is_symlink() or path.parent.is_symlink():
            raise CameraCaptureError("H2C LAN credentials path must not be a symlink")
        path = path.resolve()
    else:
        rel = Path("private") / "h2c-lan.json"
        path = rt / rel
        _assert_no_symlink_under(rt, path)
        path = path.resolve()

    if not path.is_file():
        raise CameraCaptureError("H2C LAN credentials file Runtime/private/h2c-lan.json is missing")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CameraCaptureError("Failed to parse H2C LAN credentials JSON") from exc

    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise CameraCaptureError("Unsupported or malformed H2C LAN credentials schema")
    model = str(data.get("model") or "").strip()
    if "H2C" not in model.upper():
        raise CameraCaptureError("H2C LAN credentials model must be Bambu Lab H2C")
    ip = str(data.get("ip") or "").strip()
    username = str(data.get("username") or "bblp").strip()
    access_code = str(data.get("access_code") or "").strip()
    serial = str(data.get("serial") or "").strip()
    if not ip or not access_code or not serial or not username:
        raise CameraCaptureError("H2C LAN credentials missing required fields")
    if any(ch.isspace() or ord(ch) < 32 for ch in (ip + access_code + serial)):
        raise CameraCaptureError("H2C LAN credentials contain invalid control characters")
    secrets = (ip, access_code, serial)
    return {
        "model": model,
        "serial": serial,
        "ip": ip,
        "username": username,
        "access_code": access_code,
        "rtsp_port": DEFAULT_RTSP_PORT,
        "secrets": secrets,
    }


def digest_header(user: str, code: str, realm: str, nonce: str, method: str, uri: str) -> str:
    """Compute RTSP MD5 Digest Authorization header."""
    ha1 = hashlib.md5(f"{user}:{realm}:{code}".encode("utf-8")).hexdigest()
    ha2 = hashlib.md5(f"{method}:{uri}".encode("utf-8")).hexdigest()
    resp = hashlib.md5(f"{ha1}:{nonce}:{ha2}".encode("utf-8")).hexdigest()
    return f'Digest username="{user}", realm="{realm}", nonce="{nonce}", uri="{uri}", response="{resp}"'


def parse_www_auth(header_val: str) -> tuple[str, str]:
    """Extract realm and nonce from WWW-Authenticate Digest challenge."""
    m_realm = re.search(r'realm="([^"]+)"', header_val)
    m_nonce = re.search(r'nonce="([^"]+)"', header_val)
    if not m_realm or not m_nonce:
        raise CameraCaptureError("Malformed WWW-Authenticate header in RTSPS reply")
    return m_realm.group(1), m_nonce.group(1)


class BufferedRTSPReader:
    """Incrementally reads mixed RTSP text responses and RFC 2326 '$' interleaved frames."""

    def __init__(self, sock: Any):
        self.sock = sock
        self.buf = bytearray()

    def _fill(self, timeout: float) -> bytes:
        self.sock.settimeout(timeout)
        chunk = self.sock.recv(16384)
        if not chunk:
            raise EOFError("RTSPS socket closed by printer")
        self.buf.extend(chunk)
        return chunk

    def read_rtsp_response(self, timeout: float = 6.0) -> tuple[int, dict[str, str], str]:
        deadline = time.monotonic() + timeout
        while True:
            while self.buf and self.buf[0] == 0x24:
                while len(self.buf) < 4:
                    self._fill(max(0.1, deadline - time.monotonic()))
                length = struct.unpack("!H", self.buf[2:4])[0]
                while len(self.buf) < 4 + length:
                    self._fill(max(0.1, deadline - time.monotonic()))
                del self.buf[: 4 + length]
            idx = self.buf.find(b"\r\n\r\n")
            if idx != -1:
                head_bytes = bytes(self.buf[:idx])
                headers: dict[str, str] = {}
                lines = head_bytes.decode("utf-8", errors="replace").splitlines()
                status_line = lines[0] if lines else ""
                m = re.match(r"RTSP/\d\.\d\s+(\d+)", status_line)
                status = int(m.group(1)) if m else 0
                for line in lines[1:]:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        headers[k.strip().lower()] = v.strip()
                cl = int(headers.get("content-length", "0") or "0")
                total = idx + 4 + cl
                while len(self.buf) < total:
                    self._fill(max(0.1, deadline - time.monotonic()))
                body = bytes(self.buf[idx + 4 : total]).decode("utf-8", errors="replace")
                del self.buf[:total]
                return status, headers, body
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError("Timed out reading RTSPS response")
            self._fill(rem)

    def read_packet(self, timeout: float = 6.0) -> tuple[str, int, bytes]:
        """Read next interleaved binary packet ('frame', ch, data) or text message ('rtsp', 0, raw)."""
        deadline = time.monotonic() + timeout
        while True:
            if self.buf:
                if self.buf[0] == 0x24:
                    while len(self.buf) < 4:
                        self._fill(max(0.1, deadline - time.monotonic()))
                    ch = self.buf[1]
                    length = struct.unpack("!H", self.buf[2:4])[0]
                    while len(self.buf) < 4 + length:
                        self._fill(max(0.1, deadline - time.monotonic()))
                    payload = bytes(self.buf[4 : 4 + length])
                    del self.buf[: 4 + length]
                    return "frame", ch, payload
                idx = self.buf.find(b"\r\n\r\n")
                dollar = self.buf.find(b"$")
                if idx != -1 and (dollar == -1 or idx < dollar):
                    raw = bytes(self.buf[: idx + 4])
                    del self.buf[: idx + 4]
                    return "rtsp", 0, raw
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError("Timed out reading RTSPS stream")
            self._fill(rem)


def rtsp_request(
    sock: Any,
    reader: BufferedRTSPReader,
    cseq: list[int],
    method: str,
    uri: str,
    extra_headers: dict[str, str],
    auth_state: dict[str, str],
    user: str,
    code: str,
    *,
    timeout: float = 6.0,
) -> tuple[int, dict[str, str], str]:
    status = 0
    headers: dict[str, str] = {}
    body = ""
    for _ in range(2):
        cseq[0] += 1
        lines = [f"{method} {uri} RTSP/1.0", f"CSeq: {cseq[0]}"]
        for k, v in extra_headers.items():
            lines.append(f"{k}: {v}")
        if auth_state.get("realm") and auth_state.get("nonce"):
            lines.append(
                f"Authorization: {digest_header(user, code, auth_state['realm'], auth_state['nonce'], method, uri)}"
            )
        lines.append("User-Agent: PrintLabH2CCamera/1.0")
        req = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")
        sock.sendall(req)
        status, headers, body = reader.read_rtsp_response(timeout=timeout)
        if status == 401 and "www-authenticate" in headers:
            realm, nonce = parse_www_auth(headers["www-authenticate"])
            auth_state["realm"] = realm
            auth_state["nonce"] = nonce
            continue
        return status, headers, body
    return status, headers, body


def parse_sdp(sdp: str, content_base: str) -> dict[str, Any]:
    """Parse video track control URI, H.264 rtpmap, and fallback SPS/PPS from SDP."""
    track_ctrl = "track1"
    sps: bytes | None = None
    pps: bytes | None = None
    codec = "H264"
    clock_rate = 90000
    in_video = False
    for raw_line in sdp.splitlines():
        line = raw_line.strip()
        if line.startswith("m="):
            in_video = line.startswith("m=video")
        elif in_video and line.startswith("a=control:"):
            track_ctrl = line.split(":", 1)[1].strip()
        elif in_video and line.startswith("a=rtpmap:"):
            m_rtp = re.search(r"a=rtpmap:\d+\s+([A-Za-z0-9_-]+)/(\d+)", line)
            if m_rtp:
                codec = m_rtp.group(1)
                clock_rate = int(m_rtp.group(2))
        elif in_video and "sprop-parameter-sets=" in line:
            m = re.search(r"sprop-parameter-sets=([^;\s]+)", line)
            if m:
                parts = m.group(1).split(",")
                if len(parts) >= 1 and parts[0]:
                    sps = base64.b64decode(parts[0])
                if len(parts) >= 2 and parts[1]:
                    pps = base64.b64decode(parts[1])

    if track_ctrl.startswith(("rtsps://", "rtsp://")):
        setup_uri = track_ctrl
    else:
        setup_uri = urljoin(content_base.rstrip("/") + "/", track_ctrl)
    return {
        "setup_uri": setup_uri,
        "track_control": track_ctrl,
        "codec": codec,
        "clock_rate": clock_rate,
        "sps": sps,
        "pps": pps,
    }


def depacketize_h264_rtp(payload: bytes, state: dict[str, Any]) -> dict[str, Any]:
    """Depacketize one RFC 6184 RTP H.264 packet using caller-held state."""
    if len(payload) < 12:
        return {"nals": [], "rtp_ts": None, "seq_gap": False}
    b0, _b1, seq, rtp_ts = struct.unpack("!BBHI", payload[:8])
    expected_seq = state.get("expected_seq")
    seq_gap = expected_seq is not None and seq != expected_seq
    if seq_gap:
        state["fu_buf"] = None
    state["expected_seq"] = (seq + 1) & 0xFFFF

    pad = (b0 >> 5) & 1
    ext = (b0 >> 4) & 1
    cc = b0 & 0x0F
    offset = 12 + 4 * cc
    if ext and offset + 4 <= len(payload):
        _, ext_words = struct.unpack("!HH", payload[offset : offset + 4])
        offset += 4 + 4 * ext_words
    end = len(payload)
    if pad and end > offset:
        pad_len = payload[-1]
        if 0 < pad_len <= end - offset:
            end -= pad_len
    if offset >= end:
        return {"nals": [], "rtp_ts": rtp_ts, "seq_gap": seq_gap}

    rtp_data = payload[offset:end]
    nal_hdr = rtp_data[0]
    nal_type = nal_hdr & 0x1F
    nals: list[bytes] = []

    if 1 <= nal_type <= 23:
        state["fu_buf"] = None
        nals.append(rtp_data)
    elif nal_type == 24:  # STAP-A
        state["fu_buf"] = None
        pos = 1
        while pos + 2 <= len(rtp_data):
            sz = struct.unpack("!H", rtp_data[pos : pos + 2])[0]
            pos += 2
            if pos + sz <= len(rtp_data) and sz > 0:
                nals.append(rtp_data[pos : pos + sz])
            pos += sz
    elif nal_type == 28 and len(rtp_data) >= 2:  # FU-A
        fu_hdr = rtp_data[1]
        s_bit = (fu_hdr >> 7) & 1
        e_bit = (fu_hdr >> 6) & 1
        orig_type = fu_hdr & 0x1F
        if s_bit:
            buf = bytearray([(nal_hdr & 0xE0) | orig_type])
            buf.extend(rtp_data[2:])
            state["fu_buf"] = buf
        elif state.get("fu_buf") is not None:
            state["fu_buf"].extend(rtp_data[2:])
        if e_bit and state.get("fu_buf") is not None:
            nals.append(bytes(state["fu_buf"]))
            state["fu_buf"] = None

    return {"nals": nals, "rtp_ts": rtp_ts, "seq_gap": seq_gap}


def _default_tls_connect(ip: str, port: int, timeout: float) -> ssl.SSLSocket:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    raw = socket.create_connection((ip, port), timeout=timeout)
    try:
        return ctx.wrap_socket(raw, server_hostname=ip)
    except Exception:
        raw.close()
        raise


def probe_rtsp(
    creds: dict[str, Any],
    *,
    timeout: float = 6.0,
    connect_fn: Callable[[str, int, float], Any] | None = None,
) -> dict[str, Any]:
    """Read-only RTSPS probe: TLS + Digest DESCRIBE only; never starts stream or writes files."""
    ip = creds["ip"]
    port = int(creds.get("rtsp_port", DEFAULT_RTSP_PORT))
    user = creds["username"]
    code = creds["access_code"]
    secrets = creds["secrets"]
    url = f"rtsps://{ip}:{port}/streaming/live/1"
    connector = connect_fn or _default_tls_connect
    try:
        with connector(ip, port, timeout) as sock:
            tls_version = sock.version() if hasattr(sock, "version") else None
            reader = BufferedRTSPReader(sock)
            cseq = [0]
            auth_state: dict[str, str] = {}
            status, headers, sdp = rtsp_request(
                sock, reader, cseq, "DESCRIBE", url, {"Accept": "application/sdp"}, auth_state, user, code, timeout=timeout
            )
            if status != 200:
                raise CameraCaptureError(f"RTSPS DESCRIBE failed with status {status}")
            content_base = (headers.get("content-base") or url).strip()
            sdp_info = parse_sdp(sdp, content_base)
            return {
                "ok": True,
                "readonly": True,
                "probe_only": True,
                "tls_version": tls_version,
                "codec": sdp_info["codec"],
                "clock_rate": sdp_info["clock_rate"],
                "has_sprop_sps": sdp_info["sps"] is not None,
                "has_sprop_pps": sdp_info["pps"] is not None,
            }
    except CameraCaptureError:
        raise
    except Exception as exc:
        raise CameraCaptureError(redact_secrets(f"H2C RTSPS probe failed: {exc}", secrets)) from exc


def capture_h264_idr(
    creds: dict[str, Any],
    *,
    stream_timeout: float = 10.0,
    connect_fn: Callable[[str, int, float], Any] | None = None,
) -> dict[str, Any]:
    """Capture one complete H.264 Annex-B IDR keyframe via read-only RTSPS over TCP interleaved."""
    ip = creds["ip"]
    port = int(creds.get("rtsp_port", DEFAULT_RTSP_PORT))
    user = creds["username"]
    code = creds["access_code"]
    secrets = creds["secrets"]
    url = f"rtsps://{ip}:{port}/streaming/live/1"
    connector = connect_fn or _default_tls_connect

    sps: bytes | None = None
    pps: bytes | None = None
    idr_slices: list[bytes] = []
    idr_rtp_ts: int | None = None
    broken_rtp_ts: int | None = None

    try:
        with connector(ip, port, min(6.0, float(stream_timeout))) as sock:
            tls_version = sock.version() if hasattr(sock, "version") else None
            reader = BufferedRTSPReader(sock)
            cseq = [0]
            auth_state: dict[str, str] = {}
            session_id = ""
            content_base = url

            try:
                status, headers, sdp = rtsp_request(
                    sock, reader, cseq, "DESCRIBE", url, {"Accept": "application/sdp"}, auth_state, user, code
                )
                if status != 200:
                    raise CameraCaptureError(f"RTSPS DESCRIBE failed with status {status}")
                if headers.get("content-base"):
                    content_base = headers["content-base"].strip()
                sdp_info = parse_sdp(sdp, content_base)
                sps = sdp_info["sps"]
                pps = sdp_info["pps"]

                status, headers, _ = rtsp_request(
                    sock,
                    reader,
                    cseq,
                    "SETUP",
                    sdp_info["setup_uri"],
                    {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
                    auth_state,
                    user,
                    code,
                )
                if status != 200:
                    raise CameraCaptureError(f"RTSPS SETUP failed with status {status}")
                raw_sess = headers.get("session", "")
                session_id = raw_sess.split(";", 1)[0].strip()
                if not session_id:
                    raise CameraCaptureError("RTSPS SETUP succeeded without a Session ID")

                status, _, _ = rtsp_request(
                    sock,
                    reader,
                    cseq,
                    "PLAY",
                    content_base,
                    {"Session": session_id, "Range": "npt=0.000-"},
                    auth_state,
                    user,
                    code,
                )
                if status != 200:
                    raise CameraCaptureError(f"RTSPS PLAY failed with status {status}")

                rtp_state: dict[str, Any] = {"expected_seq": None, "fu_buf": None}
                deadline = time.monotonic() + float(stream_timeout)
                post_idr_deadline: float | None = None

                while True:
                    now_m = time.monotonic()
                    eff_deadline = deadline if post_idr_deadline is None else min(deadline, post_idr_deadline)
                    rem = eff_deadline - now_m
                    if rem <= 0:
                        break
                    try:
                        kind, ch, payload = reader.read_packet(timeout=rem)
                    except TimeoutError:
                        if idr_slices:
                            break
                        raise
                    if kind != "frame" or ch != 0:
                        continue

                    pkt = depacketize_h264_rtp(payload, rtp_state)
                    rtp_ts = pkt["rtp_ts"]
                    if pkt["seq_gap"]:
                        if idr_rtp_ts is not None and rtp_ts == idr_rtp_ts:
                            broken_rtp_ts = idr_rtp_ts
                            idr_slices.clear()
                            idr_rtp_ts = None
                            post_idr_deadline = None
                        elif idr_rtp_ts is not None and rtp_ts != idr_rtp_ts and idr_slices:
                            break
                        else:
                            broken_rtp_ts = rtp_ts

                    done = False
                    for nal in pkt["nals"]:
                        nt = nal[0] & 0x1F
                        if nt == 7:
                            sps = nal
                        elif nt == 8:
                            pps = nal
                        elif nt == 5:
                            if broken_rtp_ts is not None and rtp_ts == broken_rtp_ts:
                                continue
                            if idr_rtp_ts is None:
                                idr_rtp_ts = rtp_ts
                                post_idr_deadline = time.monotonic() + 0.25
                            if rtp_ts == idr_rtp_ts:
                                idr_slices.append(nal)
                            else:
                                done = True
                        elif idr_slices and rtp_ts != idr_rtp_ts and nt in (1, 9):
                            done = True
                    if done:
                        break
            finally:
                if session_id:
                    try:
                        rtsp_request(
                            sock,
                            reader,
                            cseq,
                            "TEARDOWN",
                            content_base,
                            {"Session": session_id},
                            auth_state,
                            user,
                            code,
                            timeout=2.0,
                        )
                    except Exception:
                        pass
    except CameraCaptureError:
        raise
    except Exception as exc:
        raise CameraCaptureError(redact_secrets(f"H2C RTSPS capture failed: {exc}", secrets)) from exc

    if not sps or not pps or not idr_slices:
        raise CameraCaptureError(
            f"Incomplete H.264 IDR keyframe (sps={bool(sps)}, pps={bool(pps)}, idr_slices={len(idr_slices)})"
        )
    annexb = b"".join(b"\x00\x00\x00\x01" + nal for nal in (sps, pps, *idr_slices))
    return {"annexb": annexb, "tls_version": tls_version, "idr_slices": len(idr_slices)}


def decode_annexb_via_bambu_dll(annexb: bytes) -> tuple[Image.Image, str]:
    """Decode single Annex-B IDR frame to RGB PIL.Image via Bambu Studio FFmpeg 7 DLLs."""
    if not (BAMBU_DLL_DIR / "avcodec-61.dll").is_file():
        raise CameraCaptureError("Bambu Studio avcodec-61.dll not found")
    os.add_dll_directory(str(BAMBU_DLL_DIR))
    avutil = ctypes.CDLL(str(BAMBU_DLL_DIR / "avutil-59.dll"))
    avcodec = ctypes.CDLL(str(BAMBU_DLL_DIR / "avcodec-61.dll"))
    swscale = ctypes.CDLL(str(BAMBU_DLL_DIR / "swscale-8.dll"))

    avcodec.avcodec_find_decoder_by_name.argtypes = [ctypes.c_char_p]
    avcodec.avcodec_find_decoder_by_name.restype = ctypes.c_void_p
    avcodec.avcodec_alloc_context3.argtypes = [ctypes.c_void_p]
    avcodec.avcodec_alloc_context3.restype = ctypes.c_void_p
    avcodec.avcodec_open2.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    avcodec.avcodec_open2.restype = ctypes.c_int
    avcodec.avcodec_free_context.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    avcodec.avcodec_free_context.restype = None

    avcodec.av_packet_alloc.argtypes = []
    avcodec.av_packet_alloc.restype = ctypes.c_void_p
    avcodec.av_new_packet.argtypes = [ctypes.c_void_p, ctypes.c_int]
    avcodec.av_new_packet.restype = ctypes.c_int
    avcodec.av_packet_free.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    avcodec.av_packet_free.restype = None

    avcodec.avcodec_send_packet.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    avcodec.avcodec_send_packet.restype = ctypes.c_int
    avcodec.avcodec_receive_frame.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    avcodec.avcodec_receive_frame.restype = ctypes.c_int

    avutil.av_frame_alloc.argtypes = []
    avutil.av_frame_alloc.restype = ctypes.c_void_p
    avutil.av_frame_free.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    avutil.av_frame_free.restype = None

    swscale.sws_getContext.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
    ]
    swscale.sws_getContext.restype = ctypes.c_void_p
    swscale.sws_scale.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
    ]
    swscale.sws_scale.restype = ctypes.c_int
    swscale.sws_freeContext.argtypes = [ctypes.c_void_p]
    swscale.sws_freeContext.restype = None

    codec = avcodec.avcodec_find_decoder_by_name(b"h264")
    if not codec:
        raise CameraCaptureError("avcodec-61 H.264 decoder not found")
    ctx_p = avcodec.avcodec_alloc_context3(codec)
    if not ctx_p:
        raise CameraCaptureError("avcodec_alloc_context3 failed")
    pkt_p = avcodec.av_packet_alloc()
    frame_p = avutil.av_frame_alloc()
    sws_p = None
    try:
        rc = avcodec.avcodec_open2(ctx_p, codec, None)
        if rc < 0:
            raise CameraCaptureError(f"avcodec_open2 failed: {rc}")
        rc = avcodec.av_new_packet(pkt_p, len(annexb))
        if rc < 0:
            raise CameraCaptureError(f"av_new_packet failed: {rc}")

        pkt_data_ptr = ctypes.c_uint64.from_address(pkt_p + 24).value
        pkt_size = ctypes.c_int32.from_address(pkt_p + 32).value
        if pkt_data_ptr == 0 or pkt_size != len(annexb):
            raise CameraCaptureError("AVPacket ABI mismatch")
        ctypes.memmove(pkt_data_ptr, annexb, len(annexb))

        rc = avcodec.avcodec_send_packet(ctx_p, pkt_p)
        if rc < 0:
            raise CameraCaptureError(f"avcodec_send_packet failed: {rc}")
        rc = avcodec.avcodec_receive_frame(ctx_p, frame_p)
        if rc == -11:  # EAGAIN -> flush decoder
            rc = avcodec.avcodec_send_packet(ctx_p, None)
            if rc < 0:
                raise CameraCaptureError(f"avcodec_send_packet(flush) failed: {rc}")
            rc = avcodec.avcodec_receive_frame(ctx_p, frame_p)
        if rc < 0:
            raise CameraCaptureError(f"avcodec_receive_frame failed: {rc}")

        width = ctypes.c_int32.from_address(frame_p + 104).value
        height = ctypes.c_int32.from_address(frame_p + 108).value
        pix_fmt = ctypes.c_int32.from_address(frame_p + 116).value
        if width <= 0 or height <= 0 or pix_fmt < 0:
            raise CameraCaptureError(f"Invalid decoded frame dimensions ({width}x{height}, fmt={pix_fmt})")

        AV_PIX_FMT_RGB24 = 2
        SWS_BILINEAR = 2
        sws_p = swscale.sws_getContext(width, height, pix_fmt, width, height, AV_PIX_FMT_RGB24, SWS_BILINEAR, None, None, None)
        if not sws_p:
            raise CameraCaptureError("sws_getContext failed")

        dst_stride = width * 3
        rgb_buf = (ctypes.c_uint8 * (dst_stride * height))()
        dst_ptrs = (ctypes.c_void_p * 4)(ctypes.addressof(rgb_buf), 0, 0, 0)
        dst_strides = (ctypes.c_int32 * 4)(dst_stride, 0, 0, 0)
        out_h = swscale.sws_scale(sws_p, frame_p, frame_p + 64, 0, height, dst_ptrs, dst_strides)
        if out_h != height:
            raise CameraCaptureError(f"sws_scale height mismatch ({out_h} != {height})")
        return Image.frombytes("RGB", (width, height), bytes(rgb_buf)), f"bambu-avcodec-61 (fmt={pix_fmt})"
    finally:
        if sws_p:
            swscale.sws_freeContext(sws_p)
        if frame_p:
            avutil.av_frame_free(ctypes.byref(ctypes.c_void_p(frame_p)))
        if pkt_p:
            avcodec.av_packet_free(ctypes.byref(ctypes.c_void_p(pkt_p)))
        if ctx_p:
            avcodec.avcodec_free_context(ctypes.byref(ctypes.c_void_p(ctx_p)))


def decode_annexb_via_ffmpeg_stdin(annexb: bytes) -> tuple[Image.Image, str]:
    """Decode raw Annex-B H.264 bytes via stdin pipe to PATH ffmpeg (never passing RTSP URL)."""
    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe:
        raise CameraCaptureError("ffmpeg binary not found on PATH")
    proc = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
        input=annexb,
        capture_output=True,
        timeout=30,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise CameraCaptureError("ffmpeg stdin H.264 decode failed")
    return Image.open(io.BytesIO(proc.stdout)).convert("RGB"), "ffmpeg-stdin-pipe"


def decode_annexb_via_blender(annexb: bytes) -> tuple[Image.Image, str]:
    """Fallback decoder using Blender 5.2 VSE on an ephemeral local temp file."""
    if not BLENDER_EXE.is_file():
        raise CameraCaptureError("Blender fallback executable missing")
    with tempfile.TemporaryDirectory(prefix="printlab-h2c-dec-") as tmpdir:
        tmp = Path(tmpdir)
        h264_path = tmp / "keyframe.h264"
        png_path = tmp / "frame.png"
        py_script = tmp / "decode.py"
        h264_path.write_bytes(annexb)
        py_script.write_text(
            f"""
import bpy
scene = bpy.context.scene
scene.sequence_editor_create()
scene.sequence_editor.sequences.new_movie("cam", {str(h264_path)!r}, 1, 1)
scene.render.resolution_x = 1680
scene.render.resolution_y = 1080
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.filepath = {str(png_path)!r}
scene.frame_set(1)
bpy.ops.render.render(write_still=True)
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [str(BLENDER_EXE), "--background", "--python", str(py_script)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode != 0 or not png_path.is_file():
            raise CameraCaptureError("Blender VSE H.264 fallback failed")
        return Image.open(png_path).convert("RGB"), "blender-5.2-fallback"


def decode_annexb(annexb: bytes) -> tuple[Image.Image, str]:
    """Decode H.264 Annex-B IDR bytes using local decoders without leaking secrets."""
    errors: list[str] = []
    for fn in (decode_annexb_via_bambu_dll, decode_annexb_via_ffmpeg_stdin, decode_annexb_via_blender):
        try:
            return fn(annexb)
        except Exception as exc:
            errors.append(str(exc))
    raise CameraCaptureError("All local H.264 decoders failed: " + "; ".join(errors))


def resolve_project_dir(workspace_root: Path, project: str) -> Path:
    """Resolve an existing non-symlink project directory inside workspace_root/Project."""
    token = str(project or "").strip()
    if not token or not _VALID_PROJECT_TOKEN_RE.fullmatch(token) or token in {".", ".."}:
        raise CameraCaptureError("Invalid project identifier")
    projects_dir = workspace_root / "Project"
    if projects_dir.is_symlink() or not projects_dir.is_dir():
        raise CameraCaptureError("Workspace Project directory does not exist")
    exact: list[Path] = []
    prefixed: list[Path] = []
    for entry in sorted(projects_dir.iterdir()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        if entry.name.casefold() == token.casefold():
            exact.append(entry)
        elif entry.name.casefold().startswith((token + "-").casefold()):
            prefixed.append(entry)
    matches = exact or prefixed
    if not matches:
        raise CameraCaptureError(f"Project {token!r} not found in workspace")
    if len(matches) > 1:
        raise CameraCaptureError(f"Project identifier {token!r} is ambiguous")
    return matches[0]


def validate_label(label: str | None, default_label: str) -> str:
    clean = (label if label is not None else default_label).strip()
    if not clean or clean in {".", ".."} or not _VALID_LABEL_RE.fullmatch(clean):
        raise CameraCaptureError("Label must match [A-Za-z0-9._-] (1-64 chars) without path separators")
    return clean


def resolve_output_path(
    *,
    mode: str,
    workspace_root: Path,
    runtime_root: Path,
    project: str | None = None,
    subdir: str = "review",
    label: str | None = None,
    output: Path | str | None = None,
    now_dt: dt.datetime | None = None,
) -> Path:
    """Resolve a safe, non-overwriting PNG destination path."""
    if mode not in {"bed-check", "photo"}:
        raise CameraCaptureError(f"Unsupported capture mode: {mode}")
    if subdir not in _SUBDIR_MAP:
        raise CameraCaptureError(f"Unsupported project subdir: {subdir}")
    clean_label = validate_label(label, mode)
    stamp = (now_dt or dt.datetime.now().astimezone()).strftime("%Y%m%d-%H%M%S")

    if output is not None:
        out = Path(output).expanduser()
        if out.suffix.lower() != ".png":
            raise CameraCaptureError("Explicit --output path must end with .png")
        if out.parent.is_symlink() or out.is_symlink():
            raise CameraCaptureError("Refusing symlink in output destination")
        out = out.resolve()
    elif project:
        pdir = resolve_project_dir(workspace_root, project)
        dest_dir = pdir / _SUBDIR_MAP[subdir]
        out = dest_dir / f"h2c-{mode}-{stamp}-{clean_label}.png"
    else:
        default_folder = "camera-checks" if mode == "bed-check" else "camera-photos"
        dest_dir = runtime_root / default_folder
        out = dest_dir / f"h2c-{mode}-{stamp}-{clean_label}.png"

    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Refusing to overwrite existing snapshot: {out}")
    return out


def crop_paths_for(snapshot_path: Path) -> tuple[Path, Path]:
    return (
        snapshot_path.with_name(f"{snapshot_path.stem}-crop-center-back.png"),
        snapshot_path.with_name(f"{snapshot_path.stem}-crop-front.png"),
    )


def generate_bed_crops(img: Image.Image, snapshot_path: Path) -> list[str]:
    """Generate center-back and front zoomed crops without overwriting existing files."""
    center_back, front = crop_paths_for(snapshot_path)
    for target in (center_back, front):
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Refusing to overwrite existing crop image: {target}")
    w, h = img.size
    center_box = (
        int(w * 450 / 1680),
        int(h * 380 / 1080),
        int(w * 1500 / 1680),
        int(h * 800 / 1080),
    )
    front_box = (
        int(w * 100 / 1680),
        int(h * 550 / 1080),
        int(w * 1500 / 1680),
        h,
    )
    center_back.parent.mkdir(parents=True, exist_ok=True)
    img.crop(center_box).save(center_back, format="PNG")
    img.crop(front_box).save(front, format="PNG")
    return [str(center_back), str(front)]


def compute_mean_luma(img: Image.Image) -> float:
    total = max(1, img.width * img.height)
    hist = img.convert("L").histogram()
    return round(sum(i * hist[i] for i in range(256)) / total, 2)


def run_capture(
    *,
    mode: str = "bed-check",
    project: str | None = None,
    subdir: str = "review",
    label: str | None = None,
    output: Path | str | None = None,
    crops: bool | None = None,
    probe_only: bool = False,
    timeout: float = 10.0,
    creds_path: Path | str | None = None,
    connect_fn: Callable[[str, int, float], Any] | None = None,
    decoder_fn: Callable[[bytes], tuple[Image.Image, str]] | None = None,
    now_dt: dt.datetime | None = None,
) -> dict[str, Any]:
    """Execute read-only H2C camera probe or capture workflow."""
    creds = load_credentials(creds_path)
    secrets = creds["secrets"]
    try:
        if probe_only:
            return probe_rtsp(creds, timeout=min(6.0, float(timeout)), connect_fn=connect_fn)

        ws_root = resolve_workspace_root()
        rt_root = resolve_runtime_root()
        snapshot_path = resolve_output_path(
            mode=mode,
            workspace_root=ws_root,
            runtime_root=rt_root,
            project=project,
            subdir=subdir,
            label=label,
            output=output,
            now_dt=now_dt,
        )
        want_crops = (mode == "bed-check") if crops is None else bool(crops)
        if want_crops:
            for crop_target in crop_paths_for(snapshot_path):
                if crop_target.exists() or crop_target.is_symlink():
                    raise FileExistsError(f"Refusing to overwrite existing crop image: {crop_target}")

        stream_res = capture_h264_idr(creds, stream_timeout=timeout, connect_fn=connect_fn)
        img, decoder_used = (decoder_fn or decode_annexb)(stream_res["annexb"])
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(snapshot_path, format="PNG")
        crop_files = generate_bed_crops(img, snapshot_path) if want_crops else []
        mean_luma = compute_mean_luma(img)
        return {
            "ok": True,
            "readonly": True,
            "mode": mode,
            "captured_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "tls_version": stream_res.get("tls_version"),
            "decoder": decoder_used,
            "annexb_bytes": len(stream_res["annexb"]),
            "width": img.width,
            "height": img.height,
            "mean_luma": mean_luma,
            "low_light_warning": mean_luma < LOW_LIGHT_LUMA_THRESHOLD,
            "snapshot_path": str(snapshot_path),
            "png_bytes": snapshot_path.stat().st_size,
            "crops": crop_files,
            "camera_blind_spots": CAMERA_BLIND_SPOTS,
        }
    except FileExistsError as exc:
        raise FileExistsError(redact_secrets(str(exc), secrets)) from exc
    except Exception as exc:
        raise CameraCaptureError(redact_secrets(str(exc), secrets)) from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="capture_h2c_camera",
        description="Read-only Bambu Lab H2C RTSPS camera snapshot tool for pre-print bed checks and physical print photos.",
    )
    p.add_argument("--mode", choices=["bed-check", "photo"], default="bed-check")
    p.add_argument("--project", help="Project ID or directory name inside active PrintLab workspace")
    p.add_argument("--subdir", choices=["review", "preview", "makerworld"], default="review")
    p.add_argument("--label", help="Safe filename label matching [A-Za-z0-9._-]+")
    p.add_argument("--output", help="Explicit non-existing .png destination path (refuses overwrite)")
    crop_group = p.add_mutually_exclusive_group()
    crop_group.add_argument("--crops", dest="crops", action="store_true", default=None, help="Generate bed crops")
    crop_group.add_argument("--no-crops", dest="crops", action="store_false", help="Skip bed crops")
    p.add_argument("--probe-only", action="store_true", help="Read-only RTSPS DESCRIBE check without capturing an image")
    p.add_argument("--timeout", type=float, default=10.0, help="RTSPS timeout in seconds (default 10.0)")
    p.add_argument("--creds", help="Optional override path to h2c-lan.json")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    secrets: tuple[str | None, ...] = ()
    try:
        creds = load_credentials(args.creds)
        secrets = creds["secrets"]
        result = run_capture(
            mode=args.mode,
            project=args.project,
            subdir=args.subdir,
            label=args.label,
            output=args.output,
            crops=args.crops,
            probe_only=args.probe_only,
            timeout=args.timeout,
            creds_path=args.creds,
        )
        print(redact_secrets(json.dumps(result, ensure_ascii=False, indent=2), secrets))
        return 0
    except Exception as exc:
        print(redact_secrets(json.dumps({"ok": False, "readonly": True, "error": str(exc)}, ensure_ascii=False, indent=2), secrets))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
