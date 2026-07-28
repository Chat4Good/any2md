"""PPTX to Markdown converter.

Integrates the upstream ``pptx2md`` package as the slide-parsing
backend (titles, lists, tables, images, multi-column detection) and
funnels its Markdown output through any2md's shared structured-lane
pipeline + SAGE frontmatter contract.

``pptx2md`` is an optional dependency::

    pip install "any2md[presentation]"
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

from any2md import _logging, pipeline
from any2md.converters import add_warnings, is_quiet
from any2md.frontmatter import SourceMeta, compose
from any2md.pipeline import PipelineOptions
from any2md.utils import atomic_write_text, safe_dir_name, sanitize_filename


def has_pptx2md() -> bool:
    """Return True if the ``pptx2md`` package (and its python-pptx
    dependency) can actually be imported."""
    try:
        import pptx2md  # noqa: F401
        return True
    except Exception:  # pragma: no cover - depends on env
        return False


_INSTALL_HINT_MSG = (
    "PPTX conversion requires the pptx2md backend.\n"
    "        Install it with:\n"
    "            pip install \"any2md[presentation]\""
)

# pptx2md writes images into ``config.image_dir`` and emits markdown
# links whose ``src`` is the path relative to the common ancestor of the
# output file and the image dir. We convert inside a temp workdir and
# then relocate images + rewrite the link prefix so paths stay correct
# in the final output tree.
_IMG_SRC_PREFIX_RE = re.compile(r"\]\(([^)]+)\)", re.MULTILINE)


def _extract_via_pptx2md(
    pptx_path: Path, work_dir: Path, save_images: bool
) -> tuple[str, int, Path | None]:
    """Returns (markdown, slide_count, image_dir_or_None).

    ``image_dir_or_None`` is the temp image dir (to be relocated by the
    caller when ``save_images`` is True); ``None`` when image extraction
    is disabled. Raises on pptx2md import or conversion errors.
    """
    from pptx2md.parser import parse as pptx_parse
    from pptx2md.outputter import MarkdownFormatter
    from pptx2md.types import ConversionConfig
    from pptx2md.utils import load_pptx

    out_md = work_dir / "pptx.md"
    img_dir = work_dir / "img"

    config = ConversionConfig(
        pptx_path=Path(pptx_path),
        output_path=out_md,
        image_dir=img_dir if save_images else None,
        disable_image=not save_images,
        disable_notes=False,
        enable_slides=False,
        min_block_size=15,
    )

    prs = load_pptx(str(pptx_path))
    slide_count = len(prs.slides)
    ast = pptx_parse(config, prs)
    fmt = MarkdownFormatter(config)
    fmt.output(ast)

    md_text = out_md.read_text(encoding="utf-8")
    return md_text, slide_count, (img_dir if save_images else None)


def _relocate_images(
    md_text: str, img_dir: Path, output_dir: Path, stem: str
) -> tuple[str, int]:
    """Move temp ``img_dir`` to ``<output_dir>/images/<stem>/`` and
    rewrite markdown image links to point there. Returns
    (rewritten_md, image_count).
    No-op safe when ``img_dir`` is empty.
    """
    final_img_dir = output_dir / "images" / safe_dir_name(stem)
    final_img_dir.mkdir(parents=True, exist_ok=True)
    if not img_dir.exists() or not any(img_dir.iterdir()):
        return md_text, 0

    moved = 0
    for src in sorted(img_dir.iterdir()):
        if src.is_file():
            shutil.copy2(src, final_img_dir / src.name)
            moved += 1

    # Rewrite ``img/<file>`` -> ``images/<stem>/<file>``.
    def _repl(m: re.Match[str]) -> str:
        link = m.group(1)
        # Only rewrite relative links under the temp img prefix.
        if link.startswith("img/") or link.startswith("img\\"):
            rel = link[4:]
            return f"](images/{safe_dir_name(stem)}/{rel})"
        return m.group(0)

    rewritten = _IMG_SRC_PREFIX_RE.sub(_repl, md_text)
    return rewritten, moved


def convert_pptx(
    pptx_path: Path,
    output_dir: Path,
    options: PipelineOptions | None = None,
    force: bool = False,
    strip_links_flag: bool = False,
) -> bool:
    if options is None:
        options = PipelineOptions(strip_links=strip_links_flag)

    # Backend compatibility: pptx2md is the only valid backend for PPTX.
    if options.backend in ("pymupdf4llm", "mammoth"):
        print(
            f"  FAIL: {pptx_path.name} -- backend {options.backend!r} is not "
            f"valid for PPTX input (use the pptx2md backend).",
            file=sys.stderr,
        )
        return False

    if options.backend == "docling":
        # Docling can process PPTX, but any2md ships pptx2md as the
        # purpose-built PPTX backend. If high-fidelity was requested we
        # still route through pptx2md (it preserves more slide fidelity
        # than Docling's PPTX path). This branch exists only so an
        # explicit --backend docling doesn't produce a confusing error.
        pass

    out_name = sanitize_filename(pptx_path.name)
    out_path = output_dir / out_name
    if out_path.exists() and not force:
        print(f"  SKIP (exists): {out_name}")
        return True

    try:
        if not has_pptx2md():
            print(
                f"  FAIL: {pptx_path.name} -- pptx2md backend not installed.\n"
                f"  {_INSTALL_HINT_MSG}",
                file=sys.stderr,
            )
            return False

        with tempfile.TemporaryDirectory(prefix="any2md-pptx-") as tmp:
            work_dir = Path(tmp)
            md_text, slide_count, img_dir = _extract_via_pptx2md(
                pptx_path, work_dir, save_images=options.save_images
            )

            if img_dir is not None:
                md_text, _moved = _relocate_images(
                    md_text, img_dir, output_dir, pptx_path.stem
                )

        md_text, warnings = pipeline.run(md_text, "structured", options)
        add_warnings(warnings)

        meta = SourceMeta(
            title_hint=None,
            authors=[],
            organization=None,
            date=None,
            keywords=[],
            pages=slide_count,
            word_count=None,
            source_file=pptx_path.name,
            source_url=None,
            doc_type="pptx",
            extracted_via="pptx2md",
            lane="structured",
            produced_by=None,
        )
        full = compose(md_text, meta, options, overrides=options.frontmatter_overrides)

        output_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(out_path, full)
        wc = len(md_text.split())
        suffix = f", {len(warnings)} warning(s)" if warnings else ""
        img_note = f", {slide_count} slides" if slide_count else ""
        if not is_quiet():
            print(
                f"  OK: {out_name} ({wc} words{img_note}, via pptx2md{suffix})"
            )
        return True

    except (OSError, ValueError, RuntimeError) as e:
        _logging.fail(f"{pptx_path.name} -- {e}")
        return False
