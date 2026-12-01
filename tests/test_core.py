from datetime import datetime

from app.core.models import CheckResult, Status, overall_status, sort_by_severity, summarize
from app.core.utils import fmt_duration, human_bytes, parse_ps_date, prefix_to_mask, ps_quote


def test_human_bytes():
    assert human_bytes(512) == "512 B"
    assert human_bytes(1536) == "1.5 KB"
    assert human_bytes(None) == "N/A"


def test_prefix_to_mask():
    assert prefix_to_mask(24) == "255.255.255.0"
    assert prefix_to_mask(16) == "255.255.0.0"
    assert prefix_to_mask(0) == "0.0.0.0"


def test_parse_ps_date():
    assert parse_ps_date("/Date(0)/") is not None
    assert parse_ps_date("2025-01-02") == datetime(2025, 1, 2)
    assert parse_ps_date("20240315") == datetime(2024, 3, 15)
    assert parse_ps_date("") is None


def test_ps_quote():
    assert ps_quote("it's") == "'it''s'"


def test_fmt_duration():
    assert fmt_duration(90061) == "1 ngày 1 giờ 1 phút"


def test_status_logic():
    rs = [CheckResult("M", "a", Status.PASS), CheckResult("M", "b", Status.WARNING), CheckResult("M", "c", Status.FAILED)]
    assert overall_status(rs) == Status.FAILED
    assert summarize(rs)["Warning"] == 1
    assert sort_by_severity(rs)[0].status == Status.FAILED
    assert overall_status([]) == Status.UNKNOWN
    assert CheckResult.from_dict(rs[1].to_dict()).status == Status.WARNING
