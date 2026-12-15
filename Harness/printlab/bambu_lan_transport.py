"""Pure Python stdlib Implicit FTPS (990) and MQTTS (8883) transport for Bambu Lab LAN Direct.

Zero third-party dependencies, zero persistent daemon, and strict secret redaction.
"""
from __future__ import annotations

from collections import deque
import ftplib
import hashlib
import json
from pathlib import Path
import posixpath
import socket
import ssl
import struct
import time
from typing import Any, Callable, Iterable
import uuid


MAX_PACKET_BYTES = 4 * 1024 * 1024
ALLOWED_REMOTE_DIRS = ("/", "/cache")
AUTHORIZATION_ERROR_CODES = range(0x05024007, 0x0502400C)
COMMAND_VERIFICATION_HMS_ATTR = 0x05000500
COMMAND_VERIFICATION_HMS_CODE = 0x00010007


class LanTransportError(RuntimeError):
    """Transport failure whose message is redacted of LAN IP and access code."""

    def __init__(self, message: str, *, stage: str | None = None, code: str | None = None):
        super().__init__(message)
        self.stage = stage
        self.code = code


def redact_secrets(text: str, secrets: Iterable[str | None] = ()) -> str:
    """Replace any non-empty sensitive literal (IP, access_code) with [REDACTED]."""
    out = str(text)
    for item in secrets:
        if isinstance(item, str) and item.strip():
            out = out.replace(item.strip(), "[REDACTED]")
    return out


def _raise_redacted(
    exc: BaseException | str,
    secrets: Iterable[str | None],
    *,
    stage: str | None = None,
    code: str | None = None,
) -> None:
    msg = redact_secrets(str(exc), secrets)
    raise LanTransportError(msg, stage=stage, code=code) from (exc if isinstance(exc, BaseException) else None)


def encode_remaining_length(length: int) -> bytes:
    """Encode an MQTT 3.1.1 Remaining Length integer (1-4 bytes)."""
    if type(length) is not int or length < 0 or length > 268_435_455:
        raise ValueError("Invalid MQTT remaining length")
    encoded = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length > 0:
            byte |= 0x80
        encoded.append(byte)
        if length == 0:
            return bytes(encoded)


def decode_remaining_length(read_byte: Callable[[], int]) -> int:
    """Decode an MQTT 3.1.1 Remaining Length field up to MAX_PACKET_BYTES."""
    multiplier = 1
    value = 0
    for _ in range(4):
        encoded_byte = read_byte()
        value += (encoded_byte & 0x7F) * multiplier
        if value > MAX_PACKET_BYTES:
            raise LanTransportError(f"MQTT packet exceeds maximum allowed size ({MAX_PACKET_BYTES} bytes)", stage="mqtt_decode")
        if (encoded_byte & 0x80) == 0:
            return value
        multiplier *= 128
    raise LanTransportError("Malformed MQTT remaining length", stage="mqtt_decode")


def encode_utf8(text: str) -> bytes:
    """Encode an MQTT length-prefixed UTF-8 string."""
    raw = text.encode("utf-8")
    if len(raw) > 65535:
        raise ValueError("MQTT UTF-8 string exceeds 65535 bytes")
    return struct.pack("!H", len(raw)) + raw


def build_connect_packet(
    client_id: str,
    username: str | None = None,
    password: str | None = None,
    *,
    keepalive: int = 60,
) -> bytes:
    """Build an MQTT 3.1.1 CONNECT packet."""
    flags = 0x02  # Clean Session
    payload = bytearray(encode_utf8(client_id))
    if username is not None:
        flags |= 0x80
        payload.extend(encode_utf8(username))
    if password is not None:
        flags |= 0x40
        payload.extend(encode_utf8(password))
    var_header = b"\x00\x04MQTT\x04" + bytes([flags]) + struct.pack("!H", keepalive)
    body = var_header + bytes(payload)
    return b"\x10" + encode_remaining_length(len(body)) + body


def build_subscribe_packet(packet_id: int, topic: str, qos: int = 0) -> bytes:
    """Build an MQTT 3.1.1 SUBSCRIBE packet."""
    body = struct.pack("!H", packet_id) + encode_utf8(topic) + bytes([qos & 0x03])
    return b"\x82" + encode_remaining_length(len(body)) + body


def build_publish_packet(
    topic: str,
    payload_bytes: bytes,
    *,
    qos: int = 0,
    packet_id: int | None = None,
    retain: bool = False,
    dup: bool = False,
) -> bytes:
    """Build an MQTT 3.1.1 PUBLISH packet."""
    if qos not in (0, 1):
        raise ValueError("Only QoS 0 and 1 are supported")
    if qos == 1 and (type(packet_id) is not int or not 1 <= packet_id <= 65535):
        raise ValueError("QoS 1 PUBLISH requires packet_id in 1..65535")
    header_byte = 0x30 | (0x08 if dup else 0) | ((qos & 0x03) << 1) | (0x01 if retain else 0)
    body = bytearray(encode_utf8(topic))
    if qos > 0:
        body.extend(struct.pack("!H", packet_id))
    body.extend(payload_bytes)
    return bytes([header_byte]) + encode_remaining_length(len(body)) + bytes(body)


def build_puback_packet(packet_id: int) -> bytes:
    """Build an MQTT 3.1.1 PUBACK packet."""
    return b"\x40\x02" + struct.pack("!H", packet_id)


def build_pingreq_packet() -> bytes:
    return b"\xC0\x00"


def build_pingresp_packet() -> bytes:
    return b"\xD0\x00"


def build_disconnect_packet() -> bytes:
    return b"\xE0\x00"


def parse_publish_packet(flags: int, body: bytes) -> tuple[str, int | None, bytes]:
    """Decode topic, optional QoS packet_id, and payload bytes from an MQTT PUBLISH body."""
    if len(body) < 2:
        raise LanTransportError("Truncated MQTT PUBLISH topic length", stage="mqtt_decode")
    topic_len = struct.unpack("!H", body[:2])[0]
    pos = 2 + topic_len
    if len(body) < pos:
        raise LanTransportError("Truncated MQTT PUBLISH topic", stage="mqtt_decode")
    topic = body[2:pos].decode("utf-8", errors="replace")
    qos = (flags >> 1) & 0x03
    packet_id = None
    if qos > 0:
        if len(body) < pos + 2:
            raise LanTransportError("Truncated MQTT PUBLISH packet identifier", stage="mqtt_decode")
        packet_id = struct.unpack("!H", body[pos:pos + 2])[0]
        pos += 2
    return topic, packet_id, body[pos:]


def merge_print_report(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge incremental Bambu `push_status` print dictionaries without erasing nested snapshots."""
    merged: dict[str, Any] = {k: v for k, v in base.items()}
    for key, value in patch.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = merge_print_report(existing, value)
        else:
            merged[key] = value
    return merged


def _default_ssl_context(*, maximum_version: ssl.TLSVersion | None = None) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    if maximum_version is not None:
        ctx.maximum_version = maximum_version
    return ctx


def _parse_int_like(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text, 16) if text.lower().startswith("0x") else int(text)
        except ValueError:
            return None
    return None


def _hms_key(entry: Any) -> str | None:
    if not isinstance(entry, dict):
        return None
    attr = _parse_int_like(entry.get("attr"))
    code = _parse_int_like(entry.get("code"))
    if attr is None or code is None:
        return None
    return f"hms:{attr}:{code}"


class MQTTSClient:
    """Minimal pure-stdlib MQTT 3.1.1 over TLS client tailored to Bambu LAN port 8883."""

    def __init__(
        self,
        host: str,
        port: int = 8883,
        username: str = "bblp",
        access_code: str = "",
        serial: str = "",
        *,
        timeout: float = 10.0,
        ssl_context: ssl.SSLContext | None = None,
        socket_factory: Callable[..., Any] | None = None,
    ):
        self.host = host
        self.port = int(port)
        self.username = username
        self.access_code = access_code
        self.serial = serial
        self.timeout = float(timeout)
        self.ssl_context = ssl_context or _default_ssl_context()
        self.socket_factory = socket_factory
        self.sock: Any = None
        self.tls_version: str | None = None
        self.cipher: tuple[Any, ...] | None = None
        self._packet_id = 0
        self._inbox: deque[tuple[str, dict[str, Any], int]] = deque()
        self._secrets = (self.host, self.access_code)

    def __enter__(self) -> "MQTTSClient":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _next_packet_id(self) -> int:
        self._packet_id = (self._packet_id % 65535) + 1
        return self._packet_id

    def _remaining(self, deadline: float) -> float:
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise TimeoutError("MQTTS operation timed out")
        return rem

    def _recv_exact(self, length: int, deadline: float) -> bytes:
        buf = bytearray()
        while len(buf) < length:
            rem = self._remaining(deadline)
            if hasattr(self.sock, "settimeout"):
                self.sock.settimeout(min(self.timeout, max(0.05, rem)))
            chunk = self.sock.recv(length - len(buf))
            if not chunk:
                raise LanTransportError("MQTTS peer closed connection", stage="mqtt_read")
            buf.extend(chunk)
        return bytes(buf)

    def _read_packet(self, deadline: float) -> tuple[int, int, bytes]:
        first = self._recv_exact(1, deadline)[0]
        ptype = (first >> 4) & 0x0F
        flags = first & 0x0F
        remaining_len = decode_remaining_length(lambda: self._recv_exact(1, deadline)[0])
        body = self._recv_exact(remaining_len, deadline) if remaining_len else b""
        return ptype, flags, body

    def _handle_incoming(self, ptype: int, flags: int, body: bytes) -> tuple[str, dict[str, Any], int] | None:
        if ptype == 3:  # PUBLISH
            topic, pid, payload = parse_publish_packet(flags, body)
            if pid is not None:
                self.sock.sendall(build_puback_packet(pid))
            try:
                parsed = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                parsed = {}
            if not isinstance(parsed, dict):
                parsed = {}
            return topic, parsed, len(payload)
        if ptype == 12:  # PINGREQ
            self.sock.sendall(build_pingresp_packet())
        return None

    def connect(self) -> None:
        if self.sock is not None:
            return
        try:
            if self.socket_factory is not None:
                raw = self.socket_factory((self.host, self.port), timeout=self.timeout)
            else:
                raw = socket.create_connection((self.host, self.port), timeout=self.timeout)
            if hasattr(raw, "settimeout"):
                raw.settimeout(self.timeout)
            wrapped = self.ssl_context.wrap_socket(raw, server_hostname=self.host) if self.ssl_context is not None else raw
            self.sock = wrapped
            self.tls_version = wrapped.version() if hasattr(wrapped, "version") else None
            self.cipher = wrapped.cipher() if hasattr(wrapped, "cipher") else None
            client_id = f"printlab-{uuid.uuid4().hex[:12]}"
            self.sock.sendall(build_connect_packet(client_id, self.username, self.access_code))
            deadline = time.monotonic() + self.timeout
            ptype, _flags, body = self._read_packet(deadline)
            if ptype != 2 or len(body) != 2:
                raise LanTransportError("Unexpected packet instead of MQTT CONNACK", stage="mqtt_connect")
            rc = body[1]
            if rc != 0:
                raise LanTransportError(f"MQTT broker refused connection (rc={rc})", stage="mqtt_connect", code=f"connack_{rc}")
        except LanTransportError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            _raise_redacted(exc, self._secrets, stage="mqtt_connect")

    def subscribe_report(self) -> list[int]:
        if self.sock is None:
            raise LanTransportError("MQTTS client is not connected", stage="mqtt_subscribe")
        topic = f"device/{self.serial}/report"
        pid = self._next_packet_id()
        deadline = time.monotonic() + self.timeout
        try:
            self.sock.sendall(build_subscribe_packet(pid, topic, qos=0))
            while True:
                ptype, flags, body = self._read_packet(deadline)
                if ptype == 9:  # SUBACK
                    if len(body) < 3 or struct.unpack("!H", body[:2])[0] != pid:
                        raise LanTransportError("Invalid MQTT SUBACK packet", stage="mqtt_subscribe")
                    rcs = list(body[2:])
                    if any(rc == 0x80 for rc in rcs):
                        raise LanTransportError(f"MQTT subscribe rejected ({rcs})", stage="mqtt_subscribe")
                    return rcs
                msg = self._handle_incoming(ptype, flags, body)
                if msg is not None:
                    self._inbox.append(msg)
        except LanTransportError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            _raise_redacted(exc, self._secrets, stage="mqtt_subscribe")

    def publish_json(self, topic: str, payload: dict[str, Any], *, qos: int = 0, ack_timeout: float = 10.0) -> None:
        if self.sock is None:
            raise LanTransportError("MQTTS client is not connected", stage="mqtt_publish")
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        pid = self._next_packet_id() if qos == 1 else None
        packet = build_publish_packet(topic, encoded, qos=qos, packet_id=pid)
        try:
            if qos == 0:
                self.sock.sendall(packet)
                return
            deadline = time.monotonic() + ack_timeout
            self.sock.sendall(packet)
            while True:
                ptype, flags, body = self._read_packet(deadline)
                if ptype == 4 and len(body) == 2 and struct.unpack("!H", body)[0] == pid:
                    return
                msg = self._handle_incoming(ptype, flags, body)
                if msg is not None:
                    self._inbox.append(msg)
        except LanTransportError:
            self.close()
            raise
        except Exception as exc:
            # Close immediately on QoS 1 publish/ack timeout or socket error so nothing retries silently.
            self.close()
            _raise_redacted(exc, self._secrets, stage="mqtt_publish_ack" if qos == 1 else "mqtt_publish")

    def read_message(self, timeout: float | None = None) -> tuple[str, dict[str, Any], int]:
        if self._inbox:
            return self._inbox.popleft()
        if self.sock is None:
            raise LanTransportError("MQTTS client is not connected", stage="mqtt_read")
        deadline = time.monotonic() + (self.timeout if timeout is None else float(timeout))
        try:
            while True:
                ptype, flags, body = self._read_packet(deadline)
                msg = self._handle_incoming(ptype, flags, body)
                if msg is not None:
                    return msg
        except LanTransportError:
            raise
        except Exception as exc:
            _raise_redacted(exc, self._secrets, stage="mqtt_read")

    def fetch_snapshot(self, timeout: float = 8.0, version_grace: float = 1.5) -> dict[str, Any]:
        """Read-only telemetry fetch: sends only `pushall` and `get_version`."""
        own_conn = self.sock is None
        if own_conn:
            self.connect()
            self.subscribe_report()
        raw_print: dict[str, Any] = {}
        info_modules: list[dict[str, Any]] | None = None
        packets_received = 0
        max_payload_bytes = 0
        requested_at = time.time()
        received_at: float | None = None
        core_ready_at: float | None = None
        deadline = time.monotonic() + float(timeout)
        report_topic = f"device/{self.serial}/report"
        request_topic = f"device/{self.serial}/request"
        try:
            self.publish_json(request_topic, {"pushing": {"sequence_id": "100", "command": "pushall", "version": 1, "push_target": 1}})
            self.publish_json(request_topic, {"info": {"sequence_id": "101", "command": "get_version"}})
            while True:
                effective_deadline = deadline if core_ready_at is None else min(deadline, core_ready_at + version_grace)
                rem = effective_deadline - time.monotonic()
                if rem <= 0:
                    break
                try:
                    topic, parsed, size = self.read_message(timeout=rem)
                except LanTransportError:
                    if core_ready_at is not None:
                        break
                    raise
                if topic != report_topic:
                    continue
                packets_received += 1
                max_payload_bytes = max(max_payload_bytes, size)
                if isinstance(parsed.get("print"), dict):
                    raw_print = merge_print_report(raw_print, parsed["print"])
                    received_at = time.time()
                info_obj = parsed.get("info")
                if isinstance(info_obj, dict) and info_obj.get("command") == "get_version" and isinstance(info_obj.get("module"), list):
                    info_modules = info_obj["module"]
                has_core = (
                    isinstance(raw_print.get("gcode_state"), str)
                    and "print_error" in raw_print
                    and isinstance(raw_print.get("hms"), list)
                    and (isinstance(raw_print.get("ams"), dict) or isinstance(raw_print.get("device"), dict))
                )
                if has_core and core_ready_at is None:
                    core_ready_at = time.monotonic()
                if has_core and info_modules is not None:
                    break
            if core_ready_at is None or received_at is None:
                raise LanTransportError("Timed out waiting for a complete H2C MQTTS status report", stage="mqtt_snapshot")
            return {
                "raw_print": raw_print,
                "info_modules": info_modules or [],
                "requested_at": requested_at,
                "received_at": received_at,
                "packets_received": packets_received,
                "max_payload_bytes": max_payload_bytes,
                "tls_version": self.tls_version,
                "cipher": self.cipher,
            }
        finally:
            if own_conn:
                self.close()

    def publish_and_watch(
        self,
        payload: dict[str, Any],
        *,
        sequence_id: str,
        expected_subtask_names: Iterable[str],
        expected_task_id: str,
        known_hms_keys: Iterable[str] = (),
        watch_timeout: float = 10.0,
        ack_timeout: float = 10.0,
    ) -> dict[str, Any]:
        """Publish `project_file` once with QoS 1, then observe acceptance, refusal, or timeout."""
        own_conn = self.sock is None
        if own_conn:
            self.connect()
            self.subscribe_report()
        expected_names = {name for name in expected_subtask_names if isinstance(name, str) and name}
        known_keys = set(known_hms_keys)
        request_topic = f"device/{self.serial}/request"
        report_topic = f"device/{self.serial}/report"
        raw_print: dict[str, Any] = {}

        def judge(msg: dict[str, Any]) -> tuple[str, dict[str, Any] | None] | None:
            print_obj = msg.get("print")
            if not isinstance(print_obj, dict):
                return None
            if print_obj.get("command") == "project_file" and str(print_obj.get("sequence_id") or "") in {"", "0", str(sequence_id)}:
                err_code = _parse_int_like(print_obj.get("err_code")) or 0
                result_str = str(print_obj.get("result") or "").strip()
                reason_str = str(print_obj.get("reason") or "").strip()
                if err_code != 0 or (result_str and result_str.lower() != "success"):
                    u32 = err_code & 0xFFFFFFFF
                    return "rejected", {
                        "command": "project_file",
                        "sequence_id": str(sequence_id),
                        "err_code": err_code,
                        "err_code_hex": f"0x{u32:08X}",
                        "result": result_str or "fail",
                        "reason": reason_str,
                        "is_authorization_refusal": u32 in AUTHORIZATION_ERROR_CODES,
                    }
            hms_list = print_obj.get("hms")
            if isinstance(hms_list, list):
                for entry in hms_list:
                    key = _hms_key(entry)
                    attr = _parse_int_like(entry.get("attr")) if isinstance(entry, dict) else None
                    code = _parse_int_like(entry.get("code")) if isinstance(entry, dict) else None
                    if (
                        attr == COMMAND_VERIFICATION_HMS_ATTR
                        and code == COMMAND_VERIFICATION_HMS_CODE
                        and key not in known_keys
                    ):
                        return "rejected", {
                            "command": "project_file",
                            "sequence_id": str(sequence_id),
                            "hms_hex": "0500-0500-0001-0007",
                            "reason": "Printer reported HMS 0500-0500-0001-0007 (command verification failed)",
                            "is_authorization_refusal": True,
                        }
            state = str(raw_print.get("gcode_state") or "").upper()
            subtask = str(raw_print.get("subtask_name") or "").strip()
            task_id = str(raw_print.get("task_id") or "").strip()
            lan_task_id = str(raw_print.get("lan_task_id") or "").strip()
            task_matches = (
                (subtask and subtask in expected_names)
                or (expected_task_id and (task_id == str(expected_task_id) or lan_task_id == str(expected_task_id)))
            )
            if state in {"PREPARE", "SLICING", "RUNNING"} and task_matches:
                return "started", None
            return None

        try:
            self.publish_json(request_topic, payload, qos=1, ack_timeout=ack_timeout)
            deadline = time.monotonic() + float(watch_timeout)
            verdict: str | None = None
            rejection: dict[str, Any] | None = None
            while time.monotonic() < deadline:
                rem = deadline - time.monotonic()
                try:
                    topic, parsed, _size = self.read_message(timeout=rem)
                except LanTransportError:
                    break
                if topic != report_topic:
                    continue
                if isinstance(parsed.get("print"), dict):
                    raw_print = merge_print_report(raw_print, parsed["print"])
                judged = judge(parsed)
                if judged is not None:
                    verdict, rejection = judged
                    break
            if verdict is None and self.sock is not None:
                # One read-only pushall probe if the window elapsed silently.
                try:
                    self.publish_json(request_topic, {"pushing": {"sequence_id": "102", "command": "pushall", "version": 1, "push_target": 1}})
                    fallback_deadline = time.monotonic() + min(3.0, float(watch_timeout))
                    while time.monotonic() < fallback_deadline:
                        topic, parsed, _size = self.read_message(timeout=max(0.1, fallback_deadline - time.monotonic()))
                        if topic != report_topic:
                            continue
                        if isinstance(parsed.get("print"), dict):
                            raw_print = merge_print_report(raw_print, parsed["print"])
                        judged = judge(parsed)
                        if judged is not None:
                            verdict, rejection = judged
                            break
                except LanTransportError:
                    pass
            return {
                "verdict": verdict or "unconfirmed",
                "raw_print": raw_print,
                "firmware_rejection": rejection,
                "observed_at": time.time(),
            }
        finally:
            if own_conn:
                self.close()

    def close(self) -> None:
        sock = self.sock
        self.sock = None
        if sock is None:
            return
        try:
            sock.sendall(build_disconnect_packet())
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass


def normalize_remote_path(remote_dir: str, filename: str) -> str:
    """Validate FTPS destination directory (`/` or `/cache`) and basename."""
    clean_dir = "/" if remote_dir in ("", "/") else remote_dir.rstrip("/")
    if clean_dir not in ALLOWED_REMOTE_DIRS:
        raise LanTransportError("FTPS remote directory must be '/' or '/cache'", stage="ftps_path")
    if (
        not isinstance(filename, str)
        or not filename
        or "/" in filename
        or "\\" in filename
        or ".." in filename
        or any(ord(ch) < 32 for ch in filename)
    ):
        raise LanTransportError("Invalid FTPS remote filename", stage="ftps_path")
    return posixpath.join(clean_dir, filename)


class ImplicitFTPSClient(ftplib.FTP_TLS):
    """Pure-stdlib Implicit FTPS (port 990) client for Bambu vsFTPd 3.0.5."""

    def __init__(
        self,
        host: str,
        port: int = 990,
        username: str = "bblp",
        access_code: str = "",
        *,
        timeout: float = 15.0,
        ssl_context: ssl.SSLContext | None = None,
    ):
        # TLS 1.2 avoids vsFTPd 3.0.5 TLS 1.3 async session-ticket races on data sockets.
        ctx = ssl_context or _default_ssl_context(maximum_version=ssl.TLSVersion.TLSv1_2)
        super().__init__(context=ctx)
        self.host = host
        self.port = int(port)
        self._username = username
        self._access_code = access_code
        self.timeout = float(timeout)
        self._secrets = (self.host, self._access_code)
        self.tls_version: str | None = None
        self.cipher: tuple[Any, ...] | None = None

    def connect(self, host: str = "", port: int = 0, timeout: float = -999, source_address=None) -> str:
        target_host = host or self.host
        target_port = int(port or self.port)
        target_timeout = self.timeout if timeout == -999 else float(timeout)
        try:
            self.host = target_host
            self.port = target_port
            self.timeout = target_timeout
            raw_sock = socket.create_connection((target_host, target_port), target_timeout, source_address=source_address)
            self.af = raw_sock.family
            self.sock = self.context.wrap_socket(raw_sock, server_hostname=target_host)
            self.tls_version = self.sock.version() if hasattr(self.sock, "version") else None
            self.cipher = self.sock.cipher() if hasattr(self.sock, "cipher") else None
            self.file = self.sock.makefile("r", encoding=self.encoding)
            self.welcome = self.getresp()
            return self.welcome
        except Exception as exc:
            self.close()
            _raise_redacted(exc, self._secrets, stage="ftps_connect")

    def ntransfercmd(self, cmd: str, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            session = getattr(self.sock, "session", None)
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=session)
        return conn, size

    def open(self) -> dict[str, Any]:
        try:
            welcome = self.connect()
            login_resp = self.login(self._username, self._access_code, secure=False)
            prot_resp = self.prot_p()
            return {
                "welcome": welcome,
                "login_resp": login_resp,
                "prot_p_resp": prot_resp,
                "tls_version": self.tls_version,
                "cipher": self.cipher,
            }
        except LanTransportError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            _raise_redacted(exc, self._secrets, stage="ftps_login")

    def list_dir(self, remote_dir: str = "/") -> list[str]:
        clean_dir = "/" if remote_dir in ("", "/") else remote_dir.rstrip("/")
        if clean_dir not in ALLOWED_REMOTE_DIRS:
            raise LanTransportError("FTPS remote directory must be '/' or '/cache'", stage="ftps_list")
        try:
            entries = self.nlst(clean_dir)
        except ftplib.error_perm as exc:
            if str(exc).startswith("550"):
                return []
            _raise_redacted(exc, self._secrets, stage="ftps_list")
        except Exception as exc:
            _raise_redacted(exc, self._secrets, stage="ftps_list")
        return [posixpath.basename(item.rstrip("/")) for item in entries if item and item.rstrip("/")]

    def upload_file(
        self,
        local_path: Path | str,
        remote_path: str,
        *,
        expected_sha256: str | None = None,
        blocksize: int = 32768,
    ) -> dict[str, Any]:
        """Upload once without overwriting any existing remote entry."""
        src = Path(local_path)
        if not src.is_file():
            raise LanTransportError("Local slice artifact is missing before FTPS upload", stage="ftps_upload")
        parent = posixpath.dirname(remote_path) or "/"
        basename = posixpath.basename(remote_path)
        if normalize_remote_path(parent, basename) != remote_path:
            raise LanTransportError("Invalid FTPS upload destination", stage="ftps_upload")
        existing = self.list_dir(parent)
        if any(name.casefold() == basename.casefold() for name in existing):
            raise LanTransportError(
                f"Refusing to overwrite existing printer file {remote_path}",
                stage="ftps_exists",
                code="remote_file_exists",
            )
        digest = hashlib.sha256()
        with src.open("rb") as fp:
            for chunk in iter(lambda: fp.read(1024 * 1024), b""):
                digest.update(chunk)
        actual_sha = digest.hexdigest()
        if expected_sha256 is not None and actual_sha != expected_sha256:
            raise LanTransportError("Local artifact SHA-256 changed before FTPS upload", stage="ftps_upload")
        expected_size = src.stat().st_size
        try:
            self.voidcmd("TYPE I")
            with self.transfercmd(f"STOR {remote_path}") as conn:
                try:
                    with src.open("rb") as fp:
                        while chunk := fp.read(blocksize):
                            conn.sendall(chunk)
                finally:
                    if isinstance(conn, ssl.SSLSocket):
                        try:
                            conn.unwrap()
                        except (ssl.SSLError, OSError):
                            pass
            resp = self.voidresp()
            after = self.list_dir(parent)
            if not any(name == basename for name in after):
                raise LanTransportError(f"Uploaded file {remote_path} not visible in directory listing", stage="ftps_verify")
            remote_size = None
            try:
                remote_size = self.size(remote_path)
            except Exception:
                remote_size = None
            if remote_size is not None and remote_size != expected_size:
                raise LanTransportError(
                    f"Uploaded file size mismatch on printer ({remote_size} != {expected_size})",
                    stage="ftps_verify",
                )
            return {
                "remote_path": remote_path,
                "bytes_sent": expected_size,
                "remote_size": remote_size,
                "stor_resp": resp,
                "sha256": actual_sha,
            }
        except LanTransportError:
            raise
        except Exception as exc:
            _raise_redacted(exc, self._secrets, stage="ftps_upload")

    def close(self) -> None:
        try:
            if self.sock is not None:
                try:
                    self.quit()
                except Exception:
                    pass
        finally:
            try:
                super().close()
            except Exception:
                pass
