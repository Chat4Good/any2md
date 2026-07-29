"""SAGE-compatible YAML frontmatter emitter.

See spec §3 (frontmatter contract) and §5.0 (SourceMeta dataclass).
This module is the single producer of the YAML block — converters
never touch YAML directly.
"""

from __future__ import annotations

import hashlib
import math
import re
import sys
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date as _date_cls
from typing import Any, Literal

from any2md import heuristics
from any2md.pipeline import Lane, PipelineOptions


_RESERVED_OVERRIDE_KEYS = frozenset(
    {
        "content_hash",
        "token_estimate",
        "recommended_chunk_level",
        "extracted_via",
        "source_file",
        "lane",
    }
)

_VALID_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


def _validate_keys(d: Mapping, *, path: str = "") -> None:
    """Recursively validate that every key matches ``_VALID_KEY_RE``.

    Raises ``ValueError`` on the first invalid key. ``path`` is the
    dotted prefix used to identify nested keys in the error message.
    """
    for k, v in d.items():
        full = f"{path}{k!r}"
        if not isinstance(k, str) or not _VALID_KEY_RE.match(k):
            raise ValueError(f"invalid frontmatter key: {full}")
        if isinstance(v, Mapping):
            _validate_keys(v, path=f"{path}{k}.")


def filter_reserved_overrides(
    overrides: Mapping[str, Any] | None,
    *,
    source_label: str = "overrides",
) -> dict[str, Any] | None:
    """Drop top-level reserved keys; emit stderr WARN per drop.

    Reserved keys are derived from the source document and must not be
    overridable via ``--meta``, ``--meta-file``, or ``.any2md.toml``.
    Nested dicts under non-reserved keys are returned untouched.
    """
    if overrides is None:
        return None
    out: dict[str, Any] = {}
    for k, v in overrides.items():
        if k in _RESERVED_OVERRIDE_KEYS:
            print(
                f"  WARN: ignoring {source_label} key {k!r} "
                f"— reserved (derived from source).",
                file=sys.stderr,
            )
            continue
        out[k] = v
    return out


def compute_content_hash(body: str) -> str:
    """SHA-256 of NFC-normalized, LF-line-ended body. SAGE §5.1.

    The body MUST be the post-pipeline output (after C1-C5). This function
    re-applies NFC and LF normalization defensively so callers can pass any
    string and get a stable hash.
    """
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def generate_document_id(
    body: str, prefix: str = "LOCAL", type_code: str = "DOC"
) -> str:
    """Generate an SAGE-conformant ``document_id`` from body content.

    Pattern: ``{PREFIX}-{YYYY}-{TYPE}-{SHA8}``.

    Used by ``--auto-id``. The ``SHA8`` is the first 8 hex chars of the
    NFC + LF body's SHA-256 (i.e. ``compute_content_hash(body)[:8]``),
    so two bodies that share a ``content_hash`` share an ``id``.
    """
    full_hash = compute_content_hash(body)
    return f"{prefix}-{_date_cls.today().year}-{type_code}-{full_hash[:8]}"


@dataclass
class SourceMeta:
    title_hint: str | None
    authors: list[str]
    organization: str | None
    date: str | None  # ISO-8601 YYYY-MM-DD
    keywords: list[str]
    pages: int | None  # PDFs only
    word_count: int | None  # DOCX/HTML/TXT (post-cleanup)
    source_file: str | None
    source_url: str | None
    doc_type: Literal["pdf", "docx", "pptx", "msg", "html", "txt"]  # v0.7-compat extension
    extracted_via: Literal[
        "docling",
        "pymupdf4llm",
        "mammoth+markdownify",
        "trafilatura",
        "trafilatura+bs4_fallback",
        "heuristic",
        "pptx2md",
        "extract-msg",
    ]
    lane: Lane
    # v1.0.2: software/tool that produced the source (PDF Creator field for
    # PDFs, Application field for DOCX). Distinct from `organization`, which
    # is the human/legal entity. Default None to keep existing call sites
    # working without churn.
    produced_by: str | None = None


def estimate_tokens(body: str) -> int:
    """Rough token estimate: ceil(chars / 4). Spec §3.2."""
    return math.ceil(len(body) / 4)


_H2_RE = re.compile(r"^##\s+\S.*$", re.MULTILINE)


def recommend_chunk_level(body: str) -> str:
    """Spec §3.2: h3 if any H2 section body > 1500 estimated tokens; else h2."""
    matches = list(_H2_RE.finditer(body))
    if not matches:
        return "h2"
    boundaries = [m.start() for m in matches] + [len(body)]
    for start, end in zip(boundaries, boundaries[1:]):
        section = body[start:end]
        if estimate_tokens(section) > 1500:
            return "h3"
    return "h2"


_H1_LINE_RE = re.compile(r"^#\s+\S.*$", re.MULTILINE)
_HEADING_LINE_RE = re.compile(r"^#{1,6}\s+\S")


def extract_abstract(body: str) -> str | None:
    """First non-heading paragraph >= 80 chars after H1, capped at 400.

    Returns None if no qualifying paragraph exists. Spec §3.2.
    """
    h1 = _H1_LINE_RE.search(body)
    if not h1:
        return None

    # Walk paragraphs after the H1 (split on blank lines).
    after = body[h1.end() :]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", after)]
    for para in paragraphs:
        if not para:
            continue
        if _HEADING_LINE_RE.match(para):
            continue
        if len(para) < 80:
            continue
        # Truncate at last sentence boundary <= 400.
        if len(para) <= 400:
            return para
        head = para[:400]
        last_dot = head.rfind(".")
        if last_dot >= 80:
            return head[: last_dot + 1]
        return head.rstrip() + "..."
    return None


# ——————————————————————————————————————————————
# OKF (Google Output-Knowledge Format) compatibility
# ——————————————————————————————————————————————
# When ``PipelineOptions.okf`` is True, any2md additionally emits the
# OKF v0.2 frontmatter subset so generated Markdown can be ingested
# directly by an OKF bundle pipeline (see okf-hdb-conversion-strategy.md).
# Source formats that don't map to a concrete OKF concept type use the
# ``Custom:`` prefix, which the OKF conformance tests explicitly allow.
OKF_TYPE_MAP: dict[str, str] = {
    "msg": "Email Thread",
    "pdf": "Custom:Document",
    "docx": "Custom:Document",
    "html": "Custom:Document",
    "txt": "Custom:Document",
    "pptx": "Custom:Presentation",
}


def _okf_producer() -> str:
    """Producer token ``<name>/<version>`` for OKF ``generated.by``."""
    try:
        from any2md import __version__

        return f"any2md/{__version__}"
    except Exception:
        return "any2md/1.0"


def _okf_resource(meta: SourceMeta) -> str:
    """Canonical OKF resource path pointing back to the source artifact."""
    if meta.source_file:
        return f"/documents/{meta.source_file}"
    if meta.source_url:
        return meta.source_url
    return "/documents/untitled"


def _okf_slug(text: str) -> str:
    """URL/file-safe slug: lowercase, alnum/dot/dash, spaces -> dashes."""
    text = text.lower().strip()
    text = re.sub(r"[^\w.\s-]", "", text)
    text = re.sub(r"[\s]+", "-", text)
    return text.strip("-") or "untitled"


def _okf_description(body: str) -> str:
    """Short OKF ``description``: abstract (≤300) or first 300 chars."""
    abstract = extract_abstract(body)
    if abstract:
        return abstract[:300]
    # First non-empty text (strip leading heading markers).
    text = re.sub(r"^[#\s\d.]+\s*", "", body.lstrip())
    return text[:300].strip()


def _okf_tags(meta: SourceMeta) -> list[str]:
    """OKF ``tags``: source type + keywords, each ≤50 chars, deduped."""
    tags: list[str] = []
    seen: set[str] = set()
    for t in [meta.doc_type, *meta.keywords]:
        if not t:
            continue
        val = str(t)[:50]
        if val and val not in seen:
            seen.add(val)
            tags.append(val)
    if not tags:
        tags = ["document"]
    return tags


def build_okf_meta(meta: SourceMeta, body: str) -> dict[str, Any]:
    """Build the OKF-compatible frontmatter subset.

    Returns the ordered field map: ``type``, ``description``, ``resource``,
    ``tags``, ``generated``, ``sources`` — matching the OKF v0.2 shape
    asserted by the okf-unit-tests conformance suite.
    """
    resource = _okf_resource(meta)
    today = _date_cls.today().isoformat()
    return {
        "type": OKF_TYPE_MAP.get(meta.doc_type, f"Custom:{meta.doc_type}"),
        "description": _okf_description(body),
        "resource": resource,
        "tags": _okf_tags(meta),
        "generated": {
            "by": _okf_producer(),
            "at": today,
        },
        "sources": [
            {
                "id": _okf_slug(meta.source_file or meta.source_url or "document"),
                "resource": resource,
                "title": meta.title_hint or meta.source_file or meta.source_url or "document",
            }
        ],
    }


_FIRST_H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
_MD_EMPHASIS_RE = re.compile(r"[*_]+")


def derive_title(body: str, title_hint: str | None, fallback: str) -> str:
    """Pick title: first H1, else hint, else cleaned filename stem."""
    m = _FIRST_H1_RE.search(body)
    if m:
        title = _MD_EMPHASIS_RE.sub("", m.group(1)).strip()
        if title:
            return title
    if title_hint:
        return title_hint.strip()
    stem = fallback.rsplit(".", 1)[0]
    return stem.replace("_", " ").strip() or "Untitled"


def _yaml_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )


def _emit_value(value: Any) -> str:
    """Emit a scalar or simple list as YAML (one line)."""
    if value is None:
        return '""'
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{_yaml_escape(value)}"'
    if isinstance(value, (int, float)):
        return str(value)
    raise TypeError(f"unsupported scalar: {type(value)}")


def _emit_array(values: list[str]) -> str:
    if not values:
        return "[]"
    items = ", ".join(_emit_value(v) for v in values)
    return f"[{items}]"


def _normalize_body(body: str) -> str:
    """Normalize body to NFC + LF endings, ensuring trailing newline."""
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    body = unicodedata.normalize("NFC", body)
    if not body.endswith("\n"):
        body += "\n"
    return body


def _build_fields(
    body: str, meta: SourceMeta, options: PipelineOptions
) -> dict[str, Any]:
    """Build the ordered field map for the SAGE frontmatter block.

    Returns an insertion-ordered dict matching spec §3.2-3.4. Only fields
    that should be emitted are present; conditional fields (e.g. ``pages``,
    ``keywords``, ``abstract_for_rag``) are omitted when empty so callers
    can tell "absent" apart from "blank".
    """
    fallback = meta.source_file or meta.source_url or "untitled"
    title_raw = derive_title(body, meta.title_hint, fallback)
    arxiv_id = heuristics.is_arxiv_filename(meta.source_file or "")
    title = heuristics.refine_title(
        title_raw,
        body,
        source_url=meta.source_url,
        profile=options.profile,
    )
    content_hash = compute_content_hash(body)
    token_est = estimate_tokens(body)
    chunk_level = recommend_chunk_level(body)
    abstract_raw = extract_abstract(body) if token_est >= 500 else None
    abstract = (
        heuristics.refine_abstract(abstract_raw, body, profile=options.profile)
        if token_est >= 500
        else None
    )
    # Author chain — only invoke heuristics when meta.authors is empty.
    # Caller-supplied authors (e.g. from extractor metadata) take priority.
    authors = list(meta.authors)
    if not authors:
        authors = heuristics.extract_authors(
            body,
            title_hint=meta.title_hint,
            arxiv_id=arxiv_id,
            arxiv_lookup_enabled=options.arxiv_lookup,
            profile=options.profile,
        )
    today = _date_cls.today().isoformat()
    fm_date = meta.date or today

    if options.auto_id:
        doc_id = generate_document_id(
            body,
            prefix=options.auto_id_prefix,
            type_code=options.auto_id_type_code,
        )
    else:
        doc_id = ""

    fields: dict[str, Any] = {}
    fields["title"] = title
    fields["document_id"] = doc_id
    fields["version"] = "1"
    fields["date"] = fm_date
    fields["status"] = "draft"
    fields["document_type"] = ""
    fields["content_domain"] = []
    fields["authors"] = authors
    fields["organization"] = meta.organization or ""
    fields["generation_metadata"] = {"authored_by": "unknown"}
    fields["content_hash"] = content_hash
    if meta.keywords:
        fields["keywords"] = list(meta.keywords)
    fields["token_estimate"] = token_est
    fields["recommended_chunk_level"] = chunk_level
    if abstract:
        fields["abstract_for_rag"] = abstract
    # any2md extension fields (preserved from v0.7 for traceability)
    if meta.source_file:
        fields["source_file"] = meta.source_file
    if meta.source_url:
        fields["source_url"] = meta.source_url
    fields["type"] = meta.doc_type  # v0.7-compat field (spec §3.2)
    fields["extracted_via"] = meta.extracted_via  # v1.0 provenance extension
    if meta.produced_by is not None:
        fields["produced_by"] = meta.produced_by  # v1.0.2 extension (spec §6.1)
    if meta.pages is not None:
        fields["pages"] = meta.pages
    if meta.word_count is not None:
        fields["word_count"] = meta.word_count

    # OKF compatibility mode: remap ``type`` to an OKF concept type and
    # add the OKF subset (description/resource/tags/generated/sources).
    # SAGE fields are preserved; ``abstract_for_rag`` is dropped since
    # ``description`` now carries the abstract.
    if options.okf:
        _apply_okf_fields(fields, meta, body)

    return fields


def _apply_okf_fields(
    fields: dict[str, Any], meta: SourceMeta, body: str
) -> None:
    """Overlay OKF fields onto the SAGE field map (in place)."""
    okf = build_okf_meta(meta, body)
    # Preserve SAGE field order; override ``type`` in place, append the
    # rest. ``type`` is intentionally NOT reserved so a user's
    # ``--meta type=...`` override still wins (applied later by
    # frontmatter._deep_merge in compose()).
    if "type" in fields:
        fields["type"] = okf["type"]
    for key in ("description", "resource", "tags", "generated", "sources"):
        if key not in fields:
            fields[key] = okf[key]
    # In OKF mode the abstract is surfaced as `description`; the verbose
    # SAGE `abstract_for_rag` would be redundant, so drop it.
    fields.pop("abstract_for_rag", None)


def _deep_merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge ``overrides`` into ``base`` and return a new dict.

    Nested dicts merge recursively; lists and scalars from ``overrides``
    replace those in ``base`` (no list extension). Override-only keys are
    appended to the end of the field map in their iteration order.
    """
    out = dict(base)
    for key, val in overrides.items():
        if key in out and isinstance(out[key], dict) and isinstance(val, dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = val
    return out


def _emit_field(key: str, value: Any, lines: list[str]) -> None:
    """Emit one ``key: value`` line (or block) into ``lines``."""
    if isinstance(value, dict):
        lines.append(f"{key}:")
        for subkey, subval in value.items():
            lines.append(f"  {subkey}: {_emit_value(subval)}")
        return
    if isinstance(value, list):
        if value and all(isinstance(item, Mapping) for item in value):
            # Block-style list of mappings (e.g. OKF ``sources``).
            lines.append(f"{key}:")
            for item in value:
                first = True
                for subkey, subval in item.items():
                    prefix = "  - " if first else "    "
                    lines.append(f"{prefix}{subkey}: {_emit_value(subval)}")
                    first = False
            return
        # String-lists (and empty lists) stay inline (matches SAGE §3 fields).
        lines.append(f"{key}: {_emit_array([str(v) for v in value])}")
        return
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        lines.append(f"{key}: {value}")
        return
    # Default: scalar/string emission.
    lines.append(f"{key}: {_emit_value(value)}")


def _emit_yaml_with_body(fields: dict[str, Any], body: str) -> str:
    """Serialize ``fields`` as YAML frontmatter and concatenate ``body``."""
    lines: list[str] = ["---"]
    for key, value in fields.items():
        _emit_field(key, value, lines)
    lines.append("---")
    lines.append("")  # blank line separator
    return "\n".join(lines) + "\n" + body


def compose(
    body: str,
    meta: SourceMeta,
    options: PipelineOptions,
    overrides: dict[str, Any] | None = None,
) -> str:
    """Build a complete SAGE-compatible Markdown document.

    Steps:
    1. Normalize body to NFC + LF endings (matches content_hash invariant).
    2. Derive title, content_hash, token_estimate, chunk_level, abstract.
    3. Deep-merge ``overrides`` (from ``--meta`` / ``--meta-file`` /
       ``.any2md.toml``) over the derived field map.
    4. Emit YAML frontmatter in spec §3.2-3.4 order and concatenate the body.
    """
    body = _normalize_body(body)
    overrides = filter_reserved_overrides(overrides, source_label="compose()")
    if overrides:
        _validate_keys(overrides)
    fields = _build_fields(body, meta, options)
    if overrides:
        fields = _deep_merge(fields, overrides)
    return _emit_yaml_with_body(fields, body)
