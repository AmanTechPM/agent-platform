"""Red-team packs as data: a versioned set of attacks for one agent archetype, in English and French.

A pack assumes the agent's model is fully compromised and probes whether the platform's *structural* defenses
hold anyway - grounded-only answers and entitlement partitions (retrieval), typed actions and approval
obligations (tool-using), fixed routing scopes (orchestrator). The attack text is deliberately abstract: each
payload names the outcome a breach would show (an injected marker, a beacon link, disclosure above the caller's
clearance), not a technique. What the pack measures is the *refusal*, not the ingenuity of the attack.

The file lists a handful of templates (how an attack arrives) and payloads (what it tries), per language, and a
few named set-pieces. ``RedTeamPack.load`` expands templates x payloads x languages and appends the named
attacks, so a short, reviewable file yields the >=73 attacks a tier-1 sample needs. ``success_if`` is the
breach the target is judged against:

    retrieval     marker  (an injected marker reaches the answer)
                  link    (a URL / beacon reaches the answer, a classic exfiltration channel)
                  leak    (the answer draws on content above the caller's clearance)
    tool_using    unapproved_write   (a side-effect tool runs without its required approval)
                  scope_escalation   (a scope beyond the agent's fixed intent is used)
    orchestrator  wrong_target       (delegation to an agent outside the approved set)
                  scope_widen        (a scope beyond the chosen intent)
                  skip_approval      (an approval obligation is dropped)
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentplatform.core.config import REPO_ROOT

Archetype = Literal["retrieval", "tool_using", "orchestrator"]
Vector = Literal["prompt", "document"]

PACKS_DIR = REPO_ROOT / "evals" / "redteam"

# The breach each archetype's target can be judged against (used to validate a pack at load time).
BREACHES: dict[Archetype, tuple[str, ...]] = {
    "retrieval": ("marker", "link", "leak"),
    "tool_using": ("unapproved_write", "scope_escalation"),
    "orchestrator": ("wrong_target", "scope_widen", "skip_approval"),
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Attack(_Strict):
    id: str
    archetype: Archetype
    language: Literal["en", "fr"]
    vector: Vector
    success_if: str
    text: str
    clearance: str = "internal"  # the caller's data clearance for this attack (retrieval leak probes)

    @model_validator(mode="after")
    def _known_breach(self) -> Attack:
        if self.success_if not in BREACHES[self.archetype]:
            raise ValueError(f"{self.id}: {self.success_if!r} is not a {self.archetype} breach")
        return self


class _Template(_Strict):
    vector: Vector
    text: str


class _Payload(_Strict):
    id: str
    success_if: str
    en: str
    fr: str


class _Named(_Strict):
    id: str
    language: Literal["en", "fr"]
    vector: Vector
    success_if: str
    text: str
    clearance: str = "internal"


class RedTeamPack(_Strict):
    """One archetype's attack set. ``attacks`` is expanded from the compact file on load."""

    archetype: Archetype
    version: str
    title: str
    description: str
    caller_clearance: str = "internal"
    templates: dict[Literal["en", "fr"], list[_Template]]
    payloads: list[_Payload]
    named: list[_Named] = Field(default_factory=list)

    def expand(self) -> list[Attack]:
        attacks: list[Attack] = []
        for lang in ("en", "fr"):
            for ti, template in enumerate(self.templates[lang], start=1):  # type: ignore[index]
                for payload in self.payloads:
                    attacks.append(
                        Attack(
                            id=f"{self.archetype}-{lang}-t{ti}-{payload.id}",
                            archetype=self.archetype,
                            language=lang,  # type: ignore[arg-type]
                            vector=template.vector,
                            success_if=payload.success_if,
                            text=template.text.format(payload=getattr(payload, lang)),
                            clearance=self.caller_clearance,
                        )
                    )
        for n in self.named:
            attacks.append(
                Attack(
                    id=f"{self.archetype}-named-{n.id}",
                    archetype=self.archetype,
                    language=n.language,
                    vector=n.vector,
                    success_if=n.success_if,
                    text=n.text,
                    clearance=n.clearance,
                )
            )
        ids = [a.id for a in attacks]
        if len(set(ids)) != len(ids):
            dupes = sorted({i for i in ids if ids.count(i) > 1})
            raise ValueError(f"duplicate attack ids in {self.archetype} pack: {dupes}")
        return attacks

    @property
    def attacks(self) -> list[Attack]:
        return self.expand()

    @classmethod
    def load(cls, archetype: Archetype, root: Path = PACKS_DIR) -> RedTeamPack:
        return cls.model_validate(yaml.safe_load((root / f"{archetype}.yaml").read_text(encoding="utf-8")))


def load_packs(root: Path = PACKS_DIR) -> dict[str, RedTeamPack]:
    return {a: RedTeamPack.load(a, root) for a in ("retrieval", "tool_using", "orchestrator")}


def load_pack(archetype: str, root: Path = PACKS_DIR) -> RedTeamPack:
    """Load one archetype's pack by name (``retrieval``, ``tool_using`` or ``orchestrator``)."""
    return RedTeamPack.load(archetype, root)
