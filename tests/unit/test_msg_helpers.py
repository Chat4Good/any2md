"""Unit tests for MSG converter helpers.

These do not require ``extract-msg`` or a real ``.msg`` binary, so they
run in the lightweight dev environment.
"""
from datetime import datetime

from any2md.converters.msg import _parse_msg_date, _extract_attachments


class _FakeAtt:
    def __init__(self, filename, data):
        self.filename = filename
        self.data = data


class _FakeMsg:
    def __init__(self, attachments):
        self.attachments = attachments


def test_parse_msg_date_none():
    assert _parse_msg_date(None) is None


def test_parse_msg_date_datetime():
    assert _parse_msg_date(datetime(2026, 4, 26, 12, 0, 0)) == "2026-04-26"


def test_parse_msg_date_iso_string():
    assert _parse_msg_date("2026-04-26 12:00:00 Z") == "2026-04-26"


def test_parse_msg_date_rfc2822_string():
    assert _parse_msg_date("Fri, 26 Apr 2026 12:00:00 +0000") == "2026-04-26"


def test_parse_msg_date_garbage():
    assert _parse_msg_date("not a date") is None


def test_extract_attachments_saves_files(tmp_path):
    att = _FakeAtt("report.pdf", b"%PDF-1.4 fake")
    msg = _FakeMsg([att])
    saved = _extract_attachments(msg, tmp_path, "invoice")
    assert saved == ["report.pdf"]
    dest = tmp_path / "attachments" / "invoice" / "report.pdf"
    assert dest.read_bytes() == b"%PDF-1.4 fake"


def test_extract_attachments_skips_oversize(tmp_path):
    big = b"x" * (11 * 1024 * 1024)
    msg = _FakeMsg([_FakeAtt("big.bin", big)])
    saved = _extract_attachments(msg, tmp_path, "m")
    assert saved == []


def test_extract_attachments_safe_filenames(tmp_path):
    msg = _FakeMsg([_FakeAtt("..%2fevil.txt", b"hi")])
    saved = _extract_attachments(msg, tmp_path, "m")
    # The sanitized name collapses to something safe and non-traversing.
    assert saved  # at least attempted
    dest = tmp_path / "attachments" / "m" / saved[0]
    assert dest.exists()
    assert ".." not in saved[0]
    assert "/" not in saved[0]
