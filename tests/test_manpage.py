# SPDX-License-Identifier: Apache-2.0 OR MIT
"""The manual pages say what `--help` says, both ways, and --version works."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from inclusio import __version__
from inclusio.cli import command_line
from inclusio.mcp import server

ROOT = Path(__file__).resolve().parents[1]
OPTION = r"(?<![\w-])--?[a-zA-Z][a-z-]*"
SECTIONS = [
    "NAME",
    "SYNOPSIS",
    "DESCRIPTION",
    "OPTIONS",
    "EXIT STATUS",
    "ENVIRONMENT",
    "EXAMPLES",
    "REPORTING BUGS",
    "SEE ALSO",
]
PROGRAMS = [
    pytest.param(command_line, "inclusio", "inclusio.cli.build", id="inclusio"),
    pytest.param(server, "inclusio-mcp", "inclusio.mcp.server", id="inclusio-mcp"),
]


def _parsers(parser: argparse.ArgumentParser) -> Iterator[argparse.ArgumentParser]:
    yield parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                yield from _parsers(child)


def _offered(parser: argparse.ArgumentParser) -> dict[str, set[str]]:
    """Command -> the options its `--help` lists."""
    found = {}
    for one in _parsers(parser):
        text = one.format_help().split("\noptions:\n")[1]
        entries = re.findall(r"^  (-.*?)(?:  |$)", text, re.MULTILINE)
        found[one.prog] = set(re.findall(OPTION, " ".join(entries)))
    return found


def _page(prog: str) -> str:
    text = (ROOT / "man" / f"{prog}.1").read_text(encoding="utf-8")
    return text.replace("\\-", "-").replace(".SH\n", ".SH ")


def _documented(prog: str) -> dict[str, set[str]]:
    """Command -> the options that the page lists."""
    text = _page(prog)
    parts = {prog: text.split(".SH OPTIONS\n")[1].split("\n.SH ")[0]}
    if ".SH COMMANDS\n" in text:
        commands = text.split(".SH COMMANDS\n")[1].split("\n.SH ")[0]
        for block in commands.split(".SS \\fB")[1:]:
            name, _, rest = block.partition("\\fR")
            parts[name] = rest
    found = {}
    for name, body in parts.items():
        entries = re.findall(r"^\.TP\n(\\fB-.*)$", body, re.MULTILINE)
        plain = re.sub(r"\\f[BIR]", " ", " ".join(entries))
        found[name] = set(re.findall(OPTION, plain))
        if "[-h]" in body:  # only in the usage line of a command
            found[name] |= {"-h", "--help"}
    return found


@pytest.mark.parametrize(("module", "prog", "_run"), PROGRAMS)
def test_page_and_help_have_the_same_commands_and_options(module, prog, _run):
    offered = _offered(module.build_parser())
    assert {"-h", "--help", "--version"} <= offered[prog]
    assert _documented(prog) == offered


@pytest.mark.parametrize(("_module", "prog", "_run"), PROGRAMS)
def test_page_has_every_section_in_order_and_the_version(_module, prog, _run):
    text = _page(prog)
    found = re.findall(r"^\.SH (.+)$", text, re.MULTILINE)
    assert [name for name in found if name in SECTIONS] == SECTIONS
    assert f'"{prog} {__version__}"' in text.splitlines()[0]


@pytest.mark.parametrize("option", ["--version", "--help"])
@pytest.mark.parametrize(("_module", "prog", "run"), PROGRAMS)
def test_version_and_help_print_to_stdout_and_end_well(_module, prog, run, option):
    done = subprocess.run(
        [sys.executable, "-m", run, option], capture_output=True, text=True, cwd=ROOT, timeout=60
    )
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.startswith(f"{prog} {__version__}\n" if option == "--version" else "usage:")


def test_the_version_is_the_one_in_pyproject():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'\nversion = "{__version__}"\n' in text
