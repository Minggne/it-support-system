from app.diagnostics.network import parse_ping_output

WINDOWS_OK = """
Pinging 8.8.8.8 with 32 bytes of data:
Reply from 8.8.8.8: bytes=32 time=21ms TTL=117
Reply from 8.8.8.8: bytes=32 time=19ms TTL=117
Request timed out.
Reply from 8.8.8.8: bytes=32 time<1ms TTL=117
"""

LINUX_OK = """64 bytes from 1.1.1.1: icmp_seq=1 ttl=57 time=10.5 ms
64 bytes from 1.1.1.1: icmp_seq=2 ttl=57 time=12.5 ms"""


def test_parse_windows_ping():
    r = parse_ping_output(WINDOWS_OK, 4)
    assert r["received"] == 3
    assert r["loss"] == 25.0
    assert r["min"] == 1.0 and r["max"] == 21.0


def test_parse_linux_ping():
    r = parse_ping_output(LINUX_OK, 2)
    assert r["received"] == 2 and r["avg"] == 11.5


def test_parse_ttl_expired_not_counted():
    r = parse_ping_output("Reply from 10.0.0.1: TTL expired in transit.", 1)
    assert r["received"] == 0 and not r["ok"]
