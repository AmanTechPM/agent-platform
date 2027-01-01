"""Repository paths and the platform settings in ``config/platform.yaml``."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = REPO_ROOT / "config"
REGISTRY_DIR = REPO_ROOT / "registry"
REPORTS_DIR = REPO_ROOT / "reports" / "latest"


def load_yaml(path: str | Path) -> Any:
    p = Path(path)
    if not p.is_absolute():
        p = CONFIG_DIR / p
    with p.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@dataclass(frozen=True)
class Settings:
    """Typed view of ``config/platform.yaml``; everything the control plane enforces is a number here."""

    raw: dict[str, Any] = field(repr=False)

    @classmethod
    def load(cls, path: str | Path = "platform.yaml") -> Settings:
        return cls(load_yaml(path))

    # identity -----------------------------------------------------------------------------------------------
    @property
    def issuer(self) -> str:
        return self.raw["issuer"]

    @property
    def idp_issuer(self) -> str:
        return self.raw["idp_issuer"]

    @property
    def platform_url(self) -> str:
        return self.raw["platform_url"]

    @property
    def audiences(self) -> dict[str, str]:
        return dict(self.raw["audiences"])

    def token_ttl(self, tier: int) -> int:
        return int(self.raw["tokens"]["ttl_seconds"][tier])

    @property
    def assertion_max_age(self) -> int:
        return int(self.raw["tokens"]["assertion_max_age_seconds"])

    @property
    def clock_skew(self) -> int:
        return int(self.raw["tokens"]["clock_skew_seconds"])

    # delegation and data ------------------------------------------------------------------------------------
    @property
    def max_chain_depth(self) -> int:
        return int(self.raw["delegation"]["max_chain_depth"])

    @property
    def tier_inheritance(self) -> bool:
        return bool(self.raw["delegation"]["tier_inheritance"])

    def rank(self, classification: str) -> int:
        return int(self.raw["classification"]["ranks"][classification])

    def lowest(self, *classifications: str) -> str:
        return min(classifications, key=self.rank)

    def eligible_model_tiers(self, classification: str) -> list[str]:
        return list(self.raw["classification"]["model_tiers"][classification])

    # lifecycle ----------------------------------------------------------------------------------------------
    @property
    def evidence(self) -> dict[str, Any]:
        return self.raw["evidence"]

    def evidence_thresholds(self, tier: int) -> dict[str, float]:
        return dict(self.raw["evidence"]["tiers"][tier])

    def approval_rule(self, tier: int) -> dict[str, Any]:
        return dict(self.raw["approvals"]["tiers"][tier])

    @property
    def approver_roles(self) -> list[str]:
        return list(self.raw["approvals"]["approver_roles"])

    @property
    def segregation_of_duties(self) -> bool:
        return bool(self.raw["approvals"]["segregation_of_duties"])

    @property
    def suspension_roles(self) -> list[str]:
        return list(self.raw["suspension"]["roles"])

    # revocation ---------------------------------------------------------------------------------------------
    @property
    def pull_interval(self) -> float:
        return float(self.raw["revocation"]["pull_interval_seconds"])

    @property
    def revocation_model(self) -> dict[str, Any]:
        return dict(self.raw["revocation"]["model"])
