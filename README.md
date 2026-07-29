<p align="center">
  <img src="assets/logo.png" alt="any2md" width="500"/>
</p>

# any2md

**A dockerized "any-to-markdown" system.** Convert **DOCX, PPTX, MSG,
PDF, HTML** files (and web URLs) into one consistent shape of clean
Markdown with YAML frontmatter — ready to feed a RAG ingestion pipeline.

This is the combination of two upstream projects into a single tool:

| Backend | Source | Handles |
|---|---|---|
| `pymupdf4llm` / `docling` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **PDF** |
| `mammoth` / `docling` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **DOCX** |
| `pptx2md` + `python-pptx` | [ssine/pptx2md](https://github.com/ssine/pptx2md) | **PPTX** |
| `extract-msg` | [tinautoflora/extract-msg](https://github.com/tinautoflora/extract-msg) | **MSG** (Outlook) |
| `trafilatura` / `markdownify` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **HTML** / **URL** |
| heuristic `structurize` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **TXT** |

Every input produces the same **SAGE-compatible YAML frontmatter**
(`title`, `authors`, `content_hash`, `token_estimate`,
`recommended_chunk_level`, …), a reproducible SHA-256 `content_hash`,
and NFC-normalized, LF-line-ended bodies. One stable shape, regardless of
the source format.

## What's new (pptx2md + extract-msg integration)

- **PPTX support** (`converters/pptx.py`): reuses the upstream `pptx2md`
  package for slide parsing — titles, lists, tables, images, multi-column
  detection — and funnels its Markdown through any2md's structured-lane
  post-processing pipeline and frontmatter contract. Images are extracted
  to `<output>/images/<stem>/` with rewritten relative links.
- **MSG support** (`converters/msg.py`): reads Outlook `.msg` emails via
  `extract-msg` — subject→title, sender→author, date, HTML/plain body
  (→`markdownify` / TXT structurize), and saves attachments to
  `<output>/attachments/<stem>/`.
- **Dockerized**: a single `Dockerfile` (plus `docker-compose.yml`) ships
  all backends together with OCR tooling (tesseract, poppler, imagemagick).

## Installation

### From source (development / Docker build context)

```bash
pip install -e ".[high-fidelity,presentation,msg,dev]"
```

Extras:
- `[high-fidelity]` — Docling backend (PDF/DOCX), ~2 GB of ML models.
- `[presentation]` — `pptx2md` (PPTX backend).
- `[msg]` — `extract-msg` (MSG backend).

### Docker (recommended)

```bash
make build          # docker build -t any2md .
mkdir -p input output
# drop PDFs, DOCX, PPTX, MSG, HTML, TXT into ./input
make up             # docker compose up  -> converts ./input -> ./output
```

See [DOCKER.md](DOCKER.md) for volumes, OCR, and the model cache.

## Usage

Convert a single file (any supported format):

```bash
any2md report.pdf
any2md proposal.docx
any2md slides.pptx
any2md meeting.msg
any2md page.html
any2md notes.txt
any2md https://en.wikipedia.org/wiki/Retrieval-augmented_generation
```

Batch a directory, or mix formats/URLs in one call:

```bash
any2md -r -o ./out ./corpus/
any2md report.pdf ./html_dump/ notes.txt https://example.com/article
```

### Useful flags

| Flag | Effect |
|---|---|
| `-r` / `--recursive` | Recurse into subdirectories |
| `-o DIR` / `--output-dir` | Output directory (default `./Text`) |
| `-f` / `--force` | Overwrite existing `.md` files |
| `-H` / `--high-fidelity` | Force the Docling backend (PDF/DOCX) |
| `--ocr-figures` | OCR text inside figures (Docling; implies `-H`) |
| `--save-images` | Save extracted images (`/output/images/...`) |
| `--okf` | Emit an OKF v0.2-compatible frontmatter subset (`type` remapped to an OKF concept type, plus `description`/`resource`/`tags`/`generated`/`sources`) alongside SAGE fields; output is consumable by an OKF bundle pipeline. See [docs/okf.md](docs/okf.md). |
| `--backend docling\|pymupdf4llm\|mammoth` | Force a backend |
| `--meta key=val` | Override frontmatter fields |
| `--auto-id` | Generate an SAGE `document_id` |
| `--strict` | Treat warnings as errors (exit 3) |

> PPTX always uses the `pptx2md` backend (layout-preserving). Forcing
> `--backend pymupdf4llm`/`mammoth` on a PPTX is rejected.
> MSG always uses the `extract-msg` backend.

## The output format

Every file shares the same frontmatter block. A DOCX conversion looks
like:

```markdown
---
title: "Safety Alignment Effectiveness in LLMs"
document_id: ""
version: "1"
date: "2026-03-15"
status: "draft"
document_type: ""
content_domain: []
authors:
  - "Rock Lambros"
organization: ""
generation_metadata:
  authored_by: "unknown"
content_hash: "a3f1...c91d"
token_estimate: 18420
recommended_chunk_level: "h3"
keywords: []
source_file: "safety-alignment.docx"
type: "docx"
extracted_via: "docling"
---

# Safety Alignment Effectiveness in LLMs
...
```

Key invariants (see `docs/output-format.md` for the full reference):

- **`content_hash`** — SHA-256 of the NFC-normalized, LF body. Reproducible
  across runs/backends so downstream caches only invalidate on real change.
- **`token_estimate`** — `ceil(len(body)/4)`, stable across runs.
- **`recommended_chunk_level`** — `h3` when any H2 section exceeds 1500
  tokens, else `h2`.
- **Heading hierarchy** — single H1, no skipped levels.
- **`extracted_via` / `type`** — provenance + source extension, retained
  for every format (`pptx2md`/`extract-msg`/etc.).

## OKF compatibility

any2md can emit a subset of Google Output-Knowledge Format (OKF) v0.2
frontmatter so its Markdown drops straight into an OKF bundle pipeline.
Enable it with `--okf`:

```bash
any2md --okf -r ./corpus -o ./okf-bundle
```

`--okf` keeps the SAGE fields and **also** adds the OKF subset: `type` is
remapped from the source extension to an OKF concept type, and
`description`, `resource`, `tags`, `generated`, and `sources` are emitted.

| Source format | OKF `type` |
|:---:|:---:|
| `.msg` | `Email Thread` |
| `.pptx` | `Custom:Presentation` |
| `.pdf` / `.docx` / `.html` / `.txt` | `Custom:Document` |

Formats without a concrete OKF concept type use the `Custom:` prefix,
which the OKF conformance tests explicitly allow. Override the mapping
with an explicit, non-reserved value:

```bash
any2md --okf --meta type="Report Section" report.pdf
```

> `type` is intentionally **not** reserved, so `--meta type=...` always
> wins over the auto mapping. See [docs/okf.md](docs/okf.md) for the
> full reference and the conformance checks (covered by
> `tests/unit/test_okf_frontmatter.py`).

## Architecture

any2md uses a two-lane post-processing pipeline (one for layout-trustworthy
backends like Docling; one for text-repair-heavy backends like
pymupdf4llm/trafilatura/structurize), both converging on a shared cleanup
pass (NFC, soft-hyphen/ligature/quote normalization, HTML-entity decoding,
footer/header stripping, TOC dedupe). See [docs/architecture.md](docs/architecture.md).

## Configuration

Frontmatter overrides work everywhere via `--meta KEY=VAL`:

```bash
any2md --meta organization=OWASP --meta authors="Alice, Bob" paper.pdf
```

Persistent defaults live in `.any2md.toml` (auto-discovered by walking up
from cwd). See [docs/cli-reference.md](docs/cli-reference.md).

## Security

any2md handles untrusted inputs (URLs, files of unknown provenance):

- **SSRF protection** on URL fetching — private/reserved/loopback/link-local
  IPs rejected (incl. across redirects); only `http(s)://` accepted.
- **File size limits** — `--max-file-size` (default 100 MB); oversize
  streams are aborted mid-read.
- **Symlink-safe writes** — output writes refuse to follow symlinks
  (TOCTOU-safe atomic write).
- **No execution of embedded code** — DOCX macros, PDF JavaScript actions,
  and HTML `<script>` blocks are never evaluated; inputs are read for text
  only.

## Development

```bash
pip install -e ".[high-fidelity,presentation,msg,dev]"
pytest tests/unit -q            # fast unit tests
pytest tests/integration -q     # end-to-end (needs backends)
```

Generate test fixtures: `python tests/fixtures/make_fixtures.py`.

## License

MIT.
