"""Bambu Lab H2C LAN Direct workflow (pure stdlib MQTTS 8883 + Implicit FTPS 990).

Provides read-only status/probe, offline dual audit, single-attempt FTPS/MQTTS
dispatch with durable non-retryable receipts, and exact-task reconciliation.
Never logs, writes, or emits the LAN IP or access_code.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import json
import math
from pathlib import Path
import re
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Callable

from . import bambuddy, core, inspection, machine_profiles, materials, slicer_guard
from .bambu_lan_transport import (
    ALLOWED_REMOTE_DIRS,
    ImplicitFTPSClient,
    LanTransportError,
    MQTTSClient,
    normalize_remote_path,
    redact_secrets,
)


CREDENTIALS_REL = "private/h2c-lan.json"
DEFAULT_MQTT_PORT = 8883
DEFAULT_FTPS_PORT = 990

BED_TYPE_WIRE_MAP = {
    "Textured PEI Plate": "textured_plate",
    "Cool Plate": "cool_plate",
    "Engineering Plate": "engineering_plate",
    "High Temp Plate": "hot_plate",
    "Smooth PEI Plate / High Temp Plate": "hot_plate",
    "Supertack Plate": "supertack_plate",
}

_NOZZLE_MATERIALS = {
    "00": "stainless_steel",
    "01": "hardened_steel",
    "05": "tungsten_carbide",
}
_NOZZLE_FLOWS = {
    "S": "standard",
    "A": "standard",
    "X": "standard",
    "H": "high_flow",
    "E": "high_flow",
    "U": "tpu_high_flow",
    "B": "e3d_high_flow",
}
_SERIAL_MODELS = {
    "31B": "H2C",
    "094": "H2D",
    "093": "H2S",
    "239": "H2D PRO",
    "20P": "X2D",
}
_SECRET_FIELDS = ("ip", "access_code", "username", "tag_uid", "tray_uuid", "xcam_info")


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str) and value.strip():
        try:
            parsed = float(value.strip())
            return parsed if math.isfinite(parsed) else None
        except ValueError:
            return None
    return None


def _int_value(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            return int(text, 16) if text.lower().startswith("0x") else int(text)
        except ValueError:
            return None
    return None


def _valid_host(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise core.WorkflowError("H2C LAN host IP is missing")
    text = value.strip()
    if any(ch.isspace() or ord(ch) < 32 for ch in text):
        raise core.WorkflowError("H2C LAN host address contains invalid characters")
    try:
        ipaddress.ip_address(text)
        return text
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", text):
            raise core.WorkflowError("H2C LAN host address is invalid") from None
        return text


def credentials_path() -> Path:
    """Return the protected path to Runtime/private/h2c-lan.json, rejecting symlinks."""
    rt = core.runtime_root()
    return core.safe_path(rt, CREDENTIALS_REL, require_file=False)


def load_credentials() -> dict[str, Any]:
    """Load and validate H2C LAN credentials strictly from Runtime/private/h2c-lan.json."""
    path = credentials_path()
    if not path.is_file():
        raise core.WorkflowError("H2C LAN credentials file Runtime/private/h2c-lan.json is missing")
    data = core.read_json(path)
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise core.WorkflowError("Unsupported or malformed H2C LAN credentials schema")
    model = str(data.get("model") or "").strip()
    if machine_profiles.model_id(model) != "H2C":
        raise core.WorkflowError("H2C LAN credentials model must be Bambu Lab H2C")
    serial = str(data.get("serial") or "").strip()
    if not serial or any(ch in serial for ch in "\r\n\x00"):
        raise core.WorkflowError("H2C LAN credentials serial is invalid")
    ip = _valid_host(data.get("ip"))
    username = str(data.get("username") or "").strip()
    access_code = str(data.get("access_code") or "").strip()
    if not username or not access_code:
        raise core.WorkflowError("H2C LAN credentials username or access_code is missing")
    mqtt_port = data.get("mqtt_port", DEFAULT_MQTT_PORT)
    ftps_port = data.get("ftps_port", DEFAULT_FTPS_PORT)
    for port, label in ((mqtt_port, "mqtt_port"), (ftps_port, "ftps_port")):
        if type(port) is not int or not 1 <= port <= 65535:
            raise core.WorkflowError(f"H2C LAN {label} must be an integer TCP port")
    return {
        "schema_version": 1,
        "model": model,
        "serial": serial,
        "ip": ip,
        "username": username,
        "access_code": access_code,
        "mqtt_port": mqtt_port,
        "ftps_port": ftps_port,
        "saved_at": data.get("saved_at"),
    }


def public_binding() -> dict[str, Any] | None:
    """Return non-secret H2C LAN printer identity suitable for job.json and fingerprints."""
    path = credentials_path()
    if not path.exists():
        return None
    creds = load_credentials()
    return {
        "lan_printer_model": creds["model"],
        "lan_printer_serial": creds["serial"],
        "mqtt_port": creds["mqtt_port"],
        "ftps_port": creds["ftps_port"],
    }


def is_configured() -> bool:
    return public_binding() is not None


def _secret_values(creds: dict[str, Any] | None = None) -> tuple[str, ...]:
    if creds is None:
        try:
            creds = load_credentials()
        except core.WorkflowError:
            return ()
    return tuple(str(creds[k]) for k in ("ip", "access_code") if isinstance(creds.get(k), str) and creds[k])


def parse_hms_entry(entry: Any) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    attr = _int_value(entry.get("attr"))
    code = _int_value(entry.get("code"))
    if attr is None or code is None or not (0 <= attr <= 0xFFFFFFFF and 0 <= code <= 0xFFFFFFFF):
        return None
    severity = code >> 16
    hex_code = f"{attr:08X}{code:08X}"
    label = f"HMS {hex_code[:4]}-{hex_code[4:8]}-{hex_code[8:12]}-{hex_code[12:16]}"
    return {
        "attr": attr,
        "code": code,
        "severity": severity,
        "hex": hex_code,
        "label": label,
        "actionable": severity != 4,
    }


def parse_nozzle_type(raw_type: Any) -> dict[str, str | None]:
    text = str(raw_type or "").strip()
    match = re.match(r"^H([A-Z])(\d{2})", text, re.IGNORECASE)
    if match:
        flow_char = match.group(1).upper()
        mat_code = match.group(2)
        return {
            "nozzle_type": _NOZZLE_MATERIALS.get(mat_code),
            "nozzle_flow": _NOZZLE_FLOWS.get(flow_char),
            "raw_type": text,
        }
    normalized = text.lower().replace(" ", "_")
    if normalized in {"stainless_steel", "hardened_steel", "tungsten_carbide", "brass"}:
        return {"nozzle_type": normalized, "nozzle_flow": None, "raw_type": text}
    return {"nozzle_type": None, "nozzle_flow": None, "raw_type": text or None}


def parse_active_nozzles(raw_print: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split `device.nozzle.info` into active extruder nozzles (`id < 16`) and Vortek rack nozzles (`id >= 16`)."""
    info = (raw_print.get("device") or {}).get("nozzle", {}).get("info")
    active: list[dict[str, Any]] = []
    rack: list[dict[str, Any]] = []
    seen_active: set[int] = set()
    if isinstance(info, list):
        for entry in info:
            if not isinstance(entry, dict):
                continue
            nid = _int_value(entry.get("id"))
            diameter = _number(entry.get("diameter"))
            if nid is None or nid < 0 or diameter is None or diameter <= 0:
                raise core.WorkflowError("H2C telemetry reported malformed nozzle identity or diameter")
            has_chip = str(entry.get("sn") or "").strip().upper() != "N/A"
            parsed = parse_nozzle_type(entry.get("type"))
            stat = _int_value(entry.get("stat"))
            item = {
                "id": nid,
                "nozzle_diameter": diameter,
                **parsed,
                "stat": stat,
                "has_chip": has_chip,
            }
            if nid >= 16:
                rack.append(item)
                continue
            if stat is not None:
                if (stat & 6) != 0:
                    raise core.WorkflowError(f"H2C active nozzle {nid} reports abnormal or unknown state")
                if (stat & 1) != 0 and has_chip:
                    raise core.WorkflowError(f"H2C active nozzle {nid} information is unreliable")
            if nid in seen_active:
                raise core.WorkflowError("H2C telemetry reported duplicate active nozzle indices")
            seen_active.add(nid)
            active.append(item)
    active.sort(key=lambda row: row["id"])
    rack.sort(key=lambda row: row["id"])
    return active, rack


def parse_extruders(raw_print: dict[str, Any]) -> list[dict[str, Any]]:
    info = (raw_print.get("device") or {}).get("extruder", {}).get("info")
    if not isinstance(info, list):
        return []
    result = []
    for entry in info:
        if not isinstance(entry, dict):
            continue
        eid = _int_value(entry.get("id"))
        raw_temp = _number(entry.get("temp"))
        current = None
        target = None
        if raw_temp is not None:
            int_temp = int(raw_temp)
            if int_temp > 10000:
                current = float(int_temp & 0xFFFF)
                target = float((int_temp >> 16) & 0xFFFF)
            else:
                current = float(raw_temp)
                target = 0.0
        result.append({
            "id": eid,
            "temp": current,
            "target": target,
            "hnow": _int_value(entry.get("hnow")),
            "htar": _int_value(entry.get("htar")),
            "stat": _int_value(entry.get("stat")),
        })
    result.sort(key=lambda row: (row["id"] is None, row["id"]))
    return result


def _sanitize_tray(tray: dict[str, Any], *, global_slot: int, exists: bool | None) -> dict[str, Any]:
    tid = _int_value(tray.get("id"))
    remain = _number(tray.get("remain"))
    return {
        "id": tid,
        "global_slot": global_slot,
        "tray_type": str(tray.get("tray_type") or "").strip(),
        "tray_color": str(tray.get("tray_color") or "").strip().upper(),
        "tray_sub_brands": str(tray.get("tray_sub_brands") or "").strip(),
        "tray_info_idx": str(tray.get("tray_info_idx") or "").strip(),
        "tray_id_name": str(tray.get("tray_id_name") or "").strip(),
        "remain": int(remain) if remain is not None else -1,
        "nozzle_temp_min": tray.get("nozzle_temp_min"),
        "nozzle_temp_max": tray.get("nozzle_temp_max"),
        "state": _int_value(tray.get("state")),
        "exists": exists,
    }


def _bit_is_set(bits: Any, bit_index: int) -> bool | None:
    if bits is None:
        return None
    if isinstance(bits, int):
        return bool((bits >> bit_index) & 1)
    if isinstance(bits, str) and bits.strip():
        cleaned = bits.strip().removeprefix("0x").removeprefix("0X")
        try:
            return bool((int(cleaned, 16) >> bit_index) & 1)
        except ValueError:
            return None
    return None


def decode_ams_and_trays(
    raw_print: dict[str, Any],
    info_modules: list[dict[str, Any]] | None = None,
    *,
    observed_at: str | None = None,
    fresh: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, dict[str, Any]], dict[str, Any]]:
    """Parse AMS 2 Pro (`0/1`), AMS HT (`128`), and `vir_slot` (`254/255`) while stripping UIDs."""
    ams_root = raw_print.get("ams") if isinstance(raw_print.get("ams"), dict) else {}
    root_exist_bits = ams_root.get("tray_exist_bits")
    mod_names: dict[int, str] = {}
    for mod in info_modules or ():
        if not isinstance(mod, dict):
            continue
        name = str(mod.get("name") or "")
        match = re.fullmatch(r"n3[fs]/(\d+)", name)
        if match and isinstance(mod.get("product_name"), str) and mod["product_name"].strip():
            mod_names[int(match.group(1))] = mod["product_name"].strip()

    units_out: list[dict[str, Any]] = []
    trays_by_slot: dict[int, dict[str, Any]] = {}
    slot_modules: list[dict[str, Any]] = []

    for unit in ams_root.get("ams") or []:
        if not isinstance(unit, dict):
            continue
        aid = _int_value(unit.get("id"))
        if aid is None or aid < 0:
            continue
        raw_trays = [t for t in (unit.get("tray") or []) if isinstance(t, dict)]
        is_ht = aid >= 128 or len(raw_trays) == 1
        unit_bits = unit.get("tray_exist_bits")
        unit_trays: list[dict[str, Any]] = []
        ui_slots: list[dict[str, Any]] = []
        for raw_tray in raw_trays:
            tid = _int_value(raw_tray.get("id"))
            if tid is None or tid < 0:
                continue
            global_slot = aid if aid >= 128 else aid * 4 + tid
            explicit = raw_tray.get("exists") if isinstance(raw_tray.get("exists"), bool) else None
            if explicit is None:
                if unit_bits is not None:
                    explicit = _bit_is_set(unit_bits, tid)
                elif root_exist_bits is not None:
                    bit_index = (16 + (aid - 128)) if aid >= 128 else global_slot
                    explicit = _bit_is_set(root_exist_bits, bit_index)
            sanitized = _sanitize_tray(raw_tray, global_slot=global_slot, exists=explicit)
            unit_trays.append(sanitized)
            trays_by_slot[global_slot] = sanitized

            state = materials.slot_state(sanitized)
            if state == "unknown" and sanitized["tray_type"]:
                state = "loaded"
            remain = _number(sanitized.get("remain"))
            remain_pct = remain if remain is not None and 0 <= remain <= 100 and state == "loaded" else None
            family = materials.text(sanitized.get("tray_sub_brands")) or materials.text(sanitized.get("tray_type"))
            rgba = materials.text(sanitized.get("tray_color"))
            label_item = {"brand": None, "material": family, "color_name": None, "rgba": rgba}
            ui_slots.append({
                "slot_number": 1 if is_ht else tid + 1,
                "global_slot": global_slot,
                "state": state,
                "english_label": materials.english_label(label_item) if state not in {"empty", "unknown"} else None,
                "brand": None,
                "material": family,
                "subtype": materials.text(sanitized.get("tray_sub_brands")),
                "color_name": None,
                "rgba": rgba,
                "tray_info_idx": materials.text(sanitized.get("tray_info_idx")),
                "reported_remaining_percent": remain_pct,
                "remaining_basis": "device_report" if remain_pct is not None else "unknown",
                "actual_remaining_weight": None,
                "fresh": fresh,
                "diagnostics": {"ams_id": aid, "tray_id": tid, "global_slot": global_slot, "reported_state": sanitized.get("state")},
            })
        unit_trays.sort(key=lambda r: r["id"])
        ui_slots.sort(key=lambda r: r["slot_number"])
        default_name = f"AMS HT ({aid - 127})" if aid >= 128 else f"AMS {chr(ord('A') + aid)}" if aid < 26 else f"AMS {aid}"
        unit_name = mod_names.get(aid, default_name)
        units_out.append({
            "id": aid,
            "name": unit_name,
            "is_ams_ht": is_ht,
            "humidity": unit.get("humidity"),
            "temp": _number(unit.get("temp")),
            "dry_time": _int_value(unit.get("dry_time")),
            "tray": unit_trays,
        })
        slot_modules.append({"name": unit_name, "ams_id": aid, "is_ams_ht": is_ht, "is_external": False, "slots": ui_slots})

    vt_trays_out: list[dict[str, Any]] = []
    ext_slots: list[dict[str, Any]] = []
    seen_vir: set[int] = set()
    for raw_vir in raw_print.get("vir_slot") or []:
        if not isinstance(raw_vir, dict):
            continue
        vid = _int_value(raw_vir.get("id"))
        if vid not in (254, 255) or vid in seen_vir:
            continue
        seen_vir.add(vid)
        has_material = bool(str(raw_vir.get("tray_type") or "").strip())
        explicit = raw_vir.get("exists") if isinstance(raw_vir.get("exists"), bool) else has_material
        sanitized = _sanitize_tray(raw_vir, global_slot=vid, exists=explicit)
        vt_trays_out.append(sanitized)
        trays_by_slot[vid] = sanitized
        state = "loaded" if has_material else "empty"
        family = materials.text(sanitized.get("tray_sub_brands")) or materials.text(sanitized.get("tray_type"))
        rgba = materials.text(sanitized.get("tray_color"))
        ext_slots.append({
            "slot_number": 1 if vid == 254 else 2,
            "global_slot": vid,
            "label": "左外掛槽 (254)" if vid == 254 else "右外掛槽 (255)",
            "state": state,
            "material": family,
            "rgba": rgba,
            "tray_info_idx": materials.text(sanitized.get("tray_info_idx")),
            "reported_remaining_percent": None,
            "remaining_basis": "unknown",
            "actual_remaining_weight": None,
            "fresh": fresh,
            "diagnostics": {"ams_id": vid, "tray_id": 0, "global_slot": vid},
        })
    if ext_slots:
        ext_slots.sort(key=lambda r: r["global_slot"])
        slot_modules.append({"name": "外掛料卷", "ams_id": None, "is_ams_ht": False, "is_external": True, "slots": ext_slots})

    material_slots = {
        "modules": slot_modules,
        "observed_at": observed_at,
        "source": "bambu_lan",
        "fresh": fresh,
        "note": "H2C 區網直連遙測；非 RFID 料卷之餘量與子品牌可為未知。",
    }
    return units_out, vt_trays_out, trays_by_slot, material_slots


def _verify_identity(raw_print: dict[str, Any], info_modules: list[dict[str, Any]], expected_serial: str) -> dict[str, Any]:
    ota = next((m for m in info_modules if isinstance(m, dict) and m.get("name") == "ota"), None)
    observed_serials = []
    if ota and isinstance(ota.get("sn"), str) and ota["sn"].strip():
        observed_serials.append(ota["sn"].strip())
    for key in ("serial", "serial_number", "sn"):
        val = raw_print.get(key)
        if isinstance(val, str) and val.strip():
            observed_serials.append(val.strip())
    if any(sn.upper() != expected_serial.strip().upper() for sn in observed_serials):
        raise core.WorkflowError("Live H2C serial differs from configured Runtime/private/h2c-lan.json")
    models = set()
    if ota and isinstance(ota.get("product_name"), str) and ota["product_name"].strip():
        models.add(machine_profiles.model_id(ota["product_name"]))
    for sn in observed_serials:
        prefix_model = _SERIAL_MODELS.get(sn[:3].upper())
        if prefix_model:
            models.add(prefix_model)
    if models != {"H2C"}:
        raise core.WorkflowError("Live printer model identity is missing or is not Bambu Lab H2C")
    return {
        "serial": expected_serial,
        "model": "Bambu Lab H2C",
        "model_id": "H2C",
        "firmware_version": ota.get("sw_ver") if ota else None,
        "modules": [
            {
                "name": m.get("name"),
                "product_name": m.get("product_name"),
                "sw_ver": m.get("sw_ver"),
                "hw_ver": m.get("hw_ver"),
            }
            for m in info_modules
            if isinstance(m, dict) and m.get("visible")
        ],
    }


def normalize_status(snapshot: dict[str, Any], binding: dict[str, Any]) -> dict[str, Any]:
    """Normalize and sanitize raw MQTTS telemetry into PrintLab's H2C status contract."""
    raw_print = snapshot.get("raw_print") or {}
    info_modules = snapshot.get("info_modules") or []
    identity = _verify_identity(raw_print, info_modules, binding["lan_printer_serial"])
    received_at = snapshot.get("received_at")
    age = max(0.0, time.time() - received_at) if isinstance(received_at, (int, float)) else None
    fresh = age is not None and age <= 30.0
    observed_at = core.now()
    active_nozzles, rack_nozzles = parse_active_nozzles(raw_print)
    extruders = parse_extruders(raw_print)

    bed_temper = _number(raw_print.get("bed_temper"))
    bed_target = _number(raw_print.get("bed_target_temper"))
    nozzle_temper = _number(raw_print.get("nozzle_temper"))
    nozzle_target = _number(raw_print.get("nozzle_target_temper"))
    ext_targets = [e["target"] for e in extruders if e.get("target") is not None]
    if ext_targets:
        combined_nozzle_target = max(ext_targets + ([nozzle_target] if nozzle_target is not None else [0.0]))
    else:
        combined_nozzle_target = nozzle_target
    temperatures: dict[str, Any] = {
        "bed_temper": bed_temper,
        "bed_target": 0.0 if bed_target is None else bed_target,
        "nozzle_temper": nozzle_temper,
        "nozzle_target": 0.0 if combined_nozzle_target is None else combined_nozzle_target,
        "extruders": extruders,
    }
    ctc_temp = _number(((raw_print.get("device") or {}).get("ctc") or {}).get("info", {}).get("temp"))
    if ctc_temp is not None:
        temperatures["chamber_temper"] = ctc_temp

    hms_all: list[dict[str, Any]] = []
    hms_errors: list[str] = []
    for raw_hms in raw_print.get("hms") or []:
        parsed = parse_hms_entry(raw_hms)
        if parsed is None:
            hms_errors.append("HMS UNKNOWN")
            continue
        hms_all.append(parsed)
        if parsed["actionable"]:
            hms_errors.append(parsed["label"])

    ams_units, vt_trays, trays_by_slot, material_slots = decode_ams_and_trays(
        raw_print, info_modules, observed_at=observed_at, fresh=fresh
    )

    device_block = raw_print.get("device") if isinstance(raw_print.get("device"), dict) else {}
    plate_cur_id = (device_block.get("plate") or {}).get("cur_id") if isinstance(device_block.get("plate"), dict) else None
    print_error = _int_value(raw_print.get("print_error"))
    fail_reason = _int_value(raw_print.get("fail_reason"))
    return {
        "source": "bambu_lan",
        "connected": True,
        "fresh": fresh,
        "observed_at": observed_at,
        "telemetry_age_seconds": round(age, 3) if age is not None else None,
        "model": identity["model"],
        "model_id": identity["model_id"],
        "serial": identity["serial"],
        "firmware_version": identity["firmware_version"],
        "visible_modules": identity["modules"],
        "state": str(raw_print.get("gcode_state") or "UNKNOWN").upper(),
        "print_type": raw_print.get("print_type"),
        "subtask_name": raw_print.get("subtask_name"),
        "task_id": raw_print.get("task_id"),
        "lan_task_id": raw_print.get("lan_task_id"),
        "gcode_file": raw_print.get("gcode_file"),
        "progress": _number(raw_print.get("mc_percent")),
        "remaining_time": _int_value(raw_print.get("mc_remaining_time")),
        "layer_num": _int_value(raw_print.get("layer_num")),
        "total_layers": _int_value(raw_print.get("total_layer_num")),
        "print_error": print_error,
        "mc_print_error_code": raw_print.get("mc_print_error_code"),
        "fail_reason": fail_reason,
        "sdcard": raw_print.get("sdcard") is True,
        "plate_cur_id": plate_cur_id,
        "temperatures": temperatures,
        "extruders": extruders,
        "nozzles": active_nozzles,
        "rack_nozzles": rack_nozzles,
        "hms_errors": hms_errors,
        "hms_all": hms_all,
        "ams": ams_units,
        "vt_tray": vt_trays,
        "trays_by_slot": trays_by_slot,
        "material_slots": material_slots,
        "developer_mode": None,
        "developer_mode_note": "H2C 區網遙測無顯式 developer_mode 布林欄位；寫入權限將於送印時由韌體驗證。",
        "tls_version": snapshot.get("tls_version"),
        "packets_received": snapshot.get("packets_received"),
        "max_payload_bytes": snapshot.get("max_payload_bytes"),
    }


def _mqtt_client(
    creds: dict[str, Any],
    *,
    timeout: float = 10.0,
    mqtt_factory: Callable[..., Any] | None = None,
) -> Any:
    factory = mqtt_factory or MQTTSClient
    return factory(
        creds["ip"],
        creds["mqtt_port"],
        creds["username"],
        creds["access_code"],
        creds["serial"],
        timeout=timeout,
    )


def _ftps_client(
    creds: dict[str, Any],
    *,
    timeout: float = 15.0,
    ftps_factory: Callable[..., Any] | None = None,
) -> Any:
    factory = ftps_factory or ImplicitFTPSClient
    return factory(
        creds["ip"],
        creds["ftps_port"],
        creds["username"],
        creds["access_code"],
        timeout=timeout,
    )


def probe(
    *,
    check_ftps: bool = True,
    timeout: float = 8.0,
    mqtt_factory: Callable[..., Any] | None = None,
    ftps_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Read-only MQTTS (+ optional Implicit FTPS PWD/NLST) probe; never writes or dispatches."""
    creds = load_credentials()
    binding = public_binding()
    assert binding is not None
    secrets = _secret_values(creds)
    try:
        mqtt = _mqtt_client(creds, timeout=timeout, mqtt_factory=mqtt_factory)
        snapshot = mqtt.fetch_snapshot(timeout=timeout)
        status = normalize_status(snapshot, binding)
    except LanTransportError as exc:
        raise core.WorkflowError(redact_secrets(str(exc), secrets)) from exc
    except Exception as exc:
        raise core.WorkflowError(redact_secrets(f"H2C MQTTS read-only probe failed: {exc}", secrets)) from exc

    ftps_info: dict[str, Any] = {"checked": False}
    if check_ftps:
        ftps = None
        try:
            ftps = _ftps_client(creds, timeout=max(timeout, 12.0), ftps_factory=ftps_factory)
            session_info = ftps.open()
            pwd = ftps.pwd()
            root_entries = ftps.list_dir("/")
            cache_entries = ftps.list_dir("/cache")
            ftps_info = {
                "checked": True,
                "ok": True,
                "tls_version": session_info.get("tls_version"),
                "pwd": pwd,
                "root_count": len(root_entries),
                "cache_count": len(cache_entries),
            }
        except LanTransportError as exc:
            raise core.WorkflowError(redact_secrets(str(exc), secrets)) from exc
        except Exception as exc:
            raise core.WorkflowError(redact_secrets(f"H2C FTPS read-only probe failed: {exc}", secrets)) from exc
        finally:
            if ftps is not None:
                ftps.close()

    # Drop raw integer-keyed lookup before returning public JSON.
    public_status = {k: v for k, v in status.items() if k != "trays_by_slot"}
    return {
        "ok": True,
        "readonly": True,
        "executed": False,
        "source": "bambu_lan",
        "binding": binding,
        "status": public_status,
        "ftps": ftps_info,
    }


def _sanitize_public_printer(status: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": status.get("model"),
        "model": status.get("model"),
        "serial": status.get("serial"),
        "connected": status.get("connected"),
        "state": status.get("state"),
        "current_print": status.get("subtask_name"),
        "progress": status.get("progress"),
        "remaining_time": status.get("remaining_time"),
        "layer_num": status.get("layer_num"),
        "total_layers": status.get("total_layers"),
        "temperatures": status.get("temperatures"),
        "nozzles": status.get("nozzles"),
        "rack_nozzles": status.get("rack_nozzles"),
        "hms_errors": status.get("hms_errors"),
        "firmware_version": status.get("firmware_version"),
        "developer_mode": status.get("developer_mode"),
        "developer_mode_note": status.get("developer_mode_note"),
        "sdcard": status.get("sdcard"),
        "plate_cur_id": status.get("plate_cur_id"),
        "ams": status.get("ams"),
        "vt_tray": status.get("vt_tray"),
    }


def device(*, mqtt_factory: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Read-only `supplies.device()` provider for H2C LAN Direct."""
    binding = public_binding()
    if binding is None:
        return {"source": "bambu_lan", "state": "unconfigured", "printer": None, "updated_at": None, "message": "尚未設定 H2C 區網直連憑據。"}
    try:
        res = probe(check_ftps=False, mqtt_factory=mqtt_factory)
        status = res["status"]
        stale = not status.get("fresh")
        return {
            "source": "bambu_lan",
            "state": "online",
            "printer": _sanitize_public_printer(status),
            "material_slots": status.get("material_slots"),
            "updated_at": status.get("observed_at"),
            "telemetry_age_seconds": status.get("telemetry_age_seconds"),
            "stale": stale,
            "message": "已透過 H2C 區網直連讀取即時遙測。" if not stale else "H2C 區網已連線，遙測讀數已過期。",
        }
    except (core.WorkflowError, LanTransportError, OSError, ValueError) as exc:
        return {
            "source": "bambu_lan",
            "state": "offline",
            "printer": None,
            "updated_at": None,
            "stale": True,
            "message": f"無法透過區網讀取 H2C 狀態：{redact_secrets(str(exc), _secret_values())}",
        }


def inspect_package(jd: Path, job: dict[str, Any], *, inspector: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Run dual offline checks (`slicer_guard` + `bambu-printer-mcp`) and extract H2C wire metadata."""
    artifact = core.safe_path(jd, job["artifact"])
    actual_sha = core.digest(artifact)
    if actual_sha != job.get("artifact_sha256"):
        raise core.WorkflowError("Sliced artifact SHA-256 differs from job.json")
    plate = job.get("plate", 1)
    if type(plate) is not int or plate < 1:
        raise core.WorkflowError("Plate number must be a positive integer")
    plate_gcode_path = f"Metadata/plate_{plate}.gcode"
    plate_md5_path = f"Metadata/plate_{plate}.gcode.md5"
    plate_json_path = f"Metadata/plate_{plate}.json"
    with zipfile.ZipFile(artifact) as archive:
        if plate_gcode_path not in archive.namelist():
            raise core.WorkflowError(f"Selected plate {plate_gcode_path} is missing from 3MF")
        gcode_bytes = archive.read(plate_gcode_path)
        gcode_md5 = hashlib.md5(gcode_bytes).hexdigest()
        if plate_md5_path in archive.namelist():
            declared_md5 = archive.read(plate_md5_path).decode("utf-8", errors="replace").strip().lower()
            if declared_md5 and declared_md5 != gcode_md5:
                raise core.WorkflowError("Plate G-code MD5 differs from embedded .gcode.md5")
        settings = json.loads(archive.read("Metadata/project_settings.config"))
        slice_root = ET.fromstring(archive.read("Metadata/slice_info.config"))
        plate_json = json.loads(archive.read(plate_json_path)) if plate_json_path in archive.namelist() else {}

    curr_bed_type = settings.get("curr_bed_type")
    wire_bed_type = BED_TYPE_WIRE_MAP.get(curr_bed_type)
    if not wire_bed_type:
        raise core.WorkflowError(f"Unsupported H2C bed type in slice: {curr_bed_type!r}")
    if isinstance(plate_json.get("bed_type"), str) and plate_json["bed_type"].strip():
        if plate_json["bed_type"].strip().lower() != wire_bed_type:
            raise core.WorkflowError("Plate JSON bed_type differs from project_settings curr_bed_type")

    if machine_profiles.model_id(settings.get("printer_model")) != "H2C":
        raise core.WorkflowError("Sliced printer_model must be Bambu Lab H2C")

    startup_audit = slicer_guard.assert_safe_archive(artifact, plate)
    mcp_result = (inspector or inspection.inspect)(jd, job)
    if not mcp_result or mcp_result.get("ok") is not True or mcp_result.get("executed") is not False:
        raise core.WorkflowError("Independent offline G-code inspection failed")

    plates = [
        el for el in slice_root.findall(".//plate")
        if any(m.get("key") == "index" and m.get("value") == str(plate) for m in el.findall("metadata"))
    ]
    if len(plates) != 1:
        raise core.WorkflowError("Selected plate metadata is missing or ambiguous in slice_info.config")
    xml_positions = sorted(int(f.attrib["id"]) - 1 for f in plates[0].findall(".//filament"))
    json_positions = plate_json.get("filament_ids") if isinstance(plate_json.get("filament_ids"), list) else None
    if json_positions is not None and all(type(n) is int and n >= 0 for n in json_positions):
        used_positions = sorted(set(json_positions))
        if xml_positions and set(used_positions) != set(xml_positions):
            raise core.WorkflowError("Plate JSON filament_ids differ from slice_info.config")
    else:
        used_positions = xml_positions or [0]

    header_head = gcode_bytes[:32 * 1024].decode("utf-8", errors="replace")
    colour_match = re.search(r";\s*filament_colour\s*=\s*([^\r\n]+)", header_head, re.IGNORECASE)
    ids_match = re.search(r";\s*filament_ids\s*=\s*([^\r\n]+)", header_head, re.IGNORECASE)
    if colour_match:
        project_filament_count = len([s for s in colour_match.group(1).split(";") if s.strip()])
    elif ids_match:
        project_filament_count = len([s for s in ids_match.group(1).split(";") if s.strip()])
    else:
        project_filament_count = len(settings.get("filament_type", []))
    project_filament_count = max(project_filament_count, max(used_positions) + 1, 1)

    nozzle_indices = slicer_guard.filament_nozzles(settings, len(settings.get("filament_type", [])))
    if nozzle_indices is None:
        raise core.WorkflowError("Missing or ambiguous H2C filament_map / physical_extruder_map")
    used_nozzle_indices = sorted({nozzle_indices[pos] for pos in used_positions})

    try:
        nozzle_diameters = [float(x) for x in settings.get("nozzle_diameter", [])]
    except (TypeError, ValueError) as exc:
        raise core.WorkflowError("Invalid nozzle_diameter in sliced settings") from exc
    mcp_details = mcp_result.get("inspection") if isinstance(mcp_result.get("inspection"), dict) else {}
    nozzle_flows = mcp_details.get("nozzleFlows") or [
        str(v).lower().replace(" ", "_") for v in (settings.get("nozzle_volume_type") or [])
    ]

    return {
        "artifact_sha256": actual_sha,
        "plate": plate,
        "plate_internal_path": plate_gcode_path,
        "gcode_md5": gcode_md5,
        "curr_bed_type": curr_bed_type,
        "wire_bed_type": wire_bed_type,
        "project_filament_count": project_filament_count,
        "used_filament_positions": used_positions,
        "filament_nozzle_indices": nozzle_indices,
        "used_nozzle_indices": used_nozzle_indices,
        "nozzle_diameters": nozzle_diameters,
        "nozzle_flows": nozzle_flows,
        "sliced_filament_types": [str(x) for x in settings.get("filament_type", [])],
        "settings": settings,
        "startup_audit": startup_audit,
        "mcp_inspection": mcp_result,
    }


def _valid_h2c_tray(value: Any) -> bool:
    if type(value) is not int:
        return False
    return value == -1 or 0 <= value <= 15 or 128 <= value <= 135 or value in (254, 255)


def _ams_mapping2_entry(value: int) -> dict[str, int]:
    if value < 0:
        return {"ams_id": 255, "slot_id": 255}
    if value in (254, 255) or value >= 128:
        return {"ams_id": value, "slot_id": 0}
    return {"ams_id": value // 4, "slot_id": value % 4}


def build_ams_mappings(job: dict[str, Any], package_info: dict[str, Any]) -> dict[str, Any]:
    """Validate and expand H2C `ams_mapping` and wire `ams_mapping2` for AMS / AMS HT / external."""
    mapping = job.get("mapping") or {}
    raw = mapping.get("ams_mapping")
    if not isinstance(raw, list) or not raw or any(not _valid_h2c_tray(v) for v in raw):
        raise core.WorkflowError("H2C LAN mapping requires valid integer ams_mapping slots")
    used = package_info["used_filament_positions"]
    proj_len = max(package_info["project_filament_count"], len(raw))
    if len(raw) == len(used) and len(raw) < proj_len:
        resolved = [-1] * proj_len
        for pos, slot in zip(used, raw):
            resolved[pos] = slot
    elif len(raw) >= max(used) + 1:
        used_set = set(used)
        resolved = [raw[idx] if idx in used_set and idx < len(raw) else -1 for idx in range(proj_len)]
    else:
        raise core.WorkflowError("ams_mapping length does not match used filaments in selected plate")

    use_ams = mapping.get("use_ams", True)
    if type(use_ams) is not bool:
        raise core.WorkflowError("mapping.use_ams must be boolean")

    nozzle_map = package_info["filament_nozzle_indices"]
    for pos in used:
        slot = resolved[pos]
        if slot < 0:
            raise core.WorkflowError(f"Missing physical slot mapping for used filament position {pos}")
        if not use_ams and slot not in (254, 255):
            raise core.WorkflowError("External spool mode (use_ams=False) requires slot 254 or 255")
        if slot in (254, 255):
            nozzle = nozzle_map[pos] if pos < len(nozzle_map) else None
            expected = 255 if nozzle == 0 else 254 if nozzle == 1 else None
            if expected is None or slot != expected:
                raise core.WorkflowError(
                    f"External slot {slot} does not feed physical nozzle {nozzle} for filament {pos + 1}"
                )

    wire_flat = [-1 if v in (254, 255) else v for v in resolved]
    wire_v2 = [_ams_mapping2_entry(v) for v in resolved]
    return {
        "use_ams": use_ams,
        "resolved_mapping": resolved,
        "wire_ams_mapping": wire_flat,
        "wire_ams_mapping2": wire_v2,
    }


def _resolve_remote_dir(job: dict[str, Any]) -> str:
    remote_dir = (job.get("mapping") or {}).get("remote_dir", "/")
    if remote_dir not in ALLOWED_REMOTE_DIRS:
        raise core.WorkflowError("H2C LAN remote_dir must be '/' or '/cache'")
    return remote_dir


def build_project_file_command(
    jd: Path,
    job: dict[str, Any],
    *,
    package_info: dict[str, Any],
    submission_id: str,
    sequence_id: str,
    remote_filename: str,
    remote_dir: str = "/",
) -> dict[str, Any]:
    """Assemble an H2C `project_file` MQTT payload aligned with Bambu H2 wire semantics."""
    remote_path = normalize_remote_path(remote_dir, remote_filename)
    project_url = "ftp:///" + remote_path.lstrip("/")
    subtask_name = re.sub(r"\.3mf$", "", remote_filename, flags=re.IGNORECASE)
    mappings = build_ams_mappings(job, package_info)
    used_nozzle_count = len(set(package_info["used_nozzle_indices"]))
    nozzle_offset_cali = 2 if used_nozzle_count >= 2 else 0
    return {
        "print": {
            "sequence_id": str(sequence_id),
            "command": "project_file",
            "param": package_info["plate_internal_path"],
            "url": project_url,
            "file": remote_filename,
            "md5": package_info["gcode_md5"],
            "bed_type": package_info["wire_bed_type"],
            "timelapse": 0,
            "bed_leveling": 0,
            "auto_bed_leveling": 2,
            "flow_cali": 0,
            "vibration_cali": 0,
            "layer_inspect": 1,
            "use_ams": mappings["use_ams"],
            "cfg": "0",
            "extrude_cali_flag": 0,
            "extrude_cali_manual_mode": 0,
            "nozzle_offset_cali": nozzle_offset_cali,
            "subtask_name": subtask_name,
            "profile_id": "0",
            "project_id": str(submission_id),
            "subtask_id": str(submission_id),
            "task_id": str(submission_id),
            "ams_mapping": mappings["wire_ams_mapping"],
            "ams_mapping2": mappings["wire_ams_mapping2"],
        }
    }


def _norm_token(value: Any) -> str:
    return str(value or "").strip().lower().replace("_", "").replace("-", "").replace(" ", "")


def _normalize_color_hex(value: Any) -> str:
    text = str(value or "").strip().lstrip("#").upper()
    if len(text) == 6:
        return text + "FF"
    return text


def validate_live_ready(
    status: dict[str, Any],
    jd: Path,
    job: dict[str, Any],
    package_info: dict[str, Any],
    *,
    cancelled_reprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate live H2C telemetry against the audited slice and mapping."""
    if status.get("connected") is not True or status.get("fresh") is not True:
        raise core.WorkflowError("Fresh H2C LAN telemetry (within 30 seconds) is required")
    if status.get("model_id") != "H2C":
        raise core.WorkflowError("Live printer model must be Bambu Lab H2C")
    state = str(status.get("state") or "").upper()
    cancelled_ok = (
        cancelled_reprint is not None
        and state == "FAILED"
        and status.get("print_error") == 0
        and status.get("fail_reason") == 0x0300400C
    )
    if state not in {"IDLE", "FINISH"} and not cancelled_ok:
        raise core.WorkflowError(f"H2C must be IDLE or FINISH before dispatch (current: {state})")
    if status.get("print_error") != 0:
        raise core.WorkflowError("H2C reports a nonzero print_error; inspect device before dispatch")
    if status.get("hms_errors"):
        raise core.WorkflowError("H2C has active HMS errors; resolve before dispatch")
    if status.get("sdcard") is not True:
        raise core.WorkflowError("H2C internal/SD storage is not reported ready")

    temps = status.get("temperatures") or {}
    if not isinstance(temps, dict) or "bed_target" not in temps or "nozzle_target" not in temps:
        raise core.WorkflowError("H2C heater target temperatures are unavailable")
    if _number(temps.get("bed_target")) != 0 or _number(temps.get("nozzle_target")) != 0:
        raise core.WorkflowError("H2C has active heater targets; wait until idle and cool")
    for ext in temps.get("extruders") or []:
        if ext.get("target") not in (None, 0, 0.0):
            raise core.WorkflowError("H2C extruder has active heating target")

    active_by_id = {n["id"]: n for n in status.get("nozzles") or []}
    expected_diameters = package_info["nozzle_diameters"]
    expected_flows = package_info["nozzle_flows"]
    bound_types = (job.get("mapping") or {}).get("nozzle_types")
    for nozzle_idx in package_info["used_nozzle_indices"]:
        live_nozzle = active_by_id.get(nozzle_idx)
        if not live_nozzle:
            raise core.WorkflowError(f"H2C active nozzle {nozzle_idx} is missing from live telemetry")
        exp_d = expected_diameters[nozzle_idx] if nozzle_idx < len(expected_diameters) else expected_diameters[0]
        if abs(live_nozzle["nozzle_diameter"] - exp_d) > 0.001:
            raise core.WorkflowError(f"H2C nozzle {nozzle_idx} diameter differs from slice ({exp_d} mm)")
        if nozzle_idx < len(expected_flows) and expected_flows[nozzle_idx] and live_nozzle.get("nozzle_flow"):
            if _norm_token(expected_flows[nozzle_idx]) != _norm_token(live_nozzle["nozzle_flow"]):
                raise core.WorkflowError(f"H2C nozzle {nozzle_idx} flow variant differs from slice")
        if isinstance(bound_types, list) and nozzle_idx < len(bound_types) and bound_types[nozzle_idx]:
            if _norm_token(live_nozzle.get("nozzle_type")) != _norm_token(bound_types[nozzle_idx]):
                raise core.WorkflowError(f"H2C nozzle {nozzle_idx} material type differs from bound mapping")

    mappings = build_ams_mappings(job, package_info)
    resolved = mappings["resolved_mapping"]
    trays_by_slot = status.get("trays_by_slot") or {}
    settings = package_info["settings"]
    mapping = job.get("mapping") or {}
    used_positions = package_info["used_filament_positions"]
    colours = mapping.get("filament_colours") if isinstance(mapping.get("filament_colours"), list) else None
    series = mapping.get("filament_series") if isinstance(mapping.get("filament_series"), list) else None
    single_color = mapping.get("color") if len(used_positions) == 1 else None
    single_series = mapping.get("material") if len(used_positions) == 1 else None

    for idx_in_used, pos in enumerate(used_positions):
        slot = resolved[pos]
        tray = trays_by_slot.get(slot)
        if not tray or tray.get("exists") is False or tray.get("state") in {9, 10} or not tray.get("tray_type"):
            raise core.WorkflowError(f"Mapped H2C slot {slot} is missing, empty, or has unknown material")
        try:
            bambuddy.validate_support_profile_identity(settings, tray, pos)
        except ValueError as exc:
            raise core.WorkflowError(str(exc)) from exc
        sliced_type = str(package_info["sliced_filament_types"][pos]).upper()
        live_type = str(tray.get("tray_type") or "").upper()
        gfs05_alias = sliced_type == "PLA" and live_type == "PLA-S" and tray.get("tray_info_idx") == "GFS05"
        if sliced_type != live_type and not gfs05_alias:
            raise core.WorkflowError(f"Slot {slot} material ({live_type}) differs from sliced filament ({sliced_type})")
        expected_color = None
        if colours and idx_in_used < len(colours) and colours[idx_in_used]:
            expected_color = colours[idx_in_used]
        elif single_color:
            expected_color = single_color
        if expected_color and _normalize_color_hex(tray.get("tray_color")) != _normalize_color_hex(expected_color):
            raise core.WorkflowError(f"Slot {slot} colour differs from bound mapping")
        expected_series = None
        if series and idx_in_used < len(series) and series[idx_in_used]:
            expected_series = series[idx_in_used]
        elif single_series:
            expected_series = single_series
        live_series = str(tray.get("tray_sub_brands") or "").strip()
        if expected_series and live_series and live_series.casefold() != str(expected_series).strip().casefold():
            raise core.WorkflowError(f"Slot {slot} filament series ({live_series}) differs from bound mapping")

    return mappings


def _remote_filename(jid: str) -> str:
    return f"{jid}.gcode.3mf"


def _ftps_check_no_collision(
    creds: dict[str, Any],
    remote_dir: str,
    remote_filename: str,
    *,
    ftps_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    secrets = _secret_values(creds)
    ftps = None
    try:
        ftps = _ftps_client(creds, ftps_factory=ftps_factory)
        session = ftps.open()
        entries = ftps.list_dir(remote_dir)
        collision = any(name.casefold() == remote_filename.casefold() for name in entries)
        if collision:
            raise core.WorkflowError(
                f"Remote file {normalize_remote_path(remote_dir, remote_filename)} already exists; refusing overwrite"
            )
        return {"ok": True, "remote_dir": remote_dir, "tls_version": session.get("tls_version"), "existing_count": len(entries)}
    except LanTransportError as exc:
        raise core.WorkflowError(redact_secrets(str(exc), secrets)) from exc
    finally:
        if ftps is not None:
            ftps.close()


def check(
    pid: str,
    jid: str,
    *,
    mqtt_factory: Callable[..., Any] | None = None,
    ftps_factory: Callable[..., Any] | None = None,
    inspector: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Read-only H2C LAN preflight: offline audit + live MQTTS + FTPS non-collision check."""
    p, jd = core.project_path(pid), core.job_path(pid, jid)
    job = core.read_json(jd / "job.json")
    creds = load_credentials()
    binding = public_binding()
    assert binding is not None
    secrets = _secret_values(creds)
    try:
        if job.get("printer_provider") != "bambu_lan" or (job.get("mapping") or {}).get("transport") != "bambu_lan":
            raise core.WorkflowError("Task must be bound to bambu_lan transport")
        if job.get("lan_device_binding") != binding or job.get("printer_id") != f"lan:{binding['lan_printer_serial']}":
            raise core.WorkflowError("Task H2C LAN identity differs from configured device")
        core.job_fingerprint(p, jd, job)
        package_info = inspect_package(jd, job, inspector=inspector)
        mqtt = _mqtt_client(creds, mqtt_factory=mqtt_factory)
        snapshot = mqtt.fetch_snapshot()
        status = normalize_status(snapshot, binding)
        mappings = validate_live_ready(status, jd, job, package_info)
        remote_dir = _resolve_remote_dir(job)
        remote_name = _remote_filename(jid)
        ftps_check = _ftps_check_no_collision(creds, remote_dir, remote_name, ftps_factory=ftps_factory)
        preview_cmd = build_project_file_command(
            jd,
            job,
            package_info=package_info,
            submission_id="preview",
            sequence_id="0",
            remote_filename=remote_name,
            remote_dir=remote_dir,
        )
        result = {
            "ok": True,
            "executed": False,
            "readonly": True,
            "transport": "bambu_lan",
            "binding": binding,
            "remote_dir": remote_dir,
            "remote_path": normalize_remote_path(remote_dir, remote_name),
            "gcode_md5": package_info["gcode_md5"],
            "mappings": mappings,
            "ftps_check": ftps_check,
            "device": _sanitize_public_printer(status),
            "command_preview": preview_cmd,
            "dispatch_capability": {
                "state": "not_proven",
                "developer_mode": None,
                "message": "只讀連線與雙重稽核通過；H2C 未報告 developer_mode 旗標，實際送印權限須於首次送印時驗證。",
            },
        }
    except Exception as exc:
        msg = redact_secrets(str(exc), secrets)
        core.write_json(jd / "lan-check.json", {"at": core.now(), "ok": False, "executed": False, "error": msg})
        raise core.WorkflowError(msg) from exc
    core.write_json(jd / "lan-check.json", {"at": core.now(), **result})
    return result


def _validate_approval_age(approval: dict[str, Any]) -> None:
    try:
        approved_at = dt.datetime.fromisoformat(approval["approved_at"])
        age = (dt.datetime.now(dt.timezone.utc) - approved_at).total_seconds()
    except (KeyError, TypeError, ValueError) as exc:
        raise core.WorkflowError("Approval timestamp is invalid") from exc
    if not 0 <= age <= 1800:
        raise core.WorkflowError("Task approval expired after 30 minutes; approve this task again before dispatch")


def _preflight_for_submit(
    p: Path,
    jd: Path,
    job: dict[str, Any],
    approval: dict[str, Any] | None,
    creds: dict[str, Any],
    binding: dict[str, Any],
    *,
    mqtt_factory: Callable[..., Any] | None = None,
    ftps_factory: Callable[..., Any] | None = None,
    inspector: Callable[..., Any] | None = None,
    check_ftps_collision: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    issues = core.print_configuration_issues(job)
    if issues:
        raise core.WorkflowError("Task configuration is incomplete: " + "; ".join(issues))
    if job.get("state") != "approved":
        raise core.WorkflowError("Job is not approved, or dispatch has already been attempted")
    if (jd / "dispatch.json").exists():
        raise core.WorkflowError("Dispatch receipt already exists; reconcile before any manual retry")
    if job.get("printer_provider") != "bambu_lan" or (job.get("mapping") or {}).get("transport") != "bambu_lan":
        raise core.WorkflowError("H2C LAN route is not bound in task mapping")
    if job.get("lan_device_binding") != binding or job.get("printer_id") != f"lan:{binding['lan_printer_serial']}":
        raise core.WorkflowError("Task H2C LAN binding differs from configured device")
    if not approval or approval.get("revoked") or approval.get("fingerprint") != core.job_fingerprint(p, jd, job):
        raise core.WorkflowError("Valid approval for these exact files, device, and mapping is required")
    _validate_approval_age(approval)
    bambuddy.ensure_no_active_dispatches(jd)
    package_info = inspect_package(jd, job, inspector=inspector)
    mqtt = _mqtt_client(creds, mqtt_factory=mqtt_factory)
    snapshot = mqtt.fetch_snapshot()
    status = normalize_status(snapshot, binding)
    validate_live_ready(status, jd, job, package_info)
    remote_dir = _resolve_remote_dir(job)
    remote_name = _remote_filename(job["id"])
    if check_ftps_collision:
        _ftps_check_no_collision(creds, remote_dir, remote_name, ftps_factory=ftps_factory)
    return package_info, status, {"remote_dir": remote_dir, "remote_name": remote_name}


def submit(
    pid: str,
    jid: str,
    execute: bool = False,
    *,
    mqtt_factory: Callable[..., Any] | None = None,
    ftps_factory: Callable[..., Any] | None = None,
    inspector: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Validate and optionally perform a single non-retryable FTPS + MQTTS H2C dispatch."""
    with core.lock("printer"):
        p, jd = core.project_path(pid), core.job_path(pid, jid)
        job = core.read_json(jd / "job.json")
        approval = core.read_json(jd / "approval.json")
        creds = load_credentials()
        binding = public_binding()
        assert binding is not None
        secrets = _secret_values(creds)
        try:
            package_info, status, remote_meta = _preflight_for_submit(
                p,
                jd,
                job,
                approval,
                creds,
                binding,
                mqtt_factory=mqtt_factory,
                ftps_factory=ftps_factory,
                inspector=inspector,
                check_ftps_collision=True,
            )
        except Exception as exc:
            raise core.WorkflowError(redact_secrets(str(exc), secrets)) from exc

        remote_dir = remote_meta["remote_dir"]
        remote_name = remote_meta["remote_name"]
        remote_path = normalize_remote_path(remote_dir, remote_name)
        project_url = "ftp:///" + remote_path.lstrip("/")
        subtask_name = re.sub(r"\.3mf$", "", remote_name, flags=re.IGNORECASE)

        if not execute:
            return {
                "ready": True,
                "executed": False,
                "transport": "bambu_lan",
                "remote_dir": remote_dir,
                "remote_path": remote_path,
                "project_url": project_url,
                "device_state": status.get("state"),
                "developer_mode": status.get("developer_mode"),
            }

        submission_id = str(int(time.time() * 1000) & 0x7FFFFFFF)
        sequence_id = "200"
        receipt: dict[str, Any] = {
            "id": str(uuid.uuid4()),
            "job_id": jid,
            "transport": "bambu_lan",
            "printer_provider": "bambu_lan",
            "state": "uploading",
            "command_sent": False,
            "upload_completed": False,
            "created_at": core.now(),
            "updated_at": core.now(),
            "fingerprint": approval["fingerprint"],
            "artifact_sha256": job["artifact_sha256"],
            "lan_device_binding": binding,
            "remote_dir": remote_dir,
            "remote_filename": remote_name,
            "remote_path": remote_path,
            "project_url": project_url,
            "subtask_name": subtask_name,
            "submission_id": submission_id,
            "sequence_id": sequence_id,
        }
        core.write_json(jd / "dispatch.json", receipt)
        job.update(state="dispatching", updated_at=core.now())
        core.write_json(jd / "job.json", job)
        project = core.read_json(p / "project.json")
        if core.is_current_attempt(p, job):
            project.update(current_job_id=jid, status="dispatching", updated_at=core.now())
            core.write_json(p / "project.json", project)

        ftps = None
        try:
            ftps = _ftps_client(creds, ftps_factory=ftps_factory)
            ftps.open()
            upload_info = ftps.upload_file(
                core.safe_path(jd, job["artifact"]),
                remote_path,
                expected_sha256=job["artifact_sha256"],
            )
        except Exception as exc:
            err_msg = redact_secrets(str(exc), secrets)
            receipt.update(state="upload_failed", command_sent=False, upload_completed=False, error=err_msg, updated_at=core.now())
            job.update(state="dispatch_unknown", updated_at=core.now())
            core.write_json(jd / "dispatch.json", receipt)
            core.write_json(jd / "job.json", job)
            if core.is_current_attempt(p, job):
                project.update(status="dispatch_unknown", updated_at=core.now())
                core.write_json(p / "project.json", project)
            raise core.WorkflowError(f"H2C FTPS upload failed; no print command sent: {err_msg}") from exc
        finally:
            if ftps is not None:
                ftps.close()

        receipt.update(upload_completed=True, upload_bytes=upload_info.get("bytes_sent"), updated_at=core.now())
        core.write_json(jd / "dispatch.json", receipt)

        try:
            # Re-verify files, fingerprint, and fresh telemetry after upload before sending command.
            if core.job_fingerprint(p, jd, job) != approval["fingerprint"]:
                raise core.WorkflowError("Approved files or binding changed during FTPS upload")
            mqtt = _mqtt_client(creds, mqtt_factory=mqtt_factory)
            mqtt.connect()
            mqtt.subscribe_report()
            try:
                pre_cmd_snapshot = mqtt.fetch_snapshot()
                pre_cmd_status = normalize_status(pre_cmd_snapshot, binding)
                validate_live_ready(pre_cmd_status, jd, job, package_info)
                known_hms = [
                    f"hms:{item['attr']}:{item['code']}"
                    for item in pre_cmd_status.get("hms_all") or []
                    if item.get("attr") is not None and item.get("code") is not None
                ]
                cmd_payload = build_project_file_command(
                    jd,
                    job,
                    package_info=package_info,
                    submission_id=submission_id,
                    sequence_id=sequence_id,
                    remote_filename=remote_name,
                    remote_dir=remote_dir,
                )
                receipt.update(
                    state="start_requested",
                    command_sent=True,
                    start_requested_at=core.now(),
                    updated_at=core.now(),
                    command_preview=cmd_payload,
                )
                core.write_json(jd / "dispatch.json", receipt)
                watch = mqtt.publish_and_watch(
                    cmd_payload,
                    sequence_id=sequence_id,
                    expected_subtask_names=(subtask_name, jid),
                    expected_task_id=submission_id,
                    known_hms_keys=known_hms,
                )
            finally:
                mqtt.close()
        except Exception as exc:
            err_msg = redact_secrets(str(exc), secrets)
            if not receipt.get("command_sent"):
                receipt.update(state="upload_aborted", error=err_msg, updated_at=core.now())
                job.update(state="dispatch_unknown", updated_at=core.now())
                if core.is_current_attempt(p, job):
                    project.update(status="dispatch_unknown", updated_at=core.now())
                    core.write_json(p / "project.json", project)
                core.write_json(jd / "dispatch.json", receipt)
                core.write_json(jd / "job.json", job)
                raise core.WorkflowError(f"Pre-command recheck failed after upload; no print command sent: {err_msg}") from exc
            receipt.update(state="unknown", error=err_msg, updated_at=core.now())
            job.update(state="dispatch_unknown", updated_at=core.now())
            if core.is_current_attempt(p, job):
                project.update(status="dispatch_unknown", updated_at=core.now())
                core.write_json(p / "project.json", project)
            core.write_json(jd / "dispatch.json", receipt)
            core.write_json(jd / "job.json", job)
            raise core.WorkflowError(f"H2C LAN dispatch needs reconciliation; no retry sent: {err_msg}") from exc

        verdict = watch.get("verdict")
        if verdict == "rejected":
            rejection = watch.get("firmware_rejection") or {}
            auth_hint = "請檢查機台端 Developer Mode 是否已開啟。" if rejection.get("is_authorization_refusal") else "印表機拒收此送印指令。"
            err_msg = redact_secrets(
                f"H2C firmware rejected project_file: {rejection.get('reason') or rejection.get('err_code_hex') or 'rejected'}. {auth_hint}",
                secrets,
            )
            receipt.update(state="rejected", firmware_rejection=rejection, error=err_msg, updated_at=core.now())
            job.update(state="dispatch_rejected", execution_phase=err_msg, updated_at=core.now())
            if core.is_current_attempt(p, job):
                project.update(status="dispatch_rejected", updated_at=core.now())
                core.write_json(p / "project.json", project)
            core.write_json(jd / "dispatch.json", receipt)
            core.write_json(jd / "job.json", job)
            raise core.WorkflowError(err_msg)

        receipt.update(state="submitted", watch_verdict=verdict, updated_at=core.now())
        job.update(state="submitted", updated_at=core.now())
        core.write_json(jd / "dispatch.json", receipt)
        core.write_json(jd / "job.json", job)
        return reconcile(pid, jid, mqtt_factory=mqtt_factory)


def _matches_receipt(status: dict[str, Any], receipt: dict[str, Any], jid: str) -> tuple[bool, str | None]:
    """Strictly match exact subtask_name or submission_id; never match generic gcode_file."""
    expected_subtasks = {
        s.strip()
        for s in (
            receipt.get("subtask_name"),
            re.sub(r"\.3mf$", "", str(receipt.get("remote_filename") or ""), flags=re.IGNORECASE),
            jid,
            f"{jid}.gcode",
        )
        if isinstance(s, str) and s.strip()
    }
    live_subtask = str(status.get("subtask_name") or "").strip()
    expected_tid = str(receipt.get("submission_id") or "").strip()
    live_tid = str(status.get("task_id") or "").strip()
    live_lan_tid = str(status.get("lan_task_id") or "").strip()

    subtask_match = bool(live_subtask and live_subtask in expected_subtasks)
    tid_match = bool(expected_tid and (live_tid == expected_tid or live_lan_tid == expected_tid))
    if not (subtask_match or tid_match):
        return False, None
    pinned = receipt.get("remote_task")
    remote_task = live_subtask or f"task:{live_tid or live_lan_tid}"
    if pinned and pinned != remote_task and not tid_match:
        return False, remote_task
    return True, remote_task


def reconcile(pid: str, jid: str, *, mqtt_factory: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Read-only MQTTS reconciliation for an H2C LAN receipt; never sends or retries."""
    from . import native

    p, jd = core.project_path(pid), core.job_path(pid, jid)
    job = core.read_json(jd / "job.json")
    receipt = core.read_json(jd / "dispatch.json")
    if not receipt or receipt.get("transport") != "bambu_lan" or receipt.get("job_id") != jid:
        raise core.WorkflowError("No matching H2C LAN dispatch receipt")
    binding = public_binding()
    if binding is None or job.get("lan_device_binding") != binding or job.get("printer_id") != f"lan:{binding['lan_printer_serial']}":
        raise core.WorkflowError("Target H2C LAN device changed")
    creds = load_credentials()
    secrets = _secret_values(creds)
    stamp = core.now()
    previous = job.get("reconciliation") or {}

    try:
        mqtt = _mqtt_client(creds, mqtt_factory=mqtt_factory)
        snapshot = mqtt.fetch_snapshot()
        status = normalize_status(snapshot, binding)
    except (LanTransportError, TimeoutError, OSError, core.WorkflowError) as exc:
        err_msg = redact_secrets(str(exc), secrets)
        job.update(
            updated_at=stamp,
            last_reconciled_at=stamp,
            reconciliation={
                "state": "unavailable",
                "checked_at": stamp,
                "last_success_at": previous.get("last_success_at"),
                "error_type": type(exc).__name__,
                "message": "區網遙測暫時無法連線；保留上次狀態，絕不重發。",
            },
        )
        core.write_json(jd / "job.json", job)
        return {
            "job": job,
            "job_id": jid,
            "job_state": job.get("state"),
            "matching_task": False,
            "fresh": False,
            "unavailable": True,
            "error": err_msg,
        }

    fresh = status.get("fresh") is True
    matching, remote_task = _matches_receipt(status, receipt, jid)
    message = "設備數據過期，保留上次狀態" if not fresh else "當前任務與回執不匹配，不能歸為本次執行"
    observation_state = "stale" if not fresh else "unmatched"

    if fresh and matching:
        state, message = native.observed_state({
            "state": status.get("state"),
            "layer_num": status.get("layer_num"),
            "progress": status.get("progress"),
        })
        job["state"] = state
        job["execution_phase"] = message
        if receipt.get("state") == "unknown":
            receipt["state"] = "observed"
        receipt["remote_task"] = remote_task
        receipt["updated_at"] = stamp
        core.write_json(jd / "dispatch.json", receipt)
        observation_state = "current"
        evidence = job.setdefault("execution_evidence", {})
        if state in {"preparing", "running", "printing", "paused"}:
            evidence.setdefault("started_observed_at", stamp)
        if type(status.get("layer_num")) is int and status["layer_num"] >= 1:
            evidence.setdefault("first_layer_reported_at", stamp)
        if state == "awaiting_physical_review":
            evidence.setdefault("completed_reported_at", stamp)
        job["printer_progress"] = {
            "progress": status.get("progress"),
            "layer_num": status.get("layer_num"),
            "total_layers": status.get("total_layers"),
            "state": status.get("state"),
        }

    observed = {
        "at": stamp,
        "source": "bambu_lan",
        "matching_task": matching,
        "fresh": fresh,
        "remote_task": remote_task,
        "device": _sanitize_public_printer(status),
    }
    core.write_json(jd / "lan-observation.json", observed)
    job.update(
        updated_at=stamp,
        last_reconciled_at=stamp,
        reconciliation={
            "state": observation_state,
            "observed_at": stamp,
            "last_success_at": stamp if (matching and fresh) else previous.get("last_success_at"),
            "message": message,
        },
    )
    core.write_json(jd / "job.json", job)
    if matching and fresh and core.is_current_attempt(p, job):
        project = core.read_json(p / "project.json")
        project.update(
            status="needs_changes" if job["state"] in {"failed", "cancelled"} else job["state"],
            current_job_id=jid,
            updated_at=stamp,
        )
        core.write_json(p / "project.json", project)
    return {
        "job": job,
        "job_id": jid,
        "job_state": job["state"],
        "matching_task": matching,
        "fresh": fresh,
        "device_state": status.get("state"),
        "progress": status.get("progress"),
        "temperatures": status.get("temperatures"),
    }
