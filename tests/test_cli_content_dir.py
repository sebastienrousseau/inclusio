# SPDX-FileCopyrightText: 2026 Sebastien Rousseau <sebastienrousseau@users.noreply.github.com>
# SPDX-License-Identifier: Apache-2.0 OR MIT
"""Commands work on the folder that `--content-dir` names, and only there."""

import json
from types import SimpleNamespace

import pytest

from inclusio.cli import audit, build, render


@pytest.fixture
def content(tmp_path, monkeypatch):
    """A content folder with one document, and the build module as it was."""
    for name in ("CONTENT_ROOT", "META_FILE", "BUILD_DIR", "CACHE_DIR", "RENDERED_DIR"):
        monkeypatch.setattr(build, name, getattr(build, name))
    for name in ("JOBS_DIR", "TAILORED_DIR"):
        monkeypatch.setattr(build, name, getattr(build, name))
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "meta.yaml").write_text(
        "documents:\n  hello:\n    class: pub-base\n    src: src/hello.tex\n"
    )
    return tmp_path


def _run(content, *line):
    """Return the exit status of `inclusio --content-dir <content> <line>`."""
    try:
        build.main(["--content-dir", str(content), *line])
    except SystemExit as end:
        return end.code
    return 0


@pytest.fixture
def verapdf(monkeypatch):
    """A veraPDF that gives the verdict in its `says`."""
    tool = SimpleNamespace(says="PASS")
    monkeypatch.setattr(audit.shutil, "which", lambda _: "/fake/verapdf")
    monkeypatch.setattr(
        audit.subprocess,
        "run",
        lambda *_, **__: SimpleNamespace(stdout=tool.says, stderr="", returncode=0),
    )
    return tool


def _pdf(content, name="hello"):
    (content / "build").mkdir(exist_ok=True)
    (content / "build" / f"{name}.pdf").write_bytes(b"%PDF-2.0")


def test_audit_checks_the_pdfs_of_the_content_folder(content, verapdf):
    _pdf(content)
    assert _run(content, "audit", "--strict") == 0
    report = json.loads((content / "build" / ".audit" / "latest.json").read_text())
    assert {entry["pdf"] for entry in report["checks"]} == {
        str(content / "build" / "hello.pdf")
    }


def test_strict_audit_fails_with_a_failing_pdf(content, verapdf):
    _pdf(content)
    verapdf.says = "FAIL"
    assert _run(content, "audit") == 0
    assert _run(content, "audit", "--strict") == 1


def test_audit_needs_no_manifest_for_one_file(tmp_path, content, verapdf):
    _pdf(content)
    (content / "data" / "meta.yaml").unlink()
    assert _run(content, "audit", str(content / "build" / "hello.pdf"), "--strict") == 0


def test_import_resume_needs_no_manifest(content, capsys):
    (content / "data" / "meta.yaml").unlink()
    (content / "resume.json").write_text('{"basics": {"name": "Jane Doe"}}')
    assert _run(content, "import-resume", str(content / "resume.json")) == 0
    assert "first: Jane" in capsys.readouterr().out


def test_sitemap_describes_the_content_folder(content):
    (content / "src").mkdir()
    (content / "src" / "hello.tex").write_text("x")
    assert _run(content, "sitemap") == 0
    site = json.loads((content / "build" / "site-map.json").read_text())
    (entry,) = site["documents"]
    assert (entry["id"], entry["source_exists"]) == ("hello", True)


def test_fix_works_on_the_content_folder(content):
    (content / "src").mkdir()
    (content / "src" / "hello.tex").write_text("plain text")
    assert _run(content, "fix", "--dry-run") == 0


def test_distclean_leaves_the_engine_alone(content, tmp_path_factory, monkeypatch):
    engine = tmp_path_factory.mktemp("engine")
    monkeypatch.setattr(build, "PROJECT_ROOT", engine)
    for folder in (engine, content):
        (folder / ".coverage").write_text("x")
    assert _run(content, "distclean") == 0
    assert (engine / ".coverage").exists()
    assert not (content / ".coverage").exists()


def test_a_source_in_no_domain_folder_gets_no_folder_of_its_own():
    assert build._artifact_subdir("hello", {"src": "src/hello.tex"}) == ""
    assert build._artifact_subdir("cv", {"src": "src/cvs/cv.tex"}) == "cvs"


@pytest.mark.parametrize(
    ("entry", "said"),
    [
        ("", "No template registered for 'cv'"),
        ("templates:\n  cv:\n    type: cv\n", "templates.cv in meta.yaml lacks: template, data"),
    ],
)
def test_an_incomplete_template_entry_is_named(content, entry, said, capsys):
    (content / "data" / "meta.yaml").write_text("documents: {}\n" + entry)
    assert _run(content, "render", "--doc", "cv") == 1
    assert said in capsys.readouterr().err


def test_the_template_of_the_content_folder_wins(content):
    (content / "templates").mkdir()
    (content / "templates" / "cv.tex.j2").write_text("mine: << name.first >>")
    said = render.render_latex("cv.tex.j2", {"name": {"first": "Jane"}}, content / "templates")
    assert said == "mine: Jane"


def test_lost_letters_are_named_after_a_build(tmp_path, capsys):
    log = tmp_path / "hello.log"
    log.write_text(
        "Missing character: There is no α (U+03B1) in font phvr8t!\n"
        "Missing character: There is no α (U+03B1) in font phvr8t!\n"
        "Missing character: There is no x in font nullfont!\n",
        encoding="utf-8",
    )
    build._warn_of_lost_letters("hello", log)
    assert capsys.readouterr().out.rstrip().endswith("because its fonts lack them: α")


def test_a_clean_log_gives_no_warning(tmp_path, capsys):
    build._warn_of_lost_letters("hello", tmp_path / "none.log")
    (tmp_path / "hello.log").write_text("Output written")
    build._warn_of_lost_letters("hello", tmp_path / "hello.log")
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("mode, option", [("draft", "draft"), ("camera-ready", "final")])
def test_a_tailored_cv_is_rendered_for_the_asked_mode(content, mode, option, monkeypatch):
    """A camera-ready CV for a job said DRAFT across the page."""
    (content / "data" / "tailored").mkdir()
    (content / "data" / "tailored" / "job.yaml").write_text(
        "name: {first: Jane, last: Doe}\nexperience: []\n_publisher: {doc_type: cv}\n"
    )
    monkeypatch.setattr(build, "check_tools", lambda *_: None)
    monkeypatch.setattr(build, "build_document", lambda *_, **__: True)
    assert _run(content, "build", "--mode", mode) == 0
    source = (content / "src" / "cvs" / "job" / "job.tex").read_text()
    assert f"\\documentclass[{option},tagged]" in source
