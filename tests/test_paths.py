# SPDX-FileCopyrightText: 2026 Sebastien Rousseau <sebastienrousseau@users.noreply.github.com>
# SPDX-License-Identifier: Apache-2.0 OR MIT
"""Where the engine looks for its own files and for the content."""

import shutil
import subprocess
import sys
import tomllib

import pytest

from inclusio import paths


@pytest.fixture
def config(project_root):
    """What pyproject.toml tells setuptools."""
    with open(project_root / "pyproject.toml", "rb") as f:
        return tomllib.load(f)["tool"]["setuptools"]


@pytest.fixture
def elsewhere(tmp_path, monkeypatch):
    """A current folder without content, and no variable set."""
    monkeypatch.delenv("INCLUSIO_CONTENT_DIR", raising=False)
    monkeypatch.delenv("EUXIS_CONTENT_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _content(folder):
    (folder / "data").mkdir(parents=True)
    (folder / "data" / "meta.yaml").write_text("documents: {}\n")
    return folder


def test_the_current_folder_with_a_manifest_is_the_content(elsewhere):
    _content(elsewhere)
    assert paths.content_root() == elsewhere


def test_a_folder_without_a_manifest_falls_back_to_the_checkout(elsewhere, project_root):
    assert paths.content_root() == project_root


def test_an_installed_engine_works_in_the_current_folder(elsewhere, monkeypatch):
    monkeypatch.setattr(paths, "engine_root", lambda: elsewhere / "site-packages")
    assert paths.content_root() == elsewhere


def test_the_variable_wins_over_the_current_folder(elsewhere, tmp_path_factory, monkeypatch):
    _content(elsewhere)
    other = tmp_path_factory.mktemp("other")
    monkeypatch.setenv("INCLUSIO_CONTENT_DIR", str(other))
    assert paths.content_root() == other


def test_the_old_variable_still_works_with_a_warning(elsewhere, monkeypatch):
    monkeypatch.setenv("EUXIS_CONTENT_DIR", str(elsewhere))
    with pytest.warns(DeprecationWarning, match="INCLUSIO_CONTENT_DIR"):
        assert paths.content_root() == elsewhere


def test_the_wheel_lists_every_package_folder(config, project_root):
    code = {
        ".".join(path.relative_to(project_root).parent.parts)
        for path in project_root.glob("inclusio/**/*.py")
    }
    assert code <= set(config["packages"])
    assert set(config["package-dir"]) <= set(config["packages"])


def test_the_wheel_takes_every_engine_file(config, project_root):
    taken = set()
    for package, patterns in config["package-data"].items():
        folder = project_root / config["package-dir"][package]
        taken |= {path for pattern in patterns for path in folder.glob(pattern)}
    wanted = {*project_root.glob("core/*/*.*"), *project_root.glob("templates/*.j2")}
    assert wanted | set(project_root.glob("scripts/*.sh")) == taken


def test_an_installed_engine_finds_its_own_files(config, project_root, tmp_path):
    """Lay the files out as the wheel does, and ask from another folder."""
    for package, source in config["package-dir"].items():
        target = tmp_path / "site" / package.replace(".", "/")
        shutil.copytree(project_root / source, target, dirs_exist_ok=True)
    ask = (
        "from inclusio.cli import build, render;"
        "print(build.texinputs_env('.'));"
        "print(render.create_jinja_env('nowhere').get_template('cv.tex.j2').filename);"
        "print(build.PROJECT_ROOT)"
    )
    said = subprocess.run(
        [sys.executable, "-c", ask],
        cwd=tmp_path,
        env={"PYTHONPATH": str(tmp_path / "site"), "PATH": ""},
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    installed = tmp_path / "site" / "inclusio"
    assert str(installed / "core" / "cls") in said[0]
    assert said[1] == str(installed / "templates" / "cv.tex.j2")
    assert said[2] == str(installed)
