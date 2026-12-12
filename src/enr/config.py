"""Configuration et chemins."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def cfg() -> dict[str, Any]:
    with open(ROOT / "configs" / "config.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def path(key: str) -> Path:
    """Chemin du projet ; ENR_HOME permet aux tests de travailler dans un dossier temporaire."""
    base = Path(os.environ.get("ENR_HOME", ROOT))
    p = base / cfg()["paths"][key]
    (p if p.suffix == "" else p.parent).mkdir(parents=True, exist_ok=True)
    return p


def logger(name: str) -> logging.Logger:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)-8s | %(message)s", datefmt="%H:%M:%S")
    return logging.getLogger(name)
