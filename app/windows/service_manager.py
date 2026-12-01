"""Liệt kê và điều khiển Windows Services."""
from __future__ import annotations

from app.core.utils import as_list, ps_quote
from app.windows.powershell_runner import run_ps, run_ps_json


def list_services(timeout: float = 60, cancel_event=None) -> list[dict]:
    script = ("Get-CimInstance Win32_Service | Select-Object Name, DisplayName, State, StartMode, "
              "StartName, PathName, Description, ProcessId, DelayedAutoStart")
    return run_ps_json(script, timeout=timeout, cancel_event=cancel_event, as_list=True)


def get_dependencies(name: str) -> dict:
    script = (
        f"$s = Get-Service -Name {ps_quote(name)} -ErrorAction Stop\n"
        "[pscustomobject]@{ "
        "DependsOn = @($s.ServicesDependedOn | ForEach-Object { $_.DisplayName + ' [' + $_.Name + '] - ' + $_.Status }); "
        "Dependents = @($s.DependentServices | ForEach-Object { $_.DisplayName + ' [' + $_.Name + '] - ' + $_.Status }) }"
    )
    data = run_ps_json(script, timeout=30) or {}
    return {"DependsOn": as_list(data.get("DependsOn")), "Dependents": as_list(data.get("Dependents"))}


def control_service(name: str, action: str) -> str:
    """action: start | stop | restart (yêu cầu quyền Administrator)."""
    cmd = {"start": "Start-Service", "stop": "Stop-Service -Force",
           "restart": "Restart-Service -Force"}.get(action)
    if not cmd:
        raise ValueError(f"Thao tác không hợp lệ: {action}")
    run_ps(f"{cmd} -Name {ps_quote(name)} -ErrorAction Stop", timeout=90)
    status = run_ps(f"(Get-Service -Name {ps_quote(name)}).Status.ToString()", timeout=30).strip()
    return status
