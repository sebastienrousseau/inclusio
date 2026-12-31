.PHONY: sign sign-test verify clean help

PYTHON ?= python3
# The document of example 01; build it there first (`make build`).
CONTENT ?= $(CURDIR)/../01-hello-world
INCLUSIO := $(PYTHON) -m inclusio.cli.build --content-dir $(CONTENT)

ALG     ?= es256
PDF_OUT ?= build/hello.c2pa.pdf

sign-test: ## Sign with c2patool's bundled test cert (dev only)
	$(INCLUSIO) provenance --doc hello --output $(PDF_OUT)

sign: ## Sign with --cert / --key (production)
	@test -n "$(CERT)" && test -n "$(KEY)" || { \
	  echo "Usage: make sign CERT=/path/to/cert.pem KEY=/path/to/key.pem [ALG=es256]"; exit 2; }
	$(INCLUSIO) provenance --doc hello \
	  --cert $(CERT) --key $(KEY) --alg $(ALG) --strict \
	  --output $(PDF_OUT)

verify: ## Verify the embedded manifest
	$(INCLUSIO) provenance --doc hello --output $(PDF_OUT) --verify

clean: ## Remove build/
	rm -rf build

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'
