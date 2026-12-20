from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class EvalSpec:
    target: Callable[[str], str]
    scorers: list
    label: str
    path: Path


def load_spec(path: str | Path) -> EvalSpec:
    p = Path(path)
    spec = importlib.util.spec_from_file_location(p.stem, p)
    if spec is None or spec.loader is None:
        raise ValueError(f"{p}: cannot import as a module")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    target = getattr(mod, "target", None)
    if not callable(target):
        raise ValueError(f"{p}: must define a callable 'target(input) -> str'")
    scorers = getattr(mod, "scorers", None)
    if not isinstance(scorers, list):
        raise ValueError(f"{p}: must define a list 'scorers'")
    label = getattr(mod, "label", p.stem)
    return EvalSpec(target=target, scorers=scorers, label=str(label), path=p)
