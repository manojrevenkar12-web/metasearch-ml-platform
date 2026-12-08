"""Settings live in configs/*.yml and contracts/*.yml; code reads them here."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Config:
    world: dict[str, Any]
    designs: dict[str, Any]
    lab: dict[str, Any]

    def design(self, name: str) -> dict[str, Any]:
        """A design by name; ablations are the platform with one setting changed."""
        if name in ("team_owned", "platform"):
            return dict(self.designs[name])
        if name in self.designs["ablations"]:
            return {**self.designs["platform"], **self.designs["ablations"][name]}
        raise KeyError(name)

    def design_names(self) -> list[str]:
        return ["team_owned", "platform", *self.designs["ablations"]]


def load(root: Path | str = ".") -> Config:
    root = Path(root)

    def read(name: str) -> dict[str, Any]:
        with open(root / "configs" / name) as f:
            return yaml.safe_load(f)

    return Config(world=read("world.yml"), designs=read("designs.yml"), lab=read("lab.yml"))
