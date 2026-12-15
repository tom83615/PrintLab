"""Workbench access to the H2C pure-stdlib LAN Direct adapter."""
from __future__ import annotations

from . import bambu_lan, core, machine_profiles


def capability(report: dict) -> dict:
    blockers: list[str] = []
    pid, jid = report.get("project_id"), report.get("job_id")
    if not pid or not jid:
        return {"available": False, "kind": "bambu_lan", "message": "請選擇已綁定具體設備的待打印任務"}
    job = core.read_json(core.job_path(pid, jid) / "job.json", {})
    if job.get("mapping", {}).get("transport") != "bambu_lan":
        blockers.append("任務尚未明確綁定 H2C 區網直連通道（bambu_lan）")
    if machine_profiles.model_id(job.get("sliced_printer_model")) != "H2C":
        blockers.append("區網直連工作台僅支援已明確識別的 Bambu Lab H2C")
    if not bambu_lan.is_configured():
        blockers.append("尚未配置 Runtime/private/h2c-lan.json 區網直連憑據")
    device_state = (report.get("device") or {}).get("state")
    if device_state not in {"IDLE", "FINISH"}:
        blockers.append(f'區網直連通道需要設備處於 IDLE 或已清板的 FINISH 狀態（目前：{device_state or "未知"}）')
    if any(c.get("id") == "diagnostics" and c.get("status") == "blocked" for c in report.get("checks", [])):
        blockers.append("設備存在活動 HMS 故障告警，請先清除後再送印")
    return {
        "available": not blockers,
        "kind": "bambu_lan",
        "blockers": blockers,
        "message": "；".join(blockers) if blockers else "可透過 H2C 區網直連（Implicit FTPS 990 + MQTTS 8883）單次送印，結果須另行只讀對帳",
        "independent_dispatch_verified": False,
        "limitations": [
            "H2C 遙測未提供顯式 developer_mode 欄位，機台端須已開啟 Developer Mode",
            "FTPS 預設上傳至 /（或顯式指定 /cache），嚴禁覆蓋遠端同名檔",
            "發送結果未知時先對帳，嚴禁自動重發",
        ],
    }


def dispatch(pid: str, jid: str) -> dict:
    """Invoke a single H2C LAN dispatch; raise BeforeSendError if aborted before receipt."""
    receipt_path = core.job_path(pid, jid) / "dispatch.json"
    try:
        result = bambu_lan.submit(pid, jid, execute=True)
    except Exception as exc:
        if not receipt_path.exists():
            from .studio_bridge import BeforeSendError

            raise BeforeSendError(str(exc)) from exc
        raise
    receipt = core.read_json(receipt_path, {})
    return {
        "command_sent": receipt.get("command_sent") is True or receipt.get("state") in {"submitted", "unknown", "start_requested"},
        "executed": False,
        "transport": "bambu_lan",
        "remote_path": receipt.get("remote_path"),
        "printer_accepted": result.get("matching_task") is True and result.get("fresh") is True,
    }
