"""OKF (Google Output-Knowledge Format) frontmatter conformance tests.

Mirrors the assertions in okf-unit-tests/layer3_okf_generation.py so that
any2md ``--okf`` output is consumable by an OKF bundle pipeline.

Run: pytest tests/unit/test_okf_frontmatter.py -q
"""

import yaml

from any2md.frontmatter import (
    SourceMeta,
    compose,
    build_okf_meta,
    OKF_TYPE_MAP,
)
from any2md.pipeline import PipelineOptions


# Reused across the OKF test suites (okf-unit-tests/conftest.py).
_VALID_OKF_TYPES = {
    "Procedure Section",
    "Report Section",
    "Email Thread",
    "Structured Dataset",
    "Reference",
    "Policy",
}


def _parse_frontmatter(md: str) -> tuple[dict, str]:
    """Split a composed document into (frontmatter_dict, body)."""
    assert md.startswith("---\n"), md[:20]
    close = md.index("\n---\n", 4)
    fm = yaml.safe_load(md[4:close])
    body = md[close + 5 :]
    return fm, body


def _msg_meta() -> SourceMeta:
    return SourceMeta(
        title_hint="Permit Renewal — PTW-WAH-84",
        authors=["Rizwan Halid"],
        organization="Kelang Baru Construction",
        date="2026-05-08",
        keywords=["permit", "PTW-WAH-84"],
        pages=2,
        word_count=312,
        source_file="Email 35.msg",
        source_url=None,
        doc_type="msg",
        extracted_via="extract-msg",
        lane="text",
        produced_by="Outlook",
    )


def _okf_options() -> PipelineOptions:
    return PipelineOptions(okf=True)


# —— type mapping ——

def test_okf_type_for_email_thread():
    fm, _ = _parse_frontmatter(
        compose("# Subject\n\nBody referencing PTW-WAH-84.", _msg_meta(), _okf_options())
    )
    assert fm["type"] == "Email Thread"
    assert fm["type"] in _VALID_OKF_TYPES


def test_okf_type_custom_prefix_for_generic_formats():
    via_by_ext = {
        "pdf": "pymupdf4llm",
        "docx": "mammoth+markdownify",
        "html": "trafilatura",
        "txt": "heuristic",
        "pptx": "pptx2md",
    }
    for ext in ("pdf", "docx", "html", "txt", "pptx"):
        meta = _msg_meta()
        meta.doc_type = ext  # type: ignore[assignment]
        meta.extracted_via = via_by_ext[ext]  # type: ignore[assignment]
        fm, _ = _parse_frontmatter(
            compose("# Title\n\nBody text.", meta, _okf_options())
        )
        okf_type = OKF_TYPE_MAP[ext]
        assert fm["type"] == okf_type
        # Conforms to the OKF enum *or* uses the Custom: prefix.
        assert (
            fm["type"] in _VALID_OKF_TYPES
            or str(fm["type"]).startswith("Custom:")
        ), f"non-conforming okf type for {ext}: {fm['type']}"


def test_okf_type_default_is_custom_unknown():
    meta = _msg_meta()
    meta.doc_type = "unknownfmt"  # type: ignore[assignment]  # unknown extension
    fm, _ = _parse_frontmatter(compose("# T\n\nBody.", meta, _okf_options()))
    assert str(fm["type"]).startswith("Custom:")
    assert fm["type"] == "Custom:unknownfmt"


# —— description / resource / tags / generated / sources ——

def test_okf_description_is_nonempty_string():
    body = "# Title\n\nThis is the first paragraph of the document, " \
           "which runs for well over one hundred characters so the " \
           "abstract extractor picks it up as a summary.\n\n" \
           "Second paragraph."
    fm, _ = _parse_frontmatter(compose(body, _msg_meta(), _okf_options()))
    assert isinstance(fm["description"], str)
    assert len(fm["description"]) > 0


def test_okf_resource_points_to_documents_path():
    fm, _ = _parse_frontmatter(
        compose("# T\n\nBody.", _msg_meta(), _okf_options())
    )
    assert fm["resource"] == "/documents/Email 35.msg"
    assert fm["resource"] != ""


def test_okf_resource_uses_source_url_when_no_file():
    meta = _msg_meta()
    meta.source_file = None
    meta.source_url = "https://example.com/article.html"
    fm, _ = _parse_frontmatter(compose("# T\n\nBody.", meta, _okf_options()))
    assert fm["resource"] == "https://example.com/article.html"


def test_okf_tags_are_list_of_short_strings():
    fm, _ = _parse_frontmatter(
        compose("# T\n\nBody.", _msg_meta(), _okf_options())
    )
    assert isinstance(fm["tags"], list)
    assert len(fm["tags"]) >= 1
    for tag in fm["tags"]:
        assert isinstance(tag, str)
        assert len(tag) <= 50


def test_okf_generated_uses_producer_version_convention():
    fm, _ = _parse_frontmatter(
        compose("# T\n\nBody.", _msg_meta(), _okf_options())
    )
    by = fm["generated"]["by"]
    assert "/" in by or by.startswith("human:")


def test_okf_sources_have_required_resource():
    fm, _ = _parse_frontmatter(
        compose("# T\n\nBody.", _msg_meta(), _okf_options())
    )
    sources = fm.get("sources", [])
    assert len(sources) >= 1
    for src in sources:
        assert "resource" in src
        assert src["resource"] != ""
        assert "id" in src
        assert "title" in src


# —— Sage fields preserved, override wins ——

def test_okf_mode_preserves_sage_fields():
    fm, _ = _parse_frontmatter(
        compose("# T\n\nBody runs long enough to be abstracted here.", _msg_meta(), _okf_options())
    )
    for sage_key in ("content_hash", "token_estimate", "recommended_chunk_level",
                     "title", "date", "authors"):
        assert sage_key in fm, f"missing sage field {sage_key}"


def test_okf_meta_helper_round_trips():
    okf = build_okf_meta(_msg_meta(), "# T\n\nBody.")
    assert okf["type"] == "Email Thread"
    assert "/documents/Email 35.msg" in okf["resource"]
    assert isinstance(okf["tags"], list)


def test_user_meta_type_overrides_okf_mapping():
    """``--meta type=...`` is not reserved, so it wins over --okf mapping."""
    options = PipelineOptions(okf=True)
    overrides = {"type": "Report Section"}
    fm, _ = _parse_frontmatter(
        compose("# T\n\nBody.", _msg_meta(), options, overrides=overrides)
    )
    assert fm["type"] == "Report Section"
    assert fm["type"] in _VALID_OKF_TYPES


def test_okf_off_leaves_sage_type_as_source_ext():
    """Default (no --okf) keeps the v0.7-compat source-extension type."""
    fm, _ = _parse_frontmatter(
        compose("# T\n\nBody.", _msg_meta(), PipelineOptions())
    )
    assert fm["type"] == "msg"
    # OKF-only keys absent by default.
    for okf_key in ("description", "resource", "tags", "generated", "sources"):
        assert okf_key not in fm, f"{okf_key} unexpectedly present without --okf"
