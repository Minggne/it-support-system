"""Truy vấn WMI/CIM thông qua PowerShell Get-CimInstance."""
from __future__ import annotations

from app.core.utils import ps_quote
from app.windows.powershell_runner import run_ps_json


def get_cim(class_name: str, properties: list[str] | None = None, namespace: str | None = None,
            where: str | None = None, timeout: float = 60, cancel_event=None) -> list[dict]:
    cmd = f"Get-CimInstance -ClassName {class_name} -ErrorAction Stop"
    if namespace:
        cmd += f" -Namespace {ps_quote(namespace)}"
    if where:
        cmd += f" -Filter {ps_quote(where)}"
    if properties:
        cmd += " | Select-Object " + ", ".join(properties)
    return run_ps_json(cmd, timeout=timeout, cancel_event=cancel_event, as_list=True)
