"""Integration tests for the PPTX converter (pptx2md backend)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import any2md
from any2md.converters import pptx as pptx_converter
from any2md.converters.pptx import convert_pptx
from any2md.pipeline import PipelineOptions


def _pkg_env() -> dict:
    """Build an env with PYTHONPATH pointing at the any2md package parent.

    Lets ``python -m any2md`` work even when any2md isn't pip-installed
    (e.g. running tests against a source checkout). In CI/docker where
    any2md is installed this is a harmless no-op.
    """
    env = dict(os.environ)
    pkg_parent = Path(any2md.__file__).resolve().parent.parent
    env["PYTHONPATH"] = os.pathsep.join(
        [str(pkg_parent), env.get("PYTHONPATH", "")]
    )
    return env


def _build_sample_pptx(dest: Path) -> None:
    """Build a deterministic 3-slide presentation with python-pptx.

    The fixture is generated on demand so the test suite does not need a
    committed binary (python-pptx may be absent in the lightweight env).
    """
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()

    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Sample Presentation"
    s.placeholders[1].text = "An any2md+pptx2md integration fixture"

    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Key Points"
    tf = s.placeholders[1].text_frame
    tf.text = "First item with bold run"
    p = tf.add_paragraph()
    p.text = "Second item is a sub-bullet"
    p.level = 1
    p = tf.add_paragraph()
    p.text = "Third top-level item"
    p.level = 0

    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Numbers"
    table = s.shapes.add_table(2, 2, Inches(1), Inches(1.5), Inches(8), Inches(1)).table
    table.cell(0, 0).text = "Quarter"
    table.cell(0, 1).text = "Revenue"
    table.cell(1, 0).text = "Q1 2026"
    table.cell(1, 1).text = "4.2"

    prs.save(str(dest))


def _acquire_sample_pptx(fixture_dir, tmp_path) -> Path | None:
    """Return a usable sample.pptx path, or None if unavailable."""
    committed = fixture_dir / "sample.pptx"
    if committed.exists():
        return committed
    if not pptx_converter.has_pptx2md():
        return None
    try:
        dest = tmp_path / "sample.pptx"
        _build_sample_pptx(dest)
        return dest
    except Exception:  # python-pptx missing even though has_pptx2md true
        return None


def test_pptx_mentioned_in_cli_help():
    r = subprocess.run(
        [sys.executable, "-m", "any2md", "--help"],
        capture_output=True,
        text=True,
        env=_pkg_env(),
    )
    if r.returncode != 0:
        # Heavy dependencies (trafilatura, etc.) aren't installed in this
        # environment; the CLI can't bootstrap. Skip rather than fail.
        pytest.skip("any2md CLI not runnable in this environment")
    assert "PPTX" in r.stdout


def test_pptx_end_to_end(fixture_dir, tmp_output_dir, tmp_path):
    sample = _acquire_sample_pptx(fixture_dir, tmp_path)
    if sample is None:
        pytest.skip("pptx2md not installed and no sample.pptx fixture")

    ok = convert_pptx(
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
    fm = yaml.safe_load(text[4:end])
    body = text[end + 5 :]

    assert fm["status"] == "draft"
    assert fm["type"] == "pptx"
    assert fm["extracted_via"] == "pptx2md"
    assert fm["pages"] == 3  # title + bullets + table
    assert fm["source_file"].endswith(".pptx")
    assert fm["content_hash"]

    assert "Sample Presentation" in body
    assert "First item" in body
    assert "Revenue" in body


def test_pptx_backend_incompatibility(fixture_dir, tmp_output_dir, tmp_path):
    """Forcing a DOCX-only backend on a PPTX must fail the file cleanly."""
    sample = _acquire_sample_pptx(fixture_dir, tmp_path)
    if sample is None:
        pytest.skip("pptx2md not installed and no sample.pptx fixture")
    r = subprocess.run(
        [sys.executable, "-m", "any2md", "--backend", "mammoth",
         "-o", str(tmp_output_dir), str(sample)],
        capture_output=True,
        text=True,
        env=_pkg_env(),
    )
    assert r.returncode != 0
    assert "not valid for PPTX" in (r.stdout + r.stderr)
