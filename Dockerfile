# Dockerfile for the dockerized any-to-markdown system.
#
# Combines:
#   - any2md        (PDF / DOCX / HTML / TXT / URL -> Markdown)
#   - pptx2md       (PPTX -> Markdown, via the [presentation] extra)
#   - extract-msg   (MSG / Outlook -> Markdown, via the [msg] extra)
#   - docling       (high-fidelity PDF / DOCX, via the [high-fidelity] extra)
#
# Build:  docker build -t any2md .
# Use:    docker run --rm -v $(pwd)/input:/input -v $(pwd)/output:/output any2md -r -o /output /input

FROM python:3.12-slim-bookworm AS runtime

# ---- System dependencies ---------------------------------------------------
# libgomp1            : OpenMP runtime needed by torch (docling backend)
# libxml2 / libxslt1.1 / libmagic1 : lxml + libmagic for file-type detection
# tesseract-ocr + libtesseract5 : OCR used by --ocr-figures (docling do_ocr)
# poppler-utils       : OCRmyPDF for pre-processing scanned PDFs
# imagemagick + libmagickwand-dev : WMF -> PNG conversion inside pptx2md
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgomp1 \
        libxml2 \
        libxslt1.1 \
        libmagic1 \
        tesseract-ocr \
        libtesseract5 \
        poppler-utils \
        imagemagick \
        libmagickwand-dev \
    && rm -rf /var/lib/apt/lists/*

# ---- any2md package + all backends ----------------------------------------
WORKDIR /build
COPY pyproject.toml ./pyproject.toml
COPY any2md/ ./any2md/
COPY entrypoint.sh /build/entrypoint.sh

RUN pip install --no-cache-dir \
        -e ".[high-fidelity,presentation,msg,dev]" \
    && pip cache purge \
    && chmod +x /build/entrypoint.sh

# ---- Runtime configuration ------------------------------------------------
WORKDIR /work

# Docling stores its downloaded ML models under $HOME/.cache/docling so
# mounting that path lets models survive container rebuilds.
ENV ANY2MD_DOCLING_CACHE=1
ENV HOME=/root

# Tesseract binary location, for docling's OCR pipeline.
ENV TESSRACT_CMD=/usr/bin/tesseract

ENTRYPOINT ["/build/entrypoint.sh"]
CMD ["--help"]
