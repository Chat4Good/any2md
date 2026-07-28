# Makefile — convenience targets for the dockerized any2md system.
IMG ?= any2md
IN  ?= ./input
OUT ?= ./output

.PHONY: help build up down clean shell run test

help:
	@echo "any2md docker targets:"
	@echo "  make build   - build the Docker image"
	@echo "  make up      - build + run over ./input -> ./output"
	@echo "  make down    - stop + remove containers"
	@echo "  make shell   - run a shell in the image"
	@echo "  make run ARGS=... - run any2md with custom args (e.g. make run ARGS='-f report.pdf')"
	@echo "  make clean   - remove output dir + image"

build:
	docker build -t $(IMG) .

up: build
	mkdir -p $(IN) $(OUT)
	docker run --rm \
		-v $(CURDIR)/$(IN):/input:ro \
		-v $(CURDIR)/$(OUT):/output \
		$(IMG) -r -o /output /input

down:
	docker rm -f $(IMG) 2>/dev/null || true

shell:
	docker run --rm -it \
		-v $(CURDIR)/$(IN):/input:ro \
		-v $(CURDIR)/$(OUT):/output \
		$(IMG) --help

run: build
	docker run --rm \
		-v $(CURDIR)/$(IN):/input:ro \
		-v $(CURDIR)/$(OUT):/output \
		$(IMG) $(ARGS)

test: build
	docker run --rm \
		-v $(CURDIR):/src \
		$(IMG) python -m pytest tests/unit -q

clean:
	rm -rf $(OUT)
	docker rmi -f $(IMG) 2>/dev/null || true
