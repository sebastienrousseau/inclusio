# SPDX-FileCopyrightText: 2026 Sebastien Rousseau <sebastienrousseau@users.noreply.github.com>
# SPDX-License-Identifier: Apache-2.0 OR MIT
"""What meta.yaml registers for a template, with an error for each gap."""

import sys

import yaml


def stop(message):
    """Say what is wrong and end with status 1."""
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def load_yaml(path, what):
    """Return the content of the YAML file at *path*."""
    if not path.exists():
        stop(f"{what}{path} not found")
    with open(path) as f:
        return yaml.safe_load(f)


def template_entry(meta, doc_id):
    """Return what meta.yaml registers under `templates:` for *doc_id*."""
    templates = meta.get("templates") or {}
    if doc_id not in templates:
        stop(f"No template registered for '{doc_id}'\nAvailable: {', '.join(templates) or 'none'}")
    entry = templates[doc_id]
    missing = [key for key in ("template", "data") if not entry.get(key)]
    if missing:
        stop(f"templates.{doc_id} in meta.yaml lacks: {', '.join(missing)}")
    return entry


def template_data(root, doc_id, entry):
    """Return the data for *doc_id*, tailored data first."""
    data_file = root / "data" / entry["data"]
    tailored = root / "data" / "tailored" / f"{doc_id}.yaml"
    if entry.get("allow_tailored_override", True) and tailored.exists():
        data_file = tailored
    return load_yaml(data_file, "Data file ")
