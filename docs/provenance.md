# Provenance + signing — `inclusio.provenance`

Sprint 8 closes [Forcing Function #7](audit/strategy-2026.md) on the artefact
side. The engine already ships **SLSA build provenance** for the
wheel + sdist via `actions/attest-build-provenance` (see
`.github/workflows/release.yml`); Sprint 8 adds the per-PDF signal:

| Layer | Status | What it proves |
|---|---|---|
| SLSA build provenance | ✅ shipped (S4) | Wheel + sdist were built by *this* GitHub workflow from *this* commit. |
| **C2PA Content Credentials** | ✅ **shipped (S8)** | Per-PDF chain of custody: who, when, with which tools, AI disclosure. |
| **PAdES signature (eIDAS)** | ✅ **shipped (S8.5)** | Cryptographic signature over the PDF for legal admissibility in EU jurisdictions. B-B / B-T / B-LT / B-LTA baselines via pyhanko. |

## C2PA — `inclusio.provenance.c2pa`

### Install `c2patool`

The engine wraps the [`c2patool` reference implementation](https://github.com/contentauth/c2patool)
as a subprocess (same pattern as the Pandoc emitters). Install the
static binary:

```bash
# Linux: take the archive of the newest release; it unpacks to c2patool/c2patool
gh release download -R contentauth/c2patool -p '*linux-gnu.tar.gz'
tar xf ./*linux-gnu.tar.gz

# With a Rust toolchain
cargo install c2patool
```

### CLI

```bash
# Embed a C2PA manifest in a registered document
python -m inclusio.cli.build provenance --doc whisper-paper

# Production: sign with your own cert + key
python -m inclusio.cli.build provenance \
    --doc whisper-paper \
    --cert /path/to/cert.pem \
    --key  /path/to/key.pem \
    --strict     # exit 1 if test-cert fallback was used

# Print the credentials of the signed PDF; exit 1 if it has none, or
# if they are not valid
python -m inclusio.cli.build provenance --doc whisper-paper --verify
```

The output PDF lands at `build/<type>/<doc-stem>.c2pa.pdf`, or where
`--output` says. The original PDF is preserved. `--alg` names what the
key signs with: `es256` (the default), `es384`, `es512`, `ps256`,
`ps384`, `ps512` or `ed25519`. An RSA key needs one of the `ps` ones.

The signing was tried with `c2patool` 0.29.1. It embeds the manifest
without a file type that PDF/A-4f asks for: the signed copy still passes
PDF/UA-2 and WTPDF, but no longer PDF/A-4f. Keep the original as the
archive copy.

**One PDF cannot carry C2PA and PAdES at once.** Each covers the bytes of
the whole file. A PAdES signature on top makes the Content Credentials
invalid (`assertion.dataHash.mismatch`), and the other way round the PAdES
signature is no longer intact. Sign two copies.

### Python API

```python
from inclusio.provenance.c2pa import build_manifest_json, embed_manifest
from pathlib import Path

manifest = build_manifest_json(
    title="Whisper Paper",
    author="Sebastien Rousseau",
    publisher="Inclusio",
    date_published="2026-05-28",
    ai_disclosure="Drafted by Llama 3 8B; author edited.",
)

result = embed_manifest(
    pdf_path=Path("build/papers/whisper.pdf"),
    manifest_json=manifest,
    cert_path=Path("certs/euxis-prod.crt"),
    key_path=Path("certs/euxis-prod.key"),
)
print(result.pdf_path, result.manifest_bytes, "bytes")
```

### Manifest shape

The minimal manifest the engine emits:

```json
{
  "claim_generator": "inclusio/0.0.10",
  "title": "Whisper Paper",
  "format": "application/pdf",
  "assertions": [
    {
      "label": "stds.schema-org.CreativeWork",
      "data": {
        "@context": "https://schema.org",
        "@type": "CreativeWork",
        "name": "Whisper Paper",
        "author": [{"@type": "Person", "name": "Sebastien Rousseau"}],
        "publisher": {"@type": "Organization", "name": "Inclusio"},
        "datePublished": "2026-05-28"
      }
    },
    {
      "label": "c2pa.actions",
      "data": {
        "actions": [
          {
            "action": "c2pa.created",
            "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia"
          }
        ]
      }
    },
    {
      "label": "c2pa.training-mining",
      "data": {
        "entries": {
          "c2pa.ai_inference": {"use": "notAllowed"},
          "c2pa.ai_training":  {"use": "notAllowed"}
        },
        "disclosure": "Drafted by Llama 3 8B; author edited."
      }
    }
  ]
}
```

Without an AI disclosure the source type is `digitalCreation`, and the
last assertion is left out.

Callers can add their own assertions via the `extra_assertions=`
parameter — e.g. a Crossref DOI, an arXiv id, or an ORCID identifier.

### Verification

```bash
# Inspect the embedded manifest
c2patool --detailed build/papers/whisper.c2pa.pdf

# Or via the Python API
from inclusio.provenance.c2pa import verify_manifest
verify_manifest(Path("build/papers/whisper.c2pa.pdf"))
# → {"active_manifest": "...", "manifests": {...}}
```

### Why shell out

[`c2pa-python`](https://pypi.org/project/c2pa/) exists but ships a
12 MB native wheel. The engine aims to stay air-gap deployable
without binary Python deps — `c2patool` is a single static binary
that the operator can install at their own pace.

## PAdES — `inclusio.provenance.pades` (Sprint 8.5)

eIDAS-aligned PDF signature for legal admissibility in EU
jurisdictions (Regulation EU 910/2014 + ETSI EN 319 142). Wraps
[`pyhanko`](https://pyhanko.readthedocs.io/) as an optional
`[provenance]` extra.

### Install

```bash
pip install 'inclusio[provenance]'   # adds pyhanko>=0.22
```

### Baselines

| Baseline | What it includes | Use when |
|---|---|---|
| `B-B` | Signature + signer cert | Quick proof-of-author |
| `B-T` (current default) | B-B + RFC 3161 trusted timestamp | Survives cert expiration; tier-1 publications |
| `B-LT` | B-T + revocation data (CRL/OCSP) | Long-term archival; offline verification |
| `B-LTA` | B-LT + document timestamp re-signing | Decades-long archival; legal records; **eIDAS 2 qualified-signature default** |

> **2026 note on B-LTA:** under **eIDAS 2** (Regulation 2024/1183) B-LTA
> is the qualified-signature baseline for EU finance, health, and
> public-procurement archival. The inclusio default is still B-T because
> B-LTA adds ~50–100 KB per signature and requires a trusted CRL/OCSP
> source at sign time — pick B-LTA explicitly when your sector demands
> it, but expect B-LTA to become the inclusio default in v0.1 once the
> CRL fetching is wired up automatically.

### Python API

```python
from pathlib import Path
from inclusio.provenance.pades import sign_pdf

result = sign_pdf(
    pdf_path=Path("build/papers/whisper.pdf"),
    cert_path=Path("certs/euxis-prod.crt"),
    key_path=Path("certs/euxis-prod.key"),
    baseline="B-T",
    timestamp_url="http://timestamp.digicert.com",
    reason="Camera-ready publication",
    location="London, UK",
)
print(result.pdf_path, result.baseline, result.signed_with_test_cert)
```

### Verify

```python
from inclusio.provenance.pades import verify_pdf
status = verify_pdf(Path("build/papers/whisper.pades.pdf"))
print(status["intact"], status["valid"], status["trusted"])
```

### Generating a development cert

```bash
openssl req -x509 -newkey rsa:4096 -days 365 -nodes \
    -keyout key.pem -out cert.pem \
    -subj "/CN=Euxis Dev/O=Acme/C=GB"
```

The wrapper sets `signed_with_test_cert: true` when the CN contains
`test`, `sample`, `dev`, `demo`, or `localhost` — so CI gates with
`--strict` refuse to publish a dev-signed artefact.

## Reference

- [C2PA spec 2.0](https://c2pa.org/specifications/specifications/2.0/index.html)
- [c2patool docs](https://github.com/contentauth/c2patool)
- [eIDAS / PAdES](https://www.iso.org/standard/76376.html)
