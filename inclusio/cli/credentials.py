# SPDX-FileCopyrightText: 2026 Sebastien Rousseau <sebastienrousseau@users.noreply.github.com>
# SPDX-License-Identifier: Apache-2.0 OR MIT
"""What `inclusio provenance` does with one built PDF: sign it or check it."""

import json
import subprocess
import sys
from pathlib import Path

from inclusio.provenance import c2pa


def add_arguments(parser):
    """Add the options of `inclusio provenance`."""
    parser.add_argument(
        "--doc", required=True, help="Registered document id (must already be built)."
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Where the signed PDF goes (default: <name>.c2pa.pdf beside the built one).",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help=(
            "Do not sign: print the credentials of the signed PDF, "
            "and exit 1 if it has none or they are not valid."
        ),
    )
    parser.add_argument(
        "--cert",
        default=None,
        help="Path to PEM-encoded X.509 signing certificate.",
    )
    parser.add_argument(
        "--key",
        default=None,
        help="Path to the PEM-encoded private key for --cert.",
    )
    parser.add_argument(
        "--alg",
        choices=c2pa.SIGNING_ALGORITHMS,
        default="es256",
        metavar="ALG",
        help=f"What --key signs with: {', '.join(c2pa.SIGNING_ALGORITHMS)} (default: es256).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if the PDF was signed with c2patool's test cert (CI gate).",
    )


def _stop(message):
    """Say what is wrong and end with status 1."""
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def run(args, doc, meta, pdf_path):
    """Sign *pdf_path*, or with `--verify` read its credentials."""
    if bool(args.cert) != bool(args.key):
        _stop("--cert and --key go together")
    signed = Path(args.output) if args.output else pdf_path.with_suffix(".c2pa.pdf")
    if signed.resolve() == pdf_path.resolve():
        _stop("--output names the built PDF itself")
    try:
        if args.verify:
            _verify(signed)
        else:
            _sign(args, doc, meta, pdf_path, signed)
    except c2pa.C2PAMissing as exc:
        _stop(exc)
    except subprocess.CalledProcessError as exc:
        _stop(f"c2patool exit {exc.returncode}: {(exc.stderr or '').strip()[-300:]}")


def _verify(signed):
    """Print the credentials of *signed*; end with status 1 if they fail."""
    if not signed.exists():
        _stop(f"{signed} not found. Run `inclusio provenance` without --verify first.")
    credentials = c2pa.verify_manifest(signed)
    if not credentials:
        _stop(f"{signed} has no Content Credentials")
    print(json.dumps(credentials, indent=2))
    if credentials.get("validation_state") == "Invalid":
        _stop(f"the Content Credentials of {signed} are not valid")


def _sign(args, doc, meta, pdf_path, signed):
    """Embed the credentials and say where the signed PDF is."""
    author = meta.get("author", {}) or {}
    manifest = c2pa.build_manifest_json(
        title=doc.get("title", args.doc),
        author=author.get("name", ""),
        publisher=author.get("publisher", "Inclusio"),
        date_published=doc.get("filing_date") or None,
        ai_disclosure=doc.get("ai_disclosure") or meta.get("ai_disclosure") or "",
    )
    result = c2pa.embed_manifest(
        pdf_path,
        manifest,
        output_path=signed,
        cert_path=Path(args.cert) if args.cert else None,
        key_path=Path(args.key) if args.key else None,
        algorithm=args.alg,
    )
    print(f"  OK   {args.doc} → {result.pdf_path}")
    print(f"  manifest bytes: {result.manifest_bytes}")
    if result.signed_with_test_cert:
        print(
            "  WARN: signed with c2patool's test cert (development only). "
            "Pass --cert + --key for publication-ready signatures."
        )
        if args.strict:
            sys.exit(1)
