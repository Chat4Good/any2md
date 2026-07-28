# any2md — Dockerized "Any-to-Markdown"

A single container that converts **PDF, DOCX, PPTX, MSG, HTML, TXT** (and
URLs) into clean, LLM-ready Markdown with YAML frontmatter — ready to feed a
RAG ingestion pipeline.

Built on top of two upstream projects, combined into one tool:

| Backend | Source | Handles | Optional extra |
|---|---|---|---|
| `pymupdf4llm` / `docling` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **PDF** | `[high-fidelity]` |
| `mammoth` / `docling` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **DOCX** | (default / `[high-fidelity]`) |
| `pptx2md` + `python-pptx` | [ssine/pptx2md](https://github.com/ssine/pptx2md) | **PPTX** | `[presentation]` |
| `extract-msg` | [tinautoflora/extract-msg](https://github.com/tinautoflora/extract-msg) | **MSG** (Outlook) | `[msg]` |
| `trafilatura` / `markdownify` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **HTML** / **URL** | (default) |
| heuristic `structurize` | [rocklambros/any2md](https://github.com/rocklambros/any2md) | **TXT** | (default) |

Every output shares the same **SAGE-compatible YAML frontmatter** shape
(`title`, `authors`, `content_hash`, `token_estimate`, `recommended_chunk_level`,
etc.), a reproducible SHA-256 `content_hash`, and NFC-normalized, LF-line-ended
bodies — so you get one consistent Markdown shape regardless of the input format.

## Quick start

```bash
# 1. Build the image
make build          # or: docker build -t any2md .

# 2. Drop your documents into ./input
mkdir -p input output
# ... copy PDFs, DOCX, PPTX, MSG, HTML, TXT into ./input ...

# 3. Convert the whole directory
make up             # or: docker run --rm -v $(pwd)/input:/input:ro \
                                 -v $(pwd)/output:/output any2md -r -o /output /input

# 4. (or) convert a single file
make run ARGS='-o /output report.pptx'
#      convert a URL
make run ARGS='https://en.wikipedia.org/wiki/Retrieval-augmented_generation'
```

Results land in `./output` (by default under `Text/` inside the container;
override with `-o`).

## docker-compose

```bash
docker compose build
docker compose up     # reads ./input -> writes ./output
```

The `docling-models` named volume caches the large Docling ML models so they
aren't re-downloaded on every run.

## CLI flags (inside the container)

any2md forwards all its flags. Highlights relevant to the combined system:

| Flag | Effect |
|---|---|
| `-r` | Recurse into subdirectories |
| `-o /output` | Output directory |
| `-f` | Overwrite existing `.md` files |
| `-H` / `--high-fidelity` | Force the Docling backend (PDF/DOCX) |
| `--ocr-figures` | OCR text inside figures (Docling, implies `-H`) |
| `--save-images` | Save extracted images (`/output/images/...`) |
| `--backend docling\|pymupdf4llm\|mammoth` | Force a backend |
| `--meta key=val` | Override frontmatter fields |
| `--strict` | Treat warnings as errors (exit 3) |

> PPTX always uses the `pptx2md` backend (layout-preserving). `--backend
> pymupdf4llm`/`mammoth` on a PPTX is a clear error.

## What each format produces

- **PDF** → Docling (structured) lane by default when `[high-fidelity]` is
  installed; `pymupdf4llm` fallback otherwise. Scanned PDFs need OCRmyPDF
  first, or `--ocr-figures`.
- **DOCX** → Docling by default (preserves tables/merged cells); `mammoth`
  fallback.
- **PPTX** → `pptx2md`: titles, lists, tables, images, multi-column detection;
  output runs through the structured lane + frontmatter. Images saved under
  `/output/images/<stem>/`.
- **MSG** → `extract-msg`: subject→title, sender→author, date, HTML/plain
  body→Markdown. Attachments saved under `/output/attachments/<stem>/`.
- **HTML / URL** → `trafilatura` (boilerplate-stripped).
- **TXT** → heuristic `structurize` (heading/list/code inference).

## Building the image yourself

```bash
docker build -t any2md .
```

The image is based on `python:3.12-slim-bookworm` and installs:
`tesseract-ocr`, `poppler-utils` (OCRmyPDF), `imagemagick` + `libmagickwand`
(WMF→PNG for pptx2md), `libmagic`, and the full Python toolkit
(`any2md[high-fidelity,presentation,msg,dev]`).

### System prerequisites for the build

Docker with multi-platform support (the docling/torch wheels are `linux/amd64`
and `linux/aarch64` binaries). Build time is several minutes on first run as
the large ML wheels download (~2–3 GB).

## Security

- URL fetching is SSRF-guarded (private/reserved/loopback IPs rejected,
  scheme allowlist of `http/https`, file size bounded).
- Output writes refuse to follow symlinks (TOCTOU-safe atomic write).
- PDFs, DOCX, and HTML are read for text only — no embedded macros, PDF
  JavaScript actions, or `<script>` blocks are executed.

See the full any2md [Security](../any2md/Security.md) notes once built.

## Development

```bash
make shell              # drop into the image with your code mounted
```

Run the unit test suite inside the container:

```bash
docker run --rm -v $(pwd):/src any2md python -m pytest tests/unit -q
```
