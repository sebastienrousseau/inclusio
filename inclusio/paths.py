# SPDX-FileCopyrightText: 2026 Sebastien Rousseau <sebastienrousseau@users.noreply.github.com>
# SPDX-License-Identifier: Apache-2.0 OR MIT
"""Where the engine finds its own files, and the content to work on.

The engine's own files are the LaTeX classes (`core/`), the templates
(`templates/`) and the shell scripts (`scripts/`). In a checkout they lie
beside the package; the wheel puts them inside it.
"""

import os
import warnings
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parent


def engine_root():
    """Return the folder that holds `core/`, `templates/` and `scripts/`."""
    return _PACKAGE if (_PACKAGE / "core" / "cls").is_dir() else _PACKAGE.parent


def content_root():
    """Return the folder that holds `data/meta.yaml` and the sources.

    In this order: `INCLUSIO_CONTENT_DIR`, the current folder when it has
    a `data/meta.yaml`, the engine's checkout with its own fixtures, and
    the current folder.
    """
    named = os.environ.get("INCLUSIO_CONTENT_DIR") or _legacy_content_dir()
    if named:
        return Path(named).resolve()
    here = Path.cwd()
    for root in (here, engine_root()):
        if (root / "data" / "meta.yaml").is_file():
            return root
    return here


def _legacy_content_dir():
    """Return `EUXIS_CONTENT_DIR`, the old name, with a warning."""
    named = os.environ.get("EUXIS_CONTENT_DIR")
    if named:
        warnings.warn(
            "EUXIS_CONTENT_DIR is deprecated; use INCLUSIO_CONTENT_DIR. "
            "Legacy support will be removed in inclusio v0.3.",
            DeprecationWarning,
            stacklevel=3,
        )
    return named
