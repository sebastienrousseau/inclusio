# SPDX-License-Identifier: Apache-2.0 OR MIT
"""The command line of `inclusio`.

It stands apart from `inclusio.cli.build`, so that `make man` can build the
manual page from it.
"""

import argparse
from pathlib import Path

from inclusio import __version__


def _add_build(subparsers):
    """Add `inclusio build`."""
    build_parser = subparsers.add_parser("build", help="Compile documents")
    build_parser.add_argument(
        "--mode",
        choices=["draft", "submission", "camera-ready"],
        default="draft",
        help="Build mode (default: draft)",
    )
    build_parser.add_argument(
        "--doc",
        help="Build a specific document by ID (see 'list' command)",
    )
    build_parser.add_argument(
        "--jobs",
        "-j",
        type=int,
        default=1,
        help="Number of parallel build jobs (default: 1)",
    )
    build_parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass content cache and rebuild all",
    )
    build_parser.add_argument(
        "--jobs-only",
        action="store_true",
        help="Build only tailored or job-specific documents",
    )


def _add_render(subparsers):
    """Add `inclusio render`."""
    render_parser = subparsers.add_parser("render", help="Render Jinja2 templates")
    render_parser.add_argument(
        "--doc",
        required=True,
        help="Document ID to render",
    )
    render_parser.add_argument(
        "--format",
        choices=["latex", "markdown", "json"],
        default="latex",
        help="Output format (default: latex)",
    )
    render_parser.add_argument(
        "--mode",
        choices=["draft", "submission", "camera-ready"],
        default="draft",
        help="Build mode (default: draft)",
    )


def _add_fix(subparsers):
    """Add `inclusio fix`."""
    fix_parser = subparsers.add_parser("fix", help="Auto-fix semantic violations")
    fix_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would change without modifying files",
    )
    fix_parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show each replacement line-by-line",
    )


def _add_sitemap(subparsers):
    """Add `inclusio sitemap`."""
    sitemap_parser = subparsers.add_parser("sitemap", help="Generate semantic search metadata")
    sitemap_parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    sitemap_parser.add_argument("--stdout", action="store_true", help="Print to stdout")


def _add_blog(subparsers):
    """Add `inclusio blog`."""
    blog_parser = subparsers.add_parser("blog", help="Render blog posts to Markdown")
    blog_parser.add_argument(
        "--doc",
        help="Render a specific blog post by ID",
    )


def _add_tailor(subparsers):
    """Add `inclusio tailor`."""
    tailor_parser = subparsers.add_parser("tailor", help="Generate tailored document from brief")
    tailor_parser.add_argument("brief", help="Path to brief/job description file")
    tailor_parser.add_argument(
        "--type",
        default="cv",
        choices=["cv", "paper", "patent", "faq", "guide"],
        help="Document type (default: cv)",
    )
    tailor_parser.add_argument("--id", help="Output document ID")
    tailor_parser.add_argument("--base", type=Path, help="Base data file")
    tailor_parser.add_argument(
        "--render",
        action="store_true",
        help="Also render to LaTeX",
    )
    tailor_parser.add_argument(
        "--build",
        action="store_true",
        help="Also compile to PDF",
    )
    tailor_parser.add_argument(
        "--mode",
        default="draft",
        choices=["draft", "submission", "camera-ready"],
        help="Build mode (default: draft)",
    )
    tailor_parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Skip Claude CLI, use keyword-based tailoring only",
    )


def _add_import_resume(subparsers):
    """Add `inclusio import-resume`."""
    import_parser = subparsers.add_parser(
        "import-resume",
        help="Convert a JSON Resume document to Euxis CV YAML",
    )
    import_parser.add_argument("input", help="Path to the JSON Resume file (.json).")
    import_parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Output YAML path. Omit to print to stdout.",
    )


def _add_provenance(subparsers):
    """Add `inclusio provenance`."""
    provenance_parser = subparsers.add_parser(
        "provenance",
        help="Embed C2PA Content Credentials in a registered PDF",
    )
    provenance_parser.add_argument(
        "--doc", required=True, help="Registered document id (must already be built)."
    )
    provenance_parser.add_argument(
        "--cert",
        default=None,
        help="Path to PEM-encoded X.509 signing certificate.",
    )
    provenance_parser.add_argument(
        "--key",
        default=None,
        help="Path to the PEM-encoded private key for --cert.",
    )
    provenance_parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if the PDF was signed with c2patool's test cert (CI gate).",
    )


def _add_judge(subparsers):
    """Add `inclusio judge`."""
    judge_parser = subparsers.add_parser(
        "judge",
        help="Score a registered document against an LLM/heuristic judge",
    )
    judge_parser.add_argument(
        "--doc", required=True, help="Registered template id (must be type=cv for ats)."
    )
    judge_parser.add_argument(
        "--judge",
        default="ats",
        choices=["ats", "citations", "jd_fit"],
        help=(
            "Which judge to run. `ats` scores a CV against Workday/"
            "Greenhouse/Lever heuristics; `citations` checks `\\cite` "
            "/ `\\bibitem` consistency on a paper; `jd_fit` ranks a CV "
            "against a job-description brief. Default: ats."
        ),
    )
    judge_parser.add_argument(
        "--brief",
        default=None,
        help=("Job-description brief path (txt/md). Required when --judge jd_fit."),
    )
    judge_parser.add_argument(
        "--json", default=None, help="Optional path to write the JSON report to."
    )
    judge_parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if the grade is D or F (CI gate).",
    )
    judge_parser.add_argument(
        "--llm-url",
        default=None,
        help=(
            "Optional local LLM server URL for ATS rerank "
            "(default off; e.g. http://localhost:8080 for llama.cpp). "
            "Falls back to heuristic-only when unreachable."
        ),
    )
    judge_parser.add_argument(
        "--llm-timeout",
        type=int,
        default=30,
        help="Seconds to wait for the LLM (default 30).",
    )
    judge_parser.add_argument(
        "--llm-model",
        default="claude-opus-4-7",
        help=(
            "Model id for cloud LLMs (Anthropic / OpenAI). Default: "
            "claude-opus-4-7. Ignored for local llama.cpp URLs."
        ),
    )


def _add_emit(subparsers):
    """Add `inclusio emit`."""
    emit_parser = subparsers.add_parser(
        "emit",
        help="Emit HTML5 / JATS XML for registered documents",
    )
    emit_parser.add_argument(
        "--doc",
        default=None,
        help="Limit to one document id (default: all registered).",
    )
    emit_parser.add_argument(
        "--formats",
        default="html,jats,epub",
        help="Comma-separated subset of {html, jats, epub}. Default: all three.",
    )
    emit_parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any emit fails (CI gate).",
    )


def _add_simple(subparsers):
    """Add the commands that take no option."""
    subparsers.add_parser("assets", help="Run asset pipeline")
    subparsers.add_parser("lint", help="Run quality checks")
    subparsers.add_parser("clean", help="Remove build/ directory")
    subparsers.add_parser("distclean", help="Clean + remove dev artifacts")
    subparsers.add_parser("list", help="List registered documents")


def build_parser():
    """Return the parser of `inclusio` with every command."""
    parser = argparse.ArgumentParser(
        prog="inclusio",
        description="Publications build orchestrator",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--content-dir",
        help="External content directory (overrides INCLUSIO_CONTENT_DIR env var)",
    )
    subparsers = parser.add_subparsers(title="commands", dest="command")
    for add in (
        _add_build,
        _add_render,
        _add_fix,
        _add_sitemap,
        _add_blog,
        _add_tailor,
        _add_import_resume,
        _add_provenance,
        _add_judge,
        _add_emit,
        _add_simple,
    ):
        add(subparsers)
    return parser
