"""MODULE 12 - Xuất báo cáo HTML / JSON / CSV và so sánh các lần kiểm tra."""
from __future__ import annotations

import csv
import html
import json
from collections import OrderedDict
from pathlib import Path

from app.core.models import SEVERITY_ORDER, Status
from app.core.settings import APP_TITLE, APP_VERSION

COLORS = {"Pass": "#16a34a", "Warning": "#d97706", "Failed": "#dc2626", "Unknown": "#64748b"}
SCAN_TYPES = {"quick": "Quick System Check", "full": "Full System Diagnostics"}


def _e(v) -> str:
    return html.escape(str(v or ""))


def export_json(scan: dict, path) -> str:
    data = {k: v for k, v in scan.items() if k != "results"}
    data["results"] = [r.to_dict() for r in scan["results"]]
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return str(path)


def export_csv(scan: dict, path) -> str:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Module", "Kiểm tra", "Trạng thái", "Kết quả", "Bằng chứng", "Khuyến nghị", "Thời gian"])
        for r in scan["results"]:
            w.writerow([r.module, r.name, r.status.value, r.message, r.evidence, r.recommendation, r.timestamp])
    return str(path)


def export_html(scan: dict, path) -> str:
    meta = scan.get("meta") or {}
    groups: "OrderedDict[str, list]" = OrderedDict()
    for r in sorted(scan["results"], key=lambda x: SEVERITY_ORDER.get(x.status, 9)):
        groups.setdefault(r.module, []).append(r)
    cards = "".join(
        f'<div class="card"><div class="num" style="color:{COLORS[k]}">{scan.get(k.lower() + "_count", 0)}</div><div>{k}</div></div>'
        for k in ("Pass", "Warning", "Failed", "Unknown"))
    sections = []
    for module in sorted(groups):
        rows = []
        for r in groups[module]:
            ev = f"<details><summary>Bằng chứng</summary><pre>{_e(r.evidence)}</pre></details>" if r.evidence else ""
            rows.append(
                f'<tr><td><span class="badge" style="background:{COLORS[r.status.value]}">{r.status.value}</span></td>'
                f"<td><b>{_e(r.name)}</b></td><td>{_e(r.message)}{ev}</td><td>{_e(r.recommendation)}</td></tr>")
        sections.append(f"<h2>{_e(module)}</h2><table><thead><tr><th style='width:90px'>Trạng thái</th><th style='width:22%'>Kiểm tra</th>"
                        f"<th>Kết quả</th><th style='width:28%'>Hướng xử lý</th></tr></thead><tbody>{''.join(rows)}</tbody></table>")
    overall = scan.get("overall") or "Unknown"
    doc = f"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8">
<title>Báo cáo chẩn đoán #{scan['id']} - {_e(scan.get('computer'))}</title>
<style>
body{{font-family:"Segoe UI",Arial,sans-serif;margin:0;background:#f1f5f9;color:#0f172a}}
header{{background:#0f172a;color:#fff;padding:24px 40px}} header h1{{margin:0 0 6px;font-size:22px}}
main{{padding:24px 40px;max-width:1300px}} .meta{{color:#cbd5e1;font-size:13px}}
.cards{{display:flex;gap:14px;margin:8px 0 20px}} .card{{background:#fff;border-radius:10px;padding:14px 22px;min-width:110px;box-shadow:0 1px 3px #0001}}
.num{{font-size:28px;font-weight:700}} h2{{font-size:17px;margin:26px 0 8px}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 3px #0001}}
th,td{{text-align:left;padding:9px 12px;border-bottom:1px solid #e2e8f0;vertical-align:top;font-size:13px}}
th{{background:#f8fafc;color:#475569}} .badge{{color:#fff;padding:2px 9px;border-radius:10px;font-size:12px;font-weight:600}}
pre{{white-space:pre-wrap;background:#f8fafc;padding:8px;border-radius:6px;font-size:12px}} summary{{cursor:pointer;color:#2563eb;font-size:12px}}
.overall{{display:inline-block;padding:4px 14px;border-radius:14px;color:#fff;font-weight:700;background:{COLORS.get(overall, '#64748b')}}}
</style></head><body>
<header><h1>Báo cáo chẩn đoán hệ thống #{scan['id']} — {_e(SCAN_TYPES.get(scan.get('scan_type'), scan.get('scan_type')))}</h1>
<div class="meta">Máy tính: <b>{_e(scan.get('computer'))}</b> · Người dùng: {_e(meta.get('user'))} · {_e(meta.get('os'))} (Build {_e(meta.get('build'))})<br>
Bắt đầu: {_e(scan.get('started_at'))} · Kết thúc: {_e(scan.get('finished_at'))} · Uptime: {_e(meta.get('uptime'))}</div></header>
<main><p>Trạng thái tổng thể: <span class="overall">{_e(overall)}</span></p><div class="cards">{cards}</div>
{''.join(sections)}
<p style="color:#64748b;font-size:12px;margin-top:30px">Tạo bởi {APP_TITLE} v{APP_VERSION}</p></main></body></html>"""
    Path(path).write_text(doc, encoding="utf-8")
    return str(path)


def export_scan(scan: dict, path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix == ".json":
        return export_json(scan, path)
    if suffix == ".csv":
        return export_csv(scan, path)
    return export_html(scan, path)


def compare_scans(old: dict, new: dict) -> list[dict]:
    """So sánh 2 lần kiểm tra theo (module, tên kiểm tra)."""
    o = {(r.module, r.name): r for r in old["results"]}
    n = {(r.module, r.name): r for r in new["results"]}
    rows = []
    for key in sorted(set(o) | set(n)):
        a, b = o.get(key), n.get(key)
        if a and b:
            if a.status == b.status:
                change = "Không đổi"
            elif SEVERITY_ORDER[b.status] > SEVERITY_ORDER[a.status]:
                change = "Cải thiện"
            else:
                change = "Xấu đi"
        else:
            change = "Mới" if b else "Không còn"
        rows.append({"module": key[0], "name": key[1], "old": a.status.value if a else "", "new": b.status.value if b else "",
                     "change": change, "old_msg": a.message if a else "", "new_msg": b.message if b else ""})
    order = {"Xấu đi": 0, "Mới": 1, "Cải thiện": 2, "Không còn": 3, "Không đổi": 4}
    rows.sort(key=lambda r: order[r["change"]])
    return rows


def default_filename(scan: dict, ext: str) -> str:
    ts = str(scan.get("started_at", "")).replace(":", "").replace("-", "").replace("T", "_")
    return f"diagnostic_{scan.get('computer') or 'pc'}_{scan['id']}_{ts}.{ext}"


__all__ = ["export_scan", "export_html", "export_json", "export_csv", "compare_scans", "default_filename", "Status"]
