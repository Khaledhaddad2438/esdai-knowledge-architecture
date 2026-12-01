"""
ESDAI - Knowledge Network Example

An illustrative example of concept identity
and relationship-based knowledge representation.

Copyright (c) 2026
Khaled Elhaddad – Founder & Architecture Designer
"""

import hashlib
import unicodedata
from dataclasses import dataclass, field


def normalize_name(name: str) -> str:
    """Normalize a concept name."""
    return unicodedata.normalize(
        "NFKC", name
    ).strip().casefold()


def make_fingerprint(name: str) -> str:
    """Generate a stable 64-bit concept fingerprint."""
    normalized = normalize_name(name)

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()[:16]


@dataclass
class Concept:
    name: str
    fingerprint: str = field(init=False)
    relationships: list = field(default_factory=list)

    def __post_init__(self):
        self.fingerprint = make_fingerprint(self.name)

    def connect(self, relation: str, target: "Concept"):
        self.relationships.append({
            "relation": relation,
            "target": target.fingerprint
        })


def main():
    combustion = Concept("Combustion")
    oxygen = Concept("Oxygen")
    heat = Concept("Heat")

    combustion.connect("requires", oxygen)
    combustion.connect("requires", heat)

    concepts = [combustion, oxygen, heat]

    for concept in concepts:
        print(f"\nConcept: {concept.name}")
        print(f"Fingerprint: {concept.fingerprint}")

        for relationship in concept.relationships:
            print(
                f"  {relationship['relation']} -> "
                f"{relationship['target']}"
            )


if __name__ == "__main__":
    main()