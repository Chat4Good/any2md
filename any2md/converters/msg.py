"""MSG (Outlook email) to Markdown converter.

Uses the ``extract-msg`` package to read the message's metadata and
body, then routes the body through any2md's shared pipeline + SAGE
frontmatter contract. HTML bodies are converted with ``markdownify``;
plain-text bodies are run through the TXT structurizer.

``extract-msg`` is an optional dependency::

    pip install "any2md[msg]"

Attachments are optionally saved to ``<output_dir>/attachments/<stem>/``
when ``--save-attachments`` semantics are enabled (currently always on
for MSG — attachments are small and useful).
"""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

from any2md import _logging, pipeline
from any2md.converters import add_warnings, is_quiet
from any2md.frontmatter import SourceMeta, compose
from any2md.pipeline import Lane, PipelineOptions
from any2md.utils import atomic_write_text, safe_dir_name, sanitize_filename


def has_extract_msg() -> bool:
    """Return True if the ``extract_msg`` package can actually be
    imported (its OLE/deps are present too)."""
    try:
        import extract_msg  # noqa: F401
        return True
    except Exception:  # pragma: no cover - depends on env
        return False


_INSTALL_HINT_MSG = (
    "MSG conversion requires the extract-msg backend.\n"
    "        Install it with:\n"
    "            pip install \"any2md[msg]\""
)

_MAX_ATTACHMENT_COUNT = 50
_MAX_TOTAL_ATTACHMENT_SIZE = 10 * 1024 * 1024  # 10 MB safety bound

_NOSAVE_ATTACHMENT_NAMES = {".", ".."}
_ATTACH_STEM_RE = re.compile(r"[^A-Za-z0-9_-]")
_ATTACH_HOLDER = "attachment"


def _sanitize_attachment_name(raw: str, fallback_index: int) -> str:
    """Sanitize an attachment filename, preserving its extension.

    The stem is collapsed to ``[A-Za-z0-9_-]``; the original extension
    is kept verbatim (lowercased) so the file type stays recognizable.
    """
    raw = (raw or "").strip()
    if not raw or raw in _NOSAVE_ATTACHMENT_NAMES:
        return f"{_ATTACH_HOLDER}{fallback_index}"
    p = Path(raw)
    stem = _ATTACH_STEM_RE.sub("_", p.stem)
    stem = re.sub(r"_+", "_", stem).strip("_") or _ATTACH_HOLDER
    ext = p.suffix.lower()
    return stem + ext if ext else stem


def _parse_msg_date(raw: str | None) -> str | None:
    """Extract a YYYY-MM-DD date from an extract-msg date string.

    extract-msg returns a ``datetime`` for ``.date`` when available, or
    ``None``. Some malformed messages expose only a string.
    """
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date().isoformat()
    s = str(raw).strip()
    # Common forms: "2026-04-26 12:00:00 Z", "Fri, 26 Apr 2026 12:00:00 +0000"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    try:
        return datetime.strptime(s, "%a, %d %b %Y %H:%M:%S %z").date().isoformat()
    except (ValueError, TypeError):
        return None


def _extract_attachments(msg, output_dir: Path, stem: str) -> list[str]:
    """Save message attachments to ``<output_dir>/attachments/<stem>``.

    Returns the list of saved filenames. Bounded by count and total
    size to resist zip-bomb-style attachment bombs carried in .msg
    OLE structures.
    """
    att_dir = output_dir / "attachments" / safe_dir_name(stem)
    saved: list[str] = []
    try:
        attachments = list(getattr(msg, "attachments", []) or [])
    except Exception:  # noqa: BLE001 — defensively treat as empty
        return saved

    att_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    for idx, att in enumerate(attachments[:_MAX_ATTACHMENT_COUNT]):
        try:
            data = att.data
            if not data:
                continue
        except Exception:  # noqa: BLE001
            continue
        if total + len(data) > _MAX_TOTAL_ATTACHMENT_SIZE:
            _logging.warn(
                f"skipping attachment {getattr(att, 'filename', '?')!r}: "
                f"total attachment size bound exceeded"
            )
            break
        name = _sanitize_attachment_name(
            getattr(att, "filename", ""), fallback_index=len(saved)
        )
        # Guard against path traversal / collisions with sibling names.
        if name in saved:
            name = f"{name.rsplit('.', 1)[0]}_{idx}"
        dest = att_dir / name
        try:
            with open(dest, "wb") as f:
                f.write(data)
            saved.append(dest.name)
            total += len(data)
        except OSError as e:
            _logging.warn(f"failed to save attachment {name!r}: {e}")
    if not any(att_dir.iterdir()):
        att_dir.rmdir()
    return saved


def _extract_via_extract_msg(
    msg_path: Path, output_dir: Path
) -> tuple[str, dict[str, object], list[str]]:
    """Returns (body_markdown, meta_dict, attachment_paths)."""
    import extract_msg
    import markdownify

    msg = extract_msg.Message(str(msg_path))

    subject = (getattr(msg, "subject", None) or "").strip() or None
    sender = (getattr(msg, "sender", None) or "").strip() or None
    # extract-msg .to is a string ("Name <addr>"); split on commas.
    to_raw = getattr(msg, "to", None) or ""
    recipients = [r.strip() for r in re.split(r",\s*", to_raw) if r.strip()]

    authors: list[str] = []
    if sender:
        authors.append(sender)
    # Recipients are CC/BCC-style; keep them in frontmatter only as
    # `recipients`, not as `authors` (authors are originators).
    recipients_list = recipients[:20]

    date = _parse_msg_date(getattr(msg, "date", None))

    # Body selection: prefer HTML (richer), fall back to plain text.
    html_body = getattr(msg, "html_body", None)
    lane: Lane = "text"
    if html_body:
        md_text = markdownify.markdownify(
            html_body, heading_style="ATX", strip=["img"], bullets="-"
        )
        lane = "text"
    else:
        plain = getattr(msg, "plain_text_body", None) or getattr(msg, "body", None) or ""
        md_text = str(plain)
        # Plain-text email bodies go through the TXT structurizer to
        # recover headings/lists before the shared pipeline.
        from any2md.converters.txt import structurize

        md_text = structurize(md_text)
        lane = "text"

    attachments = _extract_attachments(msg, output_dir, msg_path.stem)

    meta = {
        "subject": subject,
        "authors": authors,
        "recipients": recipients_list,
        "organization": None,
        "date": date,
        "keywords": [],
        "produced_by": "Microsoft Outlook",
        "attachments": attachments,
        "lane": lane,
    }
    return md_text, meta, attachments


def convert_msg(
    msg_path: Path,
    output_dir: Path,
    options: PipelineOptions | None = None,
    force: bool = False,
    strip_links_flag: bool = False,
) -> bool:
    if options is None:
        options = PipelineOptions(strip_links=strip_links_flag)

    if options.backend in ("pymupdf4llm", "mammoth", "docling"):
        print(
            f"  FAIL: {msg_path.name} -- backend {options.backend!r} is not "
            f"valid for MSG input (use the extract-msg backend).",
            file=sys.stderr,
        )
        return False

    out_name = sanitize_filename(msg_path.name)
    out_path = output_dir / out_name
    if out_path.exists() and not force:
        print(f"  SKIP (exists): {out_name}")
        return True

    try:
        if not has_extract_msg():
            print(
                f"  FAIL: {msg_path.name} -- extract-msg backend not installed.\n"
                f"  {_INSTALL_HINT_MSG}",
                file=sys.stderr,
            )
            return False

        md_text, meta, attachments = _extract_via_extract_msg(msg_path, output_dir)
        lane: Lane = meta["lane"]

        md_text, warnings = pipeline.run(md_text, lane, options)
        add_warnings(warnings)

        # Body may now start with a heading derived from the subject (we
        # prepend it when the body has none, so title derivation is clean).
        title_hint = meta["subject"]
        meta_obj = SourceMeta(
            title_hint=title_hint,
            authors=meta["authors"],
            organization=None,
            date=meta["date"],
            keywords=[],
            pages=None,
            word_count=len(md_text.split()),
            source_file=msg_path.name,
            source_url=None,
            doc_type="msg",
            extracted_via="extract-msg",
            lane=lane,
            produced_by=meta["produced_by"],
        )
        # Route subject/author/attachment extras through user overrides so
        # they appear in frontmatter without touching the reserved key set.
        overrides = {
            "recipients": meta["recipients"],
            "attachments": attachments,
        }
        if options.frontmatter_overrides:
            overrides.update(options.frontmatter_overrides)

        full = compose(md_text, meta_obj, options, overrides=overrides)

        output_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(out_path, full)
        wc = meta_obj.word_count or 0
        att_note = f", {len(attachments)} attachment(s)" if attachments else ""
        suffix = f", {len(warnings)} warning(s)" if warnings else ""
        if not is_quiet():
            print(f"  OK: {out_name} ({wc} words{att_note}{suffix})")
        return True

    except (OSError, ValueError, RuntimeError) as e:
        _logging.fail(f"{msg_path.name} -- {e}")
        return False
