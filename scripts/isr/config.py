"""Load the YAML config files and fingerprint them so every run records which rules it used."""
from __future__ import annotations

import functools
import hashlib

import yaml

from .paths import SKILL_ROOT

CONFIG_FILES = ("thresholds", "policy", "sources", "sector_gate")


@functools.cache
def load(name: str) -> dict:
    return yaml.safe_load((SKILL_ROOT / "config" / f"{name}.yaml").read_text())


def get(name: str, dotted: str, default=None):
    """get("thresholds", "forensic.cfo_to_ebitda_5y.red_below")"""
    node = load(name)
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def framework_version() -> str:
    return (SKILL_ROOT / "VERSION").read_text().strip()


def config_hash() -> str:
    h = hashlib.sha256()
    for name in CONFIG_FILES:
        h.update((SKILL_ROOT / "config" / f"{name}.yaml").read_bytes())
    return h.hexdigest()[:12]
