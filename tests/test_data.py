from datetime import datetime

from app.core.models import CheckResult, Status
from app.database.db import Database
from app.diagnostics.inventory import diff_software
from app.diagnostics.security import decode_product_state
from app.diagnostics.storage import find_large_items, storage_checks
from app.reports.report_generator import compare_scans, export_scan


def _results(status):
    return [CheckResult("Mạng", "DNS", status, "msg", "evidence <b>", "fix"), CheckResult("Bảo mật", "Firewall", Status.PASS)]


def test_db_and_reports(tmp_path):
    db = Database(tmp_path / "t.db")
    a = db.save_scan("quick", datetime.now(), datetime.now(), _results(Status.FAILED), "PC1", {"user": "u"})
    b = db.save_scan("quick", datetime.now(), datetime.now(), _results(Status.PASS), "PC1", {"user": "u"})
    scan = db.get_scan(b)
    assert scan["overall"] == "Pass" and len(scan["results"]) == 2
    assert len(db.list_scans("DNS")) == 2
    rows = compare_scans(db.get_scan(a), scan)
    assert rows[0]["change"] == "Cải thiện" or any(r["change"] == "Cải thiện" for r in rows)
    for ext in ("html", "json", "csv"):
        p = tmp_path / f"r.{ext}"
        export_scan(scan, p)
        assert p.stat().st_size > 50
    assert "&lt;b&gt;" in (tmp_path / "r.html").read_text(encoding="utf-8")
    sid = db.save_snapshot("software", [{"Name": "A", "Version": "1"}], "PC1")
    assert db.get_snapshot(sid)[0]["Name"] == "A"
    db.delete_scan(a)
    assert db.get_scan(a) is None


def test_diff_software():
    old = [{"Name": "A", "Version": "1"}, {"Name": "B", "Version": "1"}]
    new = [{"Name": "A", "Version": "2"}, {"Name": "C", "Version": "1"}]
    changes = {r["Name"]: r["Change"] for r in diff_software(old, new)}
    assert changes == {"A": "Đổi phiên bản", "B": "Đã gỡ", "C": "Mới cài"}


def test_product_state():
    assert decode_product_state(397568)["enabled"]  # 0x061100 - Defender bật, cập nhật
    assert not decode_product_state(393472)["enabled"]  # 0x060100 - tắt


def test_storage_checks_thresholds():
    gb = 1024 ** 3
    data = {"drives": [{"mount": "C:\\", "percent": 97, "total": 100 * gb, "used": 97 * gb, "free": 3 * gb},
                       {"mount": "D:\\", "percent": 50, "total": 100 * gb, "used": 50 * gb, "free": 50 * gb}]}
    st = [r.status for r in storage_checks(data, 85, 95)]
    assert st == [Status.FAILED, Status.PASS]


def test_find_large_items(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "big.bin").write_bytes(b"x" * 5000)
    (tmp_path / "small.txt").write_bytes(b"x" * 10)
    r = find_large_items(str(tmp_path), top_n=5)
    assert r["files"][0][0].endswith("big.bin")
    assert r["folders"][0][1] == 5000
