# Copyright (c) 2026 Sebastien Rousseau
# Licensed under the MIT License
# See LICENSE file for details
"""FastMCP server exposing the Inclusio engine over MCP.

Run with:
    inclusio-mcp                       # stdio transport (Claude Code default)
    inclusio-mcp --http                # Streamable HTTP on :8000
    inclusio-mcp --http --port 9090    # custom port

Or from Python:
    python -m inclusio.mcp.server

The server intentionally does NOT auto-rebuild documents — it exposes
the engine's read + audit surface so an MCP client can ask "list docs",
"audit this PDF", "render this template" and reason about the results
without surprise side effects. Write operations (`render`, `audit`)
return their result paths but never mutate `data/meta.yaml`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Annotated, Any

# FastMCP is an optional dependency — only required when the MCP server
# is actually run. Import lazily so `pip install inclusio` works
# without it; clear error if a user runs `inclusio-mcp` without installing
# the `mcp` extra.
try:
    # mcp 2.0 removed `mcp.server.fastmcp` and renamed FastMCP to
    # MCPServer. `_mcp_compat` resolves whichever major is installed, so
    # the declared `mcp >=1.27.0,<3` range is actually honoured — without
    # it a 2.x install would land in the ImportError branch below and
    # silently disable the server instead of failing loudly.
    from mcp.types import ToolAnnotations
    from pydantic import Field

    from inclusio.mcp._mcp_compat import MCPServer as FastMCP
except ImportError:  # pragma: no cover - exercised by test_mcp_optional_import
    FastMCP = None  # type: ignore[assignment]
    ToolAnnotations = None  # type: ignore[assignment]
    Field = None  # type: ignore[assignment]

from inclusio import __version__
from inclusio.cli import audit as audit_mod
from inclusio.cli import build as build_mod
from inclusio.cli import render as render_mod

# ── Closed-set parameter enums ─────────────────────────────────────────
# Every MCP tool parameter whose valid values are a fixed, enumerable set
# gets an Annotated alias here so the enum lives in the tool schema (and
# an MCP client can validate before dispatch). The enum is schema metadata
# only — the runtime guards below (the ``_RENDER_EXT_MAP`` lookup) stay the
# authority. Values are derived from a single module-level source of truth
# so the schema and the runtime lookup can never drift apart.

# Source of truth for render output formats: the same extension map
# ``_render_impl`` uses at runtime. The engine's ``render`` module only
# exposes these as local argparse ``choices`` / a local dict, so the MCP
# surface owns its own canonical copy here and derives both the enum and
# the runtime lookup from it.
_RENDER_EXT_MAP: dict[str, str] = {
    "latex": "tex",
    "markdown": "md",
    "json": "json",
    "text": "txt",
}
_FORMAT_VALUES: list[str] = sorted(_RENDER_EXT_MAP)
_FORMAT_LIST = ", ".join(f"'{v}'" for v in _FORMAT_VALUES)

# Render build modes — the closed set the engine's `render`/`build` CLIs
# accept as `--mode` choices. Not exposed as an importable constant, so
# mirrored here as the MCP surface's canonical copy.
_MODE_VALUES: list[str] = sorted({"draft", "submission", "camera-ready"})
_MODE_LIST = ", ".join(f"'{v}'" for v in _MODE_VALUES)

if Field is not None:
    _RenderFormat = Annotated[
        str,
        Field(
            description=(
                "Output format the document is rendered to. Must be exactly "
                f"one of: {_FORMAT_LIST} (see `render`'s docstring / `list_docs`)."
            ),
            json_schema_extra={"enum": _FORMAT_VALUES},
        ),
    ]
    _RenderMode = Annotated[
        str,
        Field(
            description=(
                "Build mode / profile applied when rendering. Must be exactly "
                f"one of: {_MODE_LIST}."
            ),
            json_schema_extra={"enum": _MODE_VALUES},
        ),
    ]
else:  # pragma: no cover - only when the optional `mcp` extra is absent
    _RenderFormat = str  # type: ignore[misc,assignment]
    _RenderMode = str  # type: ignore[misc,assignment]


def _content_root() -> Path:
    """Resolve the content root (INCLUSIO_CONTENT_DIR or the package root)."""
    env = os.environ.get("INCLUSIO_CONTENT_DIR")
    if env:
        return Path(env).resolve()
    return build_mod.CONTENT_ROOT


def _load_meta() -> dict[str, Any]:
    """Load the project manifest, returning {} when absent."""
    try:
        import yaml
    except ImportError:  # pragma: no cover - PyYAML is a hard dep at install time
        return {}
    meta_path = _content_root() / "data" / "meta.yaml"
    if not meta_path.exists():
        return {}
    return yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}


# ── Module-level tool/resource bodies ──────────────────────────────────
# Extracted so unit tests can call them directly (the FastMCP-decorated
# closures inside `create_server()` are dispatched in a way that isn't
# visible to coverage).


def _list_docs_impl() -> list[dict[str, Any]]:
    """Return one dict per document registered in meta.yaml."""
    meta = _load_meta()
    out = []
    for doc_id, cfg in (meta.get("documents") or {}).items():
        if not isinstance(cfg, dict):
            cfg = {}
        out.append(
            {
                "id": doc_id,
                "class": cfg.get("class", ""),
                "src": cfg.get("src", ""),
                "title": cfg.get("title", doc_id),
                "pdf_a": cfg.get("pdf_a"),
                "note": cfg.get("note"),
            }
        )
    return out


def _audit_pdf_impl(target: str = "", strict: bool = False) -> dict[str, Any]:
    """Run veraPDF over a single PDF or every PDF under build/."""
    root = _content_root()
    target_path = Path(target) if target else root / "build"
    registry_stems = audit_mod._registry_stems(root / "data" / "meta.yaml")
    pdfs = audit_mod.collect_pdfs(target_path, root / "build", registry_stems)
    if not pdfs:
        return {"summary": {"pdfs": 0}, "by_pdf": {}, "by_flavour": {}}
    report = audit_mod.audit(pdfs)
    report["blocking_failure"] = strict and audit_mod._is_blocking(report)
    return report


def _render_impl(doc_id: str, fmt: str = "latex", mode: str = "draft") -> dict[str, Any]:
    """Render a registered template-driven document."""
    root = _content_root()
    render_mod.render_document(doc_id, fmt=fmt, build_mode=mode, content_root=root)
    ext = _RENDER_EXT_MAP[fmt]
    out_path = root / "build" / ".cache" / "rendered" / f"{doc_id}.{ext}"
    return {
        "doc_id": doc_id,
        "format": fmt,
        "mode": mode,
        "output_path": str(out_path),
        "bytes": out_path.stat().st_size if out_path.exists() else 0,
    }


def _doc_count_impl() -> int:
    """Return the number of documents registered in meta.yaml."""
    return len(_load_meta().get("documents") or {})


# Known inclusio document families and a one-line focus note per family.
# Anything outside this set falls back to a generic note in
# ``_generate_accessible_template_wizard_impl`` — both branches are
# exercised by the test suite so the wizard body stays covered.
_WIZARD_DOC_NOTES: dict[str, str] = {
    "cv": "a curriculum vitae / résumé (a pub-cv-class document)",
    "resume": "a curriculum vitae / résumé (a pub-cv-class document)",
    "paper": "an academic paper (a pub-paper-class document)",
    "report": "a technical report",
    "letter": "a cover letter",
}


def _generate_accessible_template_wizard_impl(document_type: str = "cv") -> str:
    """Build the accessible-template wizard guidance string.

    Extracted from the FastMCP-decorated closure so tests can drive both
    the known-``document_type`` and fallback branches directly (the SDK
    dispatch path isn't traced by coverage).
    """
    kind = document_type.strip().lower()
    if kind in _WIZARD_DOC_NOTES:
        focus = _WIZARD_DOC_NOTES[kind]
    else:
        focus = f"a '{document_type}' document"
    return (
        f"You are helping the user create {focus} with inclusio, a "
        "LaTeX-first accessible-publishing engine. inclusio renders "
        "registered templates and audits the resulting PDFs for "
        "PDF/UA-2, WTPDF, and PDF/A-4f conformance; it does not design "
        "documents from scratch, so work from the templates the "
        "repository already registers.\n\n"
        "Follow this tool order — do not skip steps:\n\n"
        "1. Call `list_docs` first. It enumerates every document "
        "registered in data/meta.yaml with its id, class, source path, "
        "and any pdf_a flag. Pick the doc_id whose class matches "
        f"{focus}; if none fits, tell the user which classes exist "
        "rather than inventing one. (`doc_count` is a cheaper "
        "connectivity probe when you only need to confirm the manifest "
        "loads.)\n\n"
        "2. Call `render` with that doc_id to materialise the source "
        "into build/.cache/rendered/. Use fmt='latex' for the "
        "accessible print pipeline (the LaTeX toolchain is what emits "
        "tagged, PDF/UA-2 structure); markdown, json, and text formats "
        "exist for other consumers. Choose mode='draft' while iterating "
        "and 'submission' or 'camera-ready' for the final artifact. "
        "`render` writes the rendered file but never mutates "
        "data/meta.yaml.\n\n"
        "3. After the PDF is compiled, call `audit_pdf` (pass "
        "strict=True to surface any blocking-flavour FAIL as "
        "blocking_failure). It shells out to veraPDF read-only and "
        "reports conformance against PDF/UA-2, WTPDF, and PDF/A-4f. Do "
        "not treat a document as accessible until this audit is clean; "
        "read the raw report via the inclusio://audit/latest resource "
        "if you need detail.\n\n"
        "Accessible-template best practices to hold the source to, so "
        "the audit passes rather than merely reporting failures:\n"
        "- Tagged structure: every heading, paragraph, list, and table "
        "carries a real structure tag so assistive tech can navigate it.\n"
        "- Alt text: every figure, logo, or non-decorative image has a "
        "concise text alternative; mark purely decorative art as "
        "artifact.\n"
        "- Reading order: the logical (tag) order matches the intended "
        "reading order, independent of visual placement.\n"
        "- Embedded fonts: all fonts are embedded and subsettable with "
        "correct ToUnicode maps so text extracts and reads back "
        "cleanly.\n"
        "- High contrast: body and accent colours meet WCAG contrast "
        "ratios; never encode meaning with colour alone.\n"
        "- Document language and a descriptive title are set so screen "
        "readers announce the right pronunciation and window title.\n\n"
        "Report each step's result to the user and stop for their "
        "confirmation before moving to the next tool."
    )


def _meta_resource_impl() -> str:
    """Return the raw text of data/meta.yaml."""
    meta_path = _content_root() / "data" / "meta.yaml"
    if not meta_path.exists():
        return ""
    return meta_path.read_text(encoding="utf-8")


def _audit_latest_resource_impl() -> str:
    """Return the last audit report JSON (build/.audit/latest.json)."""
    path = _content_root() / "build" / ".audit" / "latest.json"
    if not path.exists():
        return "{}"
    return path.read_text(encoding="utf-8")


def _version_resource_impl() -> str:
    """Return the engine version and MCP Server Card metadata."""
    return json.dumps(
        {
            "name": "inclusio",
            "version": _engine_version(),
            "mcp_spec": "0.1",
            "content_root": str(_content_root()),
            "homepage": ("https://github.com/sebastienrousseau/inclusio"),
        },
        indent=2,
    )


def create_server() -> Any:
    """Build the FastMCP app. Returns the app instance for run / inspect.

    Factored out so tests can import the configured server without
    running it, and so the CLI entry point can pick transport at run time.
    """
    if FastMCP is None:  # pragma: no cover - exercised only without `[mcp]` extra
        raise RuntimeError("FastMCP is not installed. Install with: pip install 'inclusio[mcp]'")

    # ── MCP tool annotations ────────────────────────────────────────────
    # Behaviour hints so MCP clients (and the Glama quality grader) can
    # reason about safety, caching, and auto-approval without executing a
    # tool. Classified per each tool's ACTUAL behaviour:
    #   * ``_FS_READ`` — read-only, idempotent, but reads a caller-supplied
    #     path or the configurable content root (``INCLUSIO_CONTENT_DIR``),
    #     so ``openWorldHint=True``. ``audit_pdf`` also shells out to the
    #     external ``verapdf`` binary read-only; it never writes.
    #   * ``_WRITE`` — not read-only: ``render`` writes a rendered artifact
    #     into ``build/.cache/rendered/``. It is non-destructive (it only
    #     regenerates a derived cache file, never mutating source or
    #     ``data/meta.yaml``) and idempotent (identical inputs reproduce the
    #     same output bytes).
    _FS_READ = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
    _WRITE = ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )

    app = FastMCP(
        "inclusio",
        instructions=(
            "Inclusio MCP server — list, render, lint, and audit "
            "documents in a LaTeX-first publishing repository. Honours "
            "INCLUSIO_CONTENT_DIR. Use list_docs first to see what's available."
        ),
    )

    # ── Tools ───────────────────────────────────────────────────────────

    @app.tool(title="List registered documents", annotations=_FS_READ)
    def list_docs() -> list[dict[str, Any]]:
        """List every document registered in data/meta.yaml with its metadata.

        Purpose:
        Enumerates all registered documents, returning their identifiers, classes, source paths,
        titles, and PDF/A flags.

        When to use:
        - When discovering valid `doc_id` values before calling `render` or `audit_pdf`.
        - When checking document classes (e.g. CV, paper, report, letter) registered in the workspace.

        When NOT to use:
        - Do NOT use if you only need a quick connectivity probe; use `doc_count` instead.
        - Do NOT use for raw YAML content; use the `inclusio://meta` resource instead.

        Behavioral transparency:
        Pure, read-only filesystem inspection. Reads `data/meta.yaml` without mutating any state.

        Returns:
        List of document specification dictionaries. Empty list when no manifest exists.
        """
        return _list_docs_impl()

    @app.tool(title="Audit PDF accessibility (veraPDF)", annotations=_FS_READ)
    def audit_pdf(
        target: Annotated[
            str,
            Field(
                description=(
                    "PDF file path or directory to audit; defaults to "
                    "`build/` under INCLUSIO_CONTENT_DIR."
                )
            ),
        ] = "",
        strict: Annotated[
            bool,
            Field(
                description=(
                    "When true, every blocking-flavour FAIL is surfaced as "
                    "`blocking_failure: true` in the response."
                )
            ),
        ] = False,
    ) -> dict[str, Any]:
        """Audit built PDFs for accessibility conformance with veraPDF.

        Purpose:
        Verifies whether built PDFs satisfy PDF/UA-2, WTPDF, and PDF/A-4f triple-conformance
        accessibility and preservation standards using veraPDF.

        When to use:
        - When validating accessibility compliance of compiled PDF documents prior to publication.
        - When auditing batch PDFs under `build/` for regulatory standards (EAA, WCAG 2.2 AA).

        When NOT to use:
        - Do NOT use to generate or compile documents; use `render` and the build pipeline first.
        - Do NOT use if veraPDF is not installed or available on PATH.

        Behavioral transparency:
        Read-only audit. Shells out to veraPDF without modifying any PDF or source files.

        Returns:
        Audit report dictionary detailing summary, per-PDF results, and per-flavour passes/fails.
        """
        return _audit_pdf_impl(target, strict)

    @app.tool(title="Render document to a file", annotations=_WRITE)
    def render(
        doc_id: Annotated[
            str,
            Field(description="Registered template document id — see `list_docs`."),
        ],
        fmt: _RenderFormat = "latex",
        mode: _RenderMode = "draft",
    ) -> dict[str, Any]:
        """Render a registered template-driven document to a file on disk.

        Purpose:
        Materializes document templates into concrete source files (LaTeX, Markdown, JSON, text)
        under `build/.cache/rendered/` applying the specified build mode.

        When to use:
        - When generating LaTeX source for PDF compilation and accessibility tagging.
        - When generating Markdown or text representations for review or downstream processing.

        When NOT to use:
        - Do NOT use without discovering valid `doc_id` values first using `list_docs`.
        - Do NOT use to compile PDFs directly; this tool produces rendered sources for compilation.

        Behavioral transparency:
        Non-destructive, idempotent cache writer. Regenerates files under `build/.cache/rendered/`
        without modifying template sources or `data/meta.yaml`.

        Returns:
        Dictionary containing doc_id, format, build mode, output_path, and byte size.
        """
        return _render_impl(doc_id, fmt, mode)

    @app.tool(title="Count registered documents", annotations=_FS_READ)
    def doc_count() -> int:
        """Count the documents registered in data/meta.yaml.

        Purpose:
        Fast, lightweight health and connectivity probe that counts registered documents in the manifest.

        When to use:
        - When verifying server availability and project manifest readability with minimal payload size.
        - When performing initial connectivity checks before deeper inspection.

        When NOT to use:
        - Do NOT use when full metadata (doc_id, class, title) is needed; use `list_docs` instead.

        Behavioral transparency:
        Read-only, instantaneous manifest header check.
        """
        return _doc_count_impl()

    # ── Resources ───────────────────────────────────────────────────────

    @app.resource(
        "inclusio://meta",
        mime_type="text/yaml",
        title="Project manifest (meta.yaml)",
    )
    def meta_resource() -> str:
        """Return the raw text of data/meta.yaml (project manifest)."""
        return _meta_resource_impl()

    @app.resource(
        "inclusio://audit/latest",
        mime_type="application/json",
        title="Latest audit report",
    )
    def audit_latest_resource() -> str:
        """Return the last audit report JSON (build/.audit/latest.json).

        Empty JSON object when no audit has run yet.
        """
        return _audit_latest_resource_impl()

    @app.resource(
        "inclusio://version",
        mime_type="application/json",
        title="Engine version card",
    )
    def version_resource() -> str:
        """Return the engine version and MCP Server Card metadata."""
        return _version_resource_impl()

    # ── Prompts ───────────────────────────────────────────────────────────

    @app.prompt(title="Accessible-template wizard")
    def generate_accessible_template_wizard(
        document_type: Annotated[
            str,
            Field(
                description=(
                    "The kind of document to build — e.g. 'cv', 'paper', "
                    "'report', 'letter'. Steers which registered class the "
                    "wizard points the user toward; unknown values still get "
                    "generic guidance."
                )
            ),
        ] = "cv",
    ) -> str:
        """Guide the user through building an accessible document with inclusio.

        Produces a step-by-step wizard that teaches the correct tool order —
        ``list_docs`` to discover registered templates, ``render`` to
        materialise a document's source, then ``audit_pdf`` to check PDF/UA-2,
        WTPDF, and PDF/A-4f conformance — alongside accessible-template best
        practices (tagged structure, alt text, reading order, embedded fonts,
        high contrast, document language). Faithful to what inclusio actually
        does: it renders registered LaTeX-first templates and audits PDFs; it
        does not design documents from scratch.

        Args:
            document_type: the kind of document to build (e.g. `cv`, `paper`,
                `report`, `letter`). Known kinds are steered toward the
                matching registered class; any other value receives generic
                guidance.

        Returns the wizard guidance string for the requested document type.
        """
        return _generate_accessible_template_wizard_impl(document_type)

    return app


def _engine_version() -> str:
    """Read the engine version from pyproject.toml without importlib.metadata.

    Avoids the pip-install-required path so the resource works in
    editable / source checkouts the same as in installed packages.
    """
    try:
        import tomllib  # 3.11+
    except ImportError:  # pragma: no cover
        return "unknown"
    project_root = Path(__file__).resolve().parent.parent.parent
    pyproject = project_root / "pyproject.toml"
    if not pyproject.exists():  # pragma: no cover - only triggered in installed wheel layouts
        return "unknown"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    return data.get("project", {}).get("version", "unknown")


def build_parser() -> argparse.ArgumentParser:
    """Return the parser of `inclusio-mcp`; `make man` builds the page from it."""
    parser = argparse.ArgumentParser(
        prog="inclusio-mcp",
        description="MCP server for the Inclusio engine.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--http",
        action="store_true",
        help="Use Streamable HTTP transport instead of stdio.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="HTTP host (only with --http; default 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="HTTP port (only with --http; default 8000).",
    )
    return parser


def main(
    argv: list[str] | None = None,
) -> int:  # pragma: no cover - CLI entry; runs the FastMCP event loop
    """Entry point for the `inclusio-mcp` console script.

    Builds the FastMCP server, picks the transport (stdio by default,
    Streamable HTTP when `--http` is passed), and runs the event loop.
    Exits 1 with a clear install hint when FastMCP isn't installed.
    """
    args = build_parser().parse_args(argv)

    if FastMCP is None:
        print(
            "ERROR: FastMCP is not installed.\nInstall with: pip install 'inclusio[mcp]'",
            file=sys.stderr,
        )
        return 1

    app = create_server()
    if args.http:
        # FastMCP 3.x: streamable HTTP transport.
        app.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        # Default: stdio transport, the Claude Code default.
        app.run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
