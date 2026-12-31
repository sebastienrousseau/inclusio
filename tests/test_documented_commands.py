# SPDX-FileCopyrightText: 2026 Sebastien Rousseau <sebastienrousseau@users.noreply.github.com>
# SPDX-License-Identifier: Apache-2.0 OR MIT
"""Every command that the documents and examples show has to parse.

The README named `inclusio audit` and `provenance --verify` for releases
in which neither existed. Nothing here runs a command: the parser reads
the line, and the program stops there.
"""

import argparse
import importlib
import re
import shlex
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODULES = {"inclusio": "inclusio.cli.build", "inclusio-mcp": "inclusio.mcp.server"}
COMMAND = re.compile(
    r"(?:python3?|\$\(PYTHON\)|PY(?:THON)?\)?) -m (inclusio\.[\w.]+)(.*)"
    r"|(?:^\s*[@$]?\s*|[\"&|] *|uvx )(inclusio(?:-mcp)?)(?= |$)(.*)"
)
FENCED = re.compile(r"^ *```.*?\n(.*?)^ *```", re.M | re.S)


def _documents():
    """The texts for readers; docs/audit and the changelog are history."""
    found = [*ROOT.glob("*.md"), *ROOT.glob("docs/**/*.md"), *ROOT.glob("examples/**/*.md")]
    found += [*ROOT.glob("inclusio/**/*.md"), *ROOT.glob(".claude/skills/**/*.md")]
    found += [*ROOT.glob("examples/*/Makefile"), ROOT / "Makefile"]
    history = {ROOT / "CHANGELOG.md", ROOT / "AGENTS.md"}
    return sorted(
        path for path in found if path not in history and "docs/audit/" not in path.as_posix()
    )


def _code(path):
    """Yield (line, whole) for the code in *path*.

    A name in running text, such as `inclusio import-resume`, may leave
    out what the command needs; *whole* is false for it.
    """
    text = re.sub(r"\\\n\s*", " ", path.read_text(encoding="utf-8"))
    if path.name == "Makefile":
        text = re.sub(r"\$\((?:INCLUSIO|BUILD)\)", "inclusio", text)
        for name, value in re.findall(r"^(\w+) *\?= *(\S+)$", text, re.M):
            text = text.replace(f"$({name})", value)
        yield from ((line, True) for line in text.splitlines() if line.startswith("\t"))
        return
    for block in FENCED.findall(text):
        yield from ((line, True) for line in block.splitlines())
    for span in re.findall(r"`([^`]+)`", FENCED.sub("", text)):
        yield " ".join(span.split()), False


def _fill_in(line):
    """Put a value where make or the shell would put one."""
    before = None
    while line != before:
        before = line
        line = re.sub(r"\$\(or [^()]*,([^(),]+)\)", r"\1", line)
        line = re.sub(r"\$\(if [^()]*\)", "", line)
        line = re.sub(r"\$\([A-Z]\w*\)|\$\{?[A-Z]\w*\}?", "x", line)
    return line


def _commands():
    """Yield (place, module, arguments, whole) for each command shown."""
    for path in _documents():
        for code, whole in _code(path):
            match = COMMAND.search(code)
            if not match:
                continue
            module, rest = match[1] or match[3], match[2] or match[4] or ""
            rest = _fill_in(rest)
            rest = re.split(r"\s(?:\||>|&|#)|;|\"\s*$", rest + " ")[0].strip()
            place = path.relative_to(ROOT).as_posix()
            yield place, MODULES.get(module, module), rest, whole


class _Read(Exception):
    """The parser accepted the line."""


@pytest.fixture
def parse(monkeypatch):
    """Return a function that lets a module's own parser read a line."""
    read = argparse.ArgumentParser.parse_args

    def stop(self, args=None, namespace=None):
        read(self, args, namespace)
        raise _Read

    def run(module, line):
        with pytest.raises((_Read, SystemExit)) as end:
            importlib.import_module(module).main(shlex.split(line))
        return getattr(end.value, "code", 0)

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", stop)
    return run


def _shown(whole):
    """Return the commands as test cases, each once."""
    cases = sorted({command[:3] for command in _commands() if command[3] is whole})
    return [pytest.param(*case, id=" ".join(case)) for case in cases]


@pytest.mark.parametrize(("place", "module", "line"), _shown(whole=True))
def test_each_shown_command_exists(place, module, line, parse):
    assert not parse(module, line)


@pytest.mark.parametrize(("place", "module", "line"), _shown(whole=False))
def test_each_named_command_exists(place, module, line, parse, capsys):
    if parse(module, line):
        said = capsys.readouterr().err
        assert "arguments are required" in said or "expected one argument" in said


def test_the_search_finds_the_commands_of_the_readme():
    lines = [line for place, _, line, _ in _commands() if place == "README.md"]
    assert any(line.startswith("audit") for line in lines)
