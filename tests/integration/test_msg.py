"""Integration tests for the MSG (Outlook) converter.

The full end-to-end path requires ``extract-msg`` and a real ``.msg``
binary. In environments without those, tests are skipped rather than
failed.
"""
import pytest

from any2md.converters.msg import has_extract_msg, convert_msg
from any2md.pipeline import PipelineOptions


def _has_msg_fixture(fixture_dir) -> bool:
    return (fixture_dir / "sample.msg").exists()


def test_msg_end_to_end(fixture_dir, tmp_output_dir):
    sample = fixture_dir / "sample.msg"
    if not _has_msg_fixture(fixture_dir) or not has_extract_msg():
        pytest.skip(
            "extract-msg not installed or sample.msg fixture missing "
            "(generating a real .msg requires Outlook)"
        )
    ok = convert_msg(
        sample,
        tmp_output_dir,
        options=PipelineOptions(),
        force=True,
    )
    assert ok
    out = tmp_output_dir / "sample.md"
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    end = text.index("\n---\n", 4)
    fm = __import__("yaml").safe_load(text[4:end])
    assert fm["type"] == "msg"
    assert fm["extracted_via"] == "extract-msg"
    assert fm["source_file"] == "sample.msg"
    assert fm["content_hash"]
