# SPDX-FileCopyrightText: 2026 Sebastien Rousseau <sebastienrousseau@users.noreply.github.com>
# SPDX-License-Identifier: Apache-2.0 OR MIT
"""The examples and the engine's templates do what their texts promise.

verapdf.yml builds and audits the examples from the installed wheel.
What needs neither LaTeX nor veraPDF is held here.
"""

import re
import shutil
from pathlib import Path

import pytest
import yaml

from inclusio.cli import audit, build, render

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = sorted(path.name for path in ROOT.glob("templates/*.tex.j2"))


def _rendered(name, **data):
    """Return the LaTeX of an engine template, with the engine's own data."""
    own = yaml.safe_load((ROOT / "data" / name.replace(".tex.j2", "-data.yaml")).read_text())
    return render.render_latex(name, {**own, "build_mode": "final", **data})


@pytest.mark.parametrize("name", TEMPLATES)
def test_each_template_asks_for_a_tagged_pdf_first(name):
    lines = [line for line in _rendered(name).splitlines() if line.strip()]
    assert lines[0] == r"\DocumentMetadata{"
    kind = name.split(".")[0]
    assert rf"\documentclass[final,tagged]{{pub-{kind}}}" in lines


@pytest.mark.parametrize("name", TEMPLATES)
def test_templates_escape_what_latex_would_read(name):
    text = "50% of R&D #1 a_b C^2"
    fields = {"role": text} if name == "cv.tex.j2" else {"title": text}
    assert r"50\% of R\&D \#1 a\_b C\textasciicircum{}2" in _rendered(name, **fields)


def test_text_that_tailor_has_escaped_stays_as_it_is():
    text = r"50\% of R\&D"
    assert text in _rendered("cv.tex.j2", role=text)


@pytest.fixture
def cv_example(tmp_path):
    """A copy of example 02 with its data imported."""
    folder = tmp_path / "cv"
    shutil.copytree(ROOT / "examples" / "02-cv-from-jsonresume", folder)
    target = folder / "data" / "cv-data.yaml"
    build.main(["import-resume", str(folder / "resume.json"), "-o", str(target)])
    return folder


def test_the_cv_example_renders_every_part_of_the_resume(cv_example):
    """It ended in KeyError: 'template'; the template held only the name."""
    latex = render.render_document("cv", content_root=cv_example)
    for part in ("Summary", "Experience", "Education", "Skills", "Languages"):
        assert rf"\section{{{part}}}" in latex
    assert r"\cvsection{Acme Corp: Staff Engineer}" in latex
    assert r"cut P95 latency 40 \%." in latex
    assert "Imperial College London" in latex
    assert "PostgreSQL" in latex


def test_a_cv_in_markdown_links_to_its_own_owner(cv_example):
    """Every CV pointed to the maintainer of the engine."""
    text = render.render_document("cv", "markdown", content_root=cv_example)
    assert "https://github.com/janedoe" in text
    assert "rousseau" not in text.lower()


def test_a_cv_with_a_name_alone_still_renders():
    latex = render.render_latex("cv.tex.j2", {"name": {"first": "Jane", "last": "Doe"}})
    assert r"\name{Jane}{Doe}" in latex
    assert r"\section" not in latex


def test_the_readme_reads_only_what_an_audit_reports():
    """Its script ended in KeyError: 'total'."""
    shown = set(re.findall(r'report\["summary"\]\["(\w+)"\]', (ROOT / "README.md").read_text()))
    assert shown
    assert shown <= set(audit.audit([])["summary"])


def test_every_shown_preamble_turns_tagging_on():
    """Without testphase the PDF has no tags and fails the audit."""
    found = 0
    for path in ROOT.glob("**/*"):
        place = path.relative_to(ROOT).as_posix()
        if path.suffix not in {".tex", ".md", ".j2"} or place.startswith(("build/", "docs/audit/")):
            continue
        for block in re.findall(r"\\DocumentMetadata\{\s*(\w.*?\n?)\}\s", path.read_text(), re.S):
            if "pdfstandard" in block and "..." not in block and "…" not in block:
                found += 1
                assert "testphase" in block, place
    assert found > 10
