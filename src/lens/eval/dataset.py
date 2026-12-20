from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Case:
    id: str
    input: str
    expected: str | None = None
    metadata: dict = field(default_factory=dict)


def load_dataset(path: str | Path) -> list[Case]:
    p = Path(path)
    if p.suffix in (".yaml", ".yml"):
        raw = yaml.safe_load(p.read_text())
    elif p.suffix == ".jsonl":
        raw = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    else:
        raise ValueError(f"{p}: unsupported dataset format (use .yaml or .jsonl)")
    if not isinstance(raw, list):
        raise ValueError(f"{p}: dataset must be a list of cases")
    cases = []
    for i, d in enumerate(raw):
        if not isinstance(d, dict) or "id" not in d or "input" not in d:
            raise ValueError(f"{p}: case {i} must have 'id' and 'input'")
        cases.append(Case(id=str(d["id"]), input=str(d["input"]),
                          expected=d.get("expected"), metadata=d.get("metadata", {})))
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ValueError(f"{p}: expected at least one case and unique IDs")
    return cases
