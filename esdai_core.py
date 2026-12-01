from __future__ import annotations
import copy
import hashlib
import itertools
import math
import re
import unicodedata
import uuid
from collections import deque
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType
from typing import Any

SCHEMA_VERSION = 1
_IDENT = re.compile(r"[a-z][a-z0-9_]*")
_FP = re.compile(r"[0-9a-f]{16}")
_OUTCOMES = ("verified", "refuted", "observed")
_TOP_KEYS = {"schema_version", "concepts", "links", "relations"}
_CONCEPT_KEYS = {"name", "kind", "fingerprint", "aliases", "experiments"}
_EXPERIMENT_KEYS = {"id", "timestamp", "conditions", "result", "outcome",
                    "verified", "source", "method", "uncertainty"}
_MAX_VALUE_DEPTH = 20


# ---------- Input validation ----------

def _check_name(value: Any, what: str = "concept name") -> str:
    # Names must be non-empty strings.
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a string, got {type(value).__name__}")
    if not value.strip():
        raise ValueError(f"{what} cannot be empty or whitespace")
    return value


def _check_ident(value: Any, what: str) -> str:
    # Identifiers (kinds, relation names) are lowercase snake_case.
    if not isinstance(value, str) or not _IDENT.fullmatch(value):
        raise ValueError(f"invalid {what}: {value!r} (use lowercase letters, digits, underscores)")
    return value


def _check_int(value: Any, what: str, minimum: int) -> int:
    # bool is a subclass of int, so it is rejected explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{what} must be an integer")
    if value < minimum:
        raise ValueError(f"{what} must be >= {minimum}")
    return value


def _check_optional_str(value: Any, what: str) -> Any:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{what} must be a string or None")
    return value


def _check_value(value: Any, path: str = "value", depth: int = 0) -> Any:
    """
    Validate a nested value and return a normalized copy of it.
    Supported types only: None, bool, int, finite float, str, list/tuple,
    and dict with string keys. Tuples are converted to lists.
    """
    if depth > _MAX_VALUE_DEPTH:
        raise ValueError(f"{path}: nesting deeper than {_MAX_VALUE_DEPTH}")
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path}: non-finite float is not allowed")
        return value
    if isinstance(value, (list, tuple)):
        return [_check_value(x, f"{path}[{i}]", depth + 1) for i, x in enumerate(value)]
    if isinstance(value, dict):
        out = {}
        for k, x in value.items():
            if not isinstance(k, str):
                raise ValueError(f"{path}: dict keys must be strings, got {type(k).__name__}")
            out[k] = _check_value(x, f"{path}.{k}", depth + 1)
        return out
    raise ValueError(f"{path}: unsupported type {type(value).__name__}")


def _check_conditions(conditions: Any) -> dict:
    if not isinstance(conditions, dict):
        raise ValueError("conditions must be a dict with string keys")
    return _check_value(conditions, "conditions")


def _normalize_timestamp(value: Any, owner: str) -> str:
    """
    Accept only a full ISO 8601 datetime with an explicit timezone.
    Date-only strings and naive datetimes are rejected.
    The result is converted to UTC.
    """
    if not isinstance(value, str):
        raise ValueError(f"timestamp of experiment in {owner!r} must be a string")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"timestamp of experiment in {owner!r} is not valid ISO 8601: {value!r}")
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"timestamp of experiment in {owner!r} must include a timezone: {value!r}")
    return dt.astimezone(timezone.utc).isoformat()


def normalize_name(name: str) -> str:
    """Normalize a concept name: NFKC, then strip, then casefold."""
    return unicodedata.normalize("NFKC", name).strip().casefold()


def make_fingerprint(name: str) -> str:
    """Stable fingerprint of the normalized name: SHA-256 truncated to 16 hex chars (64 bits)."""
    _check_name(name)
    return hashlib.sha256(normalize_name(name).encode("utf-8")).hexdigest()[:16]


def _normalize_experiment(e: Any, owner: str) -> dict:
    # Validate every field of an experiment record and return a clean copy.
    if not isinstance(e, dict) or set(e) != _EXPERIMENT_KEYS:
        raise ValueError(f"malformed experiment in {owner!r}: needs exactly {sorted(_EXPERIMENT_KEYS)}")
    if not isinstance(e["id"], str) or not e["id"].strip():
        raise ValueError(f"experiment in {owner!r} has an invalid id")
    conditions = _check_conditions(e["conditions"])
    result = _check_value(e["result"], f"result of {owner!r}")
    if e["outcome"] not in _OUTCOMES:
        raise ValueError(f"experiment in {owner!r} has unknown outcome {e['outcome']!r}")
    # The verified flag must agree with the outcome.
    if not isinstance(e["verified"], bool) or e["verified"] != (e["outcome"] == "verified"):
        raise ValueError(f"experiment in {owner!r}: verified flag contradicts outcome")
    for key in ("source", "method", "uncertainty"):
        _check_optional_str(e[key], key)
    return {
        "id": e["id"],
        "timestamp": _normalize_timestamp(e["timestamp"], owner),
        "conditions": conditions,
        "result": result,
        "outcome": e["outcome"],
        "verified": e["verified"],
        "source": e["source"],
        "method": e["method"],
        "uncertainty": e["uncertainty"],
    }


# ---------- Concept ----------

class ConceptStatus(str, Enum):
    HYPOTHESIS = "hypothesis"   # no decisive experiments yet
    VERIFIED = "verified"       # only supporting evidence
    REFUTED = "refuted"         # only contradicting evidence
    CONTESTED = "contested"     # both supporting and contradicting evidence


class Concept:
    # __slots__ removes the instance __dict__; __setattr__ blocks direct writes.
    __slots__ = ("__name", "__kind", "__fingerprint", "__experiments")

    def __init__(self, name: str, kind: str = "concept"):
        # object.__setattr__ bypasses the blocking __setattr__ during construction.
        object.__setattr__(self, "_Concept__name", _check_name(name).strip())
        object.__setattr__(self, "_Concept__kind", _check_ident(kind, "concept kind"))
        object.__setattr__(self, "_Concept__fingerprint", make_fingerprint(name))
        object.__setattr__(self, "_Concept__experiments", [])

    def __setattr__(self, name, value):
        # Attributes may only change through the official methods.
        raise AttributeError("Concept attributes must be modified through official methods")

    @property
    def name(self) -> str:
        return self.__name

    @property
    def kind(self) -> str:
        return self.__kind

    @property
    def fingerprint(self) -> str:
        return self.__fingerprint

    @property
    def aliases(self) -> set[str]:
        # Alternate names are not supported in the current schema.
        return set()

    @property
    def experiments(self) -> list[dict]:
        # Deep copy: modifying the returned list does not change the stored records.
        return copy.deepcopy(self.__experiments)

    @property
    def status(self) -> ConceptStatus:
        # Derived from the full experiment history, not just the latest entry.
        has_ver = any(e["outcome"] == "verified" for e in self.__experiments)
        has_ref = any(e["outcome"] == "refuted" for e in self.__experiments)

        if has_ver and has_ref:
            return ConceptStatus.CONTESTED
        if has_ver:
            return ConceptStatus.VERIFIED
        if has_ref:
            return ConceptStatus.REFUTED

        return ConceptStatus.HYPOTHESIS

    def add_experiment(
        self,
        conditions: dict,
        result: Any,
        verified: bool = False,
        refuted: bool = False,
        source: str | None = None,
        method: str | None = None,
        uncertainty: str | None = None,
    ) -> dict:

        if not isinstance(verified, bool) or not isinstance(refuted, bool):
            raise ValueError("verified and refuted must be bools")

        if verified and refuted:
            raise ValueError("experiment cannot be both verified and refuted")

        outcome = "refuted" if refuted else "verified" if verified else "observed"

        # Every experiment gets a random unique id and a UTC timestamp.
        entry = _normalize_experiment({
            "id": uuid.uuid4().hex,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "conditions": conditions,
            "result": result,
            "outcome": outcome,
            "verified": outcome == "verified",
            "source": source,
            "method": method,
            "uncertainty": uncertainty,
        }, self.__name)

        self.__experiments.append(entry)

        return copy.deepcopy(entry)

    def _restore_experiment(self, entry: dict) -> None:
        # Used only by KnowledgeNetwork.from_dict, after the record has been validated.
        self.__experiments.append(_normalize_experiment(entry, self.__name))

    def _set_kind(self, kind: str) -> None:
        # Called only by KnowledgeNetwork.set_concept_kind.
        _check_ident(kind, "concept kind")
        object.__setattr__(self, "_Concept__kind", kind)

    def to_dict(self) -> dict:
        return {
            "name": self.__name,
            "kind": self.__kind,
            "fingerprint": self.__fingerprint,
            "aliases": [],
            "experiments": self.experiments,
        }

    def __repr__(self) -> str:
        return (
            f"Concept(name={self.__name!r}, "
            f"fp={self.__fingerprint!r}, "
            f"status={self.status.value!r}, "
            f"experiments={len(self.__experiments)})"
        )


# ---------- KnowledgeNetwork ----------

class KnowledgeNetwork:
    def __init__(self):
        # Internal storage. Public access goes through read-only views.
        self._concepts: dict[str, Concept] = {}
        self._links: dict[str, set[tuple[str, str]]] = {}
        self._relations: dict[str, dict[str, str]] = {}

    # ----- Read-only views -----
    @property
    def concepts(self):
        return MappingProxyType(dict(self._concepts))

    @property
    def relations(self):
        return MappingProxyType({r: MappingProxyType(dict(s)) for r, s in self._relations.items()})

    @property
    def links(self):
        return MappingProxyType({fp: frozenset(e) for fp, e in self._links.items()})

    # ----- Concepts -----
    def _check_compatible(self, name: str, kind: str | None) -> str:
        # Validate without mutating: name is valid, not a hash collision, and kind does not conflict.
        _check_name(name)
        if kind is not None:
            _check_ident(kind, "concept kind")
        fp = make_fingerprint(name)
        if fp in self._concepts:
            existing = self._concepts[fp]
            # Same fingerprint but different normalized name means a hash collision.
            if normalize_name(existing.name) != normalize_name(name):
                raise ValueError(
                    f"fingerprint collision: {existing.name!r} and {name.strip()!r} share {fp}")
            if kind is not None and kind != existing.kind:
                raise ValueError(
                    f"{existing.name!r} already has kind {existing.kind!r}; "
                    f"use set_concept_kind to change it")
        return fp

    def add_concept(self, name: str, kind: str | None = None) -> Concept:
        fp = self._check_compatible(name, kind)
        if fp in self._concepts:
            # Spelling variants (e.g. "combustion ") resolve to the existing concept.
            return self._concepts[fp]
        c = Concept(name, kind or "concept")
        self._concepts[fp] = c
        self._links[fp] = set()
        return c

    def set_concept_kind(self, name: str, kind: str) -> Concept:
        # The only official way to change a concept's kind.
        _check_ident(kind, "concept kind")
        fp = self._require_concept_fp(name)
        self._concepts[fp]._set_kind(kind)
        return self._concepts[fp]

    def _require_concept_fp(self, name: str) -> str:
        fp = make_fingerprint(name)
        if fp not in self._concepts:
            raise KeyError(f"Unknown concept: {name!r}")
        return fp

    def add_experiment(self, name: str, conditions: dict, result: Any, **kwargs) -> dict:
        # Adds an experiment to an existing concept.
        fp = self._require_concept_fp(name)
        entry = self._concepts[fp].add_experiment(conditions, result, **kwargs)
        return entry

    # ----- Relations -----
    def _resolve_inverse(self, relation: str, inverse: str | None) -> str:
        # Use the stored inverse if the relation is already defined and no inverse is given.
        existing = self._relations.get(relation)
        if inverse is None:
            return existing["inverse"] if existing else relation
        return inverse

    def is_directed(self, relation: str) -> bool:
        # A relation is directed when its inverse differs from itself.
        _check_ident(relation, "relation name")
        if relation not in self._relations:
            raise KeyError(f"Unknown relation: {relation!r}")
        return self._relations[relation]["inverse"] != relation

    def _check_relation(self, relation: str, inverse: str) -> None:
        # Reject any conflict with an existing definition, without mutating.
        existing = self._relations.get(relation)
        if existing and existing["inverse"] != inverse:
            raise ValueError(
                f"relation {relation!r} already has inverse {existing['inverse']!r}, "
                f"cannot redefine it as {inverse!r}")
        peer = self._relations.get(inverse)
        if peer and peer["inverse"] != relation:
            raise ValueError(
                f"relation {inverse!r} is already the inverse of {peer['inverse']!r}, "
                f"cannot pair it with {relation!r}")

    def link(self, a_name: str, b_name: str,
             relation: str = "related",
             inverse: str | None = None,
             autocreate: bool = False,
             directed: bool | None = None) -> tuple[str, str, str]:
        """
        Add an edge a->b and its reverse b->a, atomically: all checks run first, then state changes.
        - Without `inverse`: uses the stored definition if the relation exists, otherwise defines it as undirected.
        - directed=True requires a distinct inverse; directed=False rejects a distinct inverse.
        - autocreate=False (default): an unknown concept name raises KeyError.
        """
        _check_name(a_name)
        _check_name(b_name)
        _check_ident(relation, "relation name")
        if inverse is not None:
            _check_ident(inverse, "inverse relation name")
        if directed is not None and not isinstance(directed, bool):
            raise ValueError("directed must be True, False or None")
        if make_fingerprint(a_name) == make_fingerprint(b_name):
            raise ValueError("self-links are not allowed")

        # 1) Validation only, no mutation.
        if not autocreate:
            self._require_concept_fp(a_name)
            self._require_concept_fp(b_name)
        else:
            self._check_compatible(a_name, None)
            self._check_compatible(b_name, None)
        inv = self._resolve_inverse(relation, inverse)
        is_dir = inv != relation
        if directed is True and not is_dir:
            raise ValueError(f"directed relation {relation!r} needs a distinct inverse")
        if directed is False and is_dir:
            raise ValueError(f"relation {relation!r} is undirected but was given inverse {inv!r}")
        self._check_relation(relation, inv)

        # 2) Mutation. Nothing here can fail after the checks above.
        self._relations[relation] = {"inverse": inv}
        self._relations[inv] = {"inverse": relation}
        a = self.add_concept(a_name)
        b = self.add_concept(b_name)
        self._links[a.fingerprint].add((b.fingerprint, relation))
        self._links[b.fingerprint].add((a.fingerprint, inv))
        return (a.fingerprint, b.fingerprint, relation)

    # ----- Queries -----
    def neighbors(self, name: str) -> list[dict]:
        fp = make_fingerprint(name)
        if fp not in self._concepts:
            return []
        out = []
        for other_fp, relation in sorted(self._links.get(fp, set())):
            other = self._concepts.get(other_fp)
            if other:
                out.append({
                    "name": other.name,
                    "fingerprint": other_fp,
                    "relation": relation,
                    "status": other.status.value,
                })
        return out

    def get_related(self, name: str) -> list[dict]:
        return self.neighbors(name)

    def get_path(self, start: str, end: str) -> list[str]:
        # Breadth-first search for the shortest path between two concepts.
        start_fp = make_fingerprint(start)
        end_fp = make_fingerprint(end)
        if start_fp not in self._concepts or end_fp not in self._concepts:
            return []
        visited = {start_fp}
        queue = deque([[start_fp]])
        while queue:
            path = queue.popleft()
            last = path[-1]
            if last == end_fp:
                return [self._concepts[fp].name for fp in path]
            for nxt, _ in sorted(self._links.get(last, ())):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(path + [nxt])
        return []

    def _within(self, a_fp: str, b_fp: str, max_depth: int) -> bool:
        # True if b is reachable from a within max_depth hops.
        if a_fp == b_fp:
            return True
        frontier = {a_fp}
        seen = {a_fp}
        for _ in range(max_depth):
            nxt = set()
            for fp in frontier:
                for other, _ in self._links.get(fp, ()):
                    if other == b_fp:
                        return True
                    if other not in seen:
                        nxt.add(other)
            seen |= nxt
            frontier = nxt
            if not frontier:
                break
        return False

    def discover_combinations(self, names: list[str], size: int = 3,
                              max_depth: int = 2, limit: int | None = None,
                              allow_unknown: bool = False) -> list[dict]:
        """
        A combination is new if no two of its members are connected within max_depth hops.
        - Unknown concepts raise KeyError unless allow_unknown=True.
        - Duplicate names (including case or whitespace variants) are merged by fingerprint.
        """
        if not isinstance(names, (list, tuple, set, frozenset)):
            raise ValueError("names must be a list, tuple, set or frozenset of strings")
        _check_int(size, "size", 2)
        _check_int(max_depth, "max_depth", 1)
        if limit is not None:
            _check_int(limit, "limit", 1)

        # Deduplicate by fingerprint, keeping one display name per concept.
        display: dict[str, str] = {}
        for n in names:
            _check_name(n)
            fp = make_fingerprint(n)
            if fp not in self._concepts and not allow_unknown:
                raise KeyError(f"Unknown concept: {n!r}")
            label = self._concepts[fp].name if fp in self._concepts else n.strip()
            display.setdefault(fp, label)

        fps_all = sorted(display)
        if size > len(fps_all):
            return []
        out = []
        for combo in itertools.combinations(fps_all, size):
            novel = all(
                not self._within(combo[i], combo[j], max_depth)
                for i in range(len(combo))
                for j in range(i + 1, len(combo))
            )
            if novel:
                out.append({
                    "combination": [display[f] for f in combo],
                    "fingerprints": list(combo),
                    "status": "new_hypothesis",
                })
                if limit is not None and len(out) >= limit:
                    break
        return out

    # ----- Consistency -----
    def verify_consistency(self) -> list[dict]:
        """
        Return structured issues as {code, message} dicts.
        An empty list means the network is consistent.
        """
        issues: list[dict] = []

        def add(code: str, message: str) -> None:
            issues.append({"code": code, "message": message})

        # Concepts: type, fingerprint, and a matching links entry.
        for fp, c in self._concepts.items():
            if not isinstance(c, Concept):
                add("bad_concept", f"entry {fp} is not a Concept")
                continue
            if make_fingerprint(c.name) != fp or c.fingerprint != fp:
                add("fingerprint_mismatch", f"fingerprint {fp} does not match {c.name!r}")
            if fp not in self._links:
                add("missing_links_entry", f"concept {c.name!r} has no links entry")

        # Links entries must belong to existing concepts.
        for fp in self._links:
            if fp not in self._concepts:
                add("orphan_links_entry", f"links entry {fp} has no concept")

        # Relations must be symmetric: inverse of inverse is the original relation.
        for rel, spec in self._relations.items():
            inv = spec.get("inverse") if isinstance(spec, dict) else None
            if inv not in self._relations or self._relations[inv].get("inverse") != rel:
                add("inverse_asymmetry", f"relation {rel!r} has inconsistent inverse {inv!r}")

        # Experiment ids must be unique across the whole network.
        seen_exp: dict[str, str] = {}
        for c in self._concepts.values():
            for e in c.experiments:
                if e["id"] in seen_exp:
                    add("duplicate_experiment_id",
                        f"experiment id {e['id']} appears in {seen_exp[e['id']]!r} and {c.name!r}")
                else:
                    seen_exp[e["id"]] = c.name

        # Edges: valid shape, existing targets, defined relations, and reverse edges present.
        for fp, edges in self._links.items():
            if not isinstance(edges, set):
                add("malformed_edges", f"links of {fp} must be a set")
                continue
            for edge in edges:
                if not (isinstance(edge, tuple) and len(edge) == 2
                        and all(isinstance(x, str) for x in edge)):
                    add("malformed_edge", f"malformed edge in {fp}: {edge!r}")
                    continue
                other, rel = edge
                if other not in self._concepts:
                    add("unknown_target", f"edge {fp}→{other} points to unknown concept")
                    continue
                if other == fp:
                    add("self_link", f"self-link on {fp}")
                if rel not in self._relations:
                    add("undefined_relation", f"edge {fp}→{other} uses undefined relation {rel!r}")
                    continue
                inv = self._relations[rel]["inverse"]
                reverse_rels = {r for o, r in self._links.get(other, set()) if o == fp}
                if inv not in reverse_rels:
                    add("missing_reverse_edge",
                        f"missing reverse edge {other}→{fp} with relation '{inv}' "
                        f"(expected from {fp}→{other}:{rel})")
        return issues

    # ----- Serialization -----
    def serialize(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "concepts": {fp: c.to_dict() for fp, c in self._concepts.items()},
            "links": {
                fp: sorted([list(edge) for edge in self._links.get(fp, set())])
                for fp in self._concepts
            },
            "relations": {r: dict(spec) for r, spec in self._relations.items()},
        }

    @classmethod
    def from_dict(cls, data: Any) -> "KnowledgeNetwork":
        """
        Restore a network entirely or raise ValueError.
        No partially restored network is ever returned.
        """
        if not isinstance(data, dict):
            raise ValueError("serialized data must be a dict")
        if set(data) != _TOP_KEYS:
            raise ValueError(f"top-level keys must be exactly {sorted(_TOP_KEYS)}")
        version = data["schema_version"]
        # type() check rejects bool, since True == 1 in Python.
        if type(version) is not int or version != SCHEMA_VERSION:
            raise ValueError(f"unsupported schema_version: {version!r}")

        concepts_data = data["concepts"]
        links_data = data["links"]
        relations_data = data["relations"]
        if not all(isinstance(x, dict) for x in (concepts_data, links_data, relations_data)):
            raise ValueError("concepts, links and relations must be dicts")

        net = cls()

        # Relations first, so later edge checks can refer to them.
        for rel, spec in relations_data.items():
            _check_ident(rel, "relation name")
            if not isinstance(spec, dict) or set(spec) != {"inverse"}:
                raise ValueError(f"relation {rel!r} must have exactly an 'inverse' field")
            _check_ident(spec["inverse"], "inverse relation name")
            net._relations[rel] = {"inverse": spec["inverse"]}

        seen_exp_ids: set[str] = set()
        for fp, cd in concepts_data.items():
            if not isinstance(fp, str) or not _FP.fullmatch(fp):
                raise ValueError(f"malformed fingerprint key: {fp!r}")
            if not isinstance(cd, dict) or set(cd) != _CONCEPT_KEYS:
                raise ValueError(f"concept {fp} must have exactly fields {sorted(_CONCEPT_KEYS)}")
            name = _check_name(cd["name"])
            kind = _check_ident(cd["kind"], "concept kind")
            if make_fingerprint(name) != fp or cd["fingerprint"] != fp:
                raise ValueError(f"fingerprint mismatch for {name!r}")
            if cd["aliases"] != []:
                raise ValueError(f"aliases of {name!r} are not supported in schema version {SCHEMA_VERSION}")
            exps = cd["experiments"]
            if not isinstance(exps, list):
                raise ValueError(f"experiments of {name!r} must be a list")

            c = Concept(name, kind)
            for raw in exps:
                e = _normalize_experiment(raw, name)
                if e["id"] in seen_exp_ids:
                    raise ValueError(f"duplicate experiment id {e['id']} in the network")
                seen_exp_ids.add(e["id"])
                c._restore_experiment(e)
            net._concepts[fp] = c
            net._links[fp] = set()

        # Every concept needs exactly one links entry, and no extra entries are allowed.
        # Run after the concept loop, so fingerprint keys are already validated.
        concept_keys = set(net._concepts)
        link_keys = set(links_data)
        if concept_keys != link_keys:
            missing = sorted(concept_keys - link_keys)
            extra = sorted(link_keys - concept_keys)
            raise ValueError(
                f"links/concepts mismatch: missing links={missing}, unknown links={extra}"
            )

        for fp, edges in links_data.items():
            if fp not in net._concepts:
                raise ValueError(f"links reference unknown fingerprint {fp!r}")
            if not isinstance(edges, list):
                raise ValueError(f"links of {fp} must be a list")
            seen_edges: set[tuple[str, str]] = set()
            for edge in edges:
                if not isinstance(edge, list) or len(edge) != 2:
                    raise ValueError("each edge must be [target_fingerprint, relation]")
                other, rel = edge
                if not isinstance(other, str) or not isinstance(rel, str):
                    raise ValueError("edge endpoints and relation must be strings")
                if other not in net._concepts:
                    raise ValueError(f"edge {fp}→{other} points to unknown concept")
                if other == fp:
                    raise ValueError("self-links are not allowed")
                if rel not in net._relations:
                    raise ValueError(f"edge uses undefined relation {rel!r}")
                key = (other, rel)
                # Reject duplicates explicitly instead of letting the set silently drop them.
                if key in seen_edges:
                    raise ValueError(f"duplicate edge {fp}→{other} ({rel}) in serialized data")
                seen_edges.add(key)
                net._links[fp].add(key)

        issues = net.verify_consistency()
        if issues:
            raise ValueError("inconsistent knowledge: " + "; ".join(i["message"] for i in issues))
        return net

    def __len__(self) -> int:
        return len(self._concepts)

    def __repr__(self) -> str:
        return (f"KnowledgeNetwork(concepts={len(self._concepts)}, "
                f"directed_edges={sum(len(v) for v in self._links.values())})")


# ============ TESTS ============

def _expect(exc, fn):
    # Assert that calling fn raises the given exception type.
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"expected {exc.__name__}")


def test_fingerprint_determinism():
    assert make_fingerprint("Combustion") == make_fingerprint("combustion ")
    assert make_fingerprint("Combustion") != make_fingerprint("Electricity")
    assert make_fingerprint("ＡＢＣ") == make_fingerprint("abc")


def test_path_and_relations():
    net = KnowledgeNetwork()
    for n in ["Wheat", "Milling", "Flour", "Dough", "Bread", "Agriculture", "Water"]:
        net.add_concept(n)
    net.link("Wheat", "Milling", "goes_to", inverse="comes_from")
    net.link("Milling", "Flour", "produces", inverse="produced_by")
    net.link("Flour", "Dough", "produces", inverse="produced_by")
    net.link("Dough", "Bread", "produces", inverse="produced_by")
    net.link("Wheat", "Agriculture", "field", inverse="contains")
    net.link("Wheat", "Water", "needs", inverse="needed_by")
    assert net.get_path("Wheat", "Bread") == ["Wheat", "Milling", "Flour", "Dough", "Bread"]
    related = {r["name"] for r in net.get_related("Wheat")}
    assert "Milling" in related and "Agriculture" in related and "Water" in related


def test_directional_links():
    net = KnowledgeNetwork()
    net.add_concept("Milling")
    net.add_concept("Flour")
    net.link("Milling", "Flour", "produces", inverse="produced_by")
    milling = net.neighbors("Milling")
    flour = net.neighbors("Flour")
    assert any(n["name"] == "Flour" and n["relation"] == "produces" for n in milling)
    assert any(n["name"] == "Milling" and n["relation"] == "produced_by" for n in flour)
    assert not any(n["name"] == "Milling" and n["relation"] == "produces" for n in flour)


def test_status_is_derived_from_all_experiments():
    net = KnowledgeNetwork()
    c = net.add_concept("Combustion")
    assert c.status == ConceptStatus.HYPOTHESIS
    c.add_experiment({"oxygen": "present"}, "fire", verified=True, source="lab-1")
    assert c.status == ConceptStatus.VERIFIED
    c.add_experiment({"oxygen": "absent"}, "no fire", refuted=True, source="lab-2")
    assert c.status == ConceptStatus.CONTESTED
    assert c.experiments[0]["conditions"] == {"oxygen": "present"}
    assert c.experiments[1]["conditions"] == {"oxygen": "absent"}


def test_status_refuted_only():
    c = KnowledgeNetwork().add_concept("X")
    c.add_experiment({}, "bad", refuted=True)
    assert c.status == ConceptStatus.REFUTED


def test_experiment_rejects_both_flags():
    c = KnowledgeNetwork().add_concept("X")
    _expect(ValueError, lambda: c.add_experiment({}, "?", verified=True, refuted=True))


def test_experiment_provenance_recorded():
    c = KnowledgeNetwork().add_concept("Combustion")
    e = c.add_experiment({"temp": "high"}, "fire", verified=True,
                         source="lab-1", method="thermocouple", uncertainty="±2C")
    assert e["source"] == "lab-1" and e["method"] == "thermocouple"
    assert e["uncertainty"] == "±2C" and e["outcome"] == "verified"


def test_experiment_input_types():
    c = KnowledgeNetwork().add_concept("X")
    _expect(ValueError, lambda: c.add_experiment("bad", "r"))
    _expect(ValueError, lambda: c.add_experiment({1: "x"}, "r"))
    _expect(ValueError, lambda: c.add_experiment({}, "r", verified="yes"))
    _expect(ValueError, lambda: c.add_experiment({}, "r", source=5))


def test_unsupported_values_rejected():
    c = KnowledgeNetwork().add_concept("X")
    _expect(ValueError, lambda: c.add_experiment({"a": {1, 2}}, "r"))
    _expect(ValueError, lambda: c.add_experiment({}, object()))
    _expect(ValueError, lambda: c.add_experiment({}, float("nan")))
    _expect(ValueError, lambda: c.add_experiment({"a": {"b": {"c": {1: 2}}}}, "r"))


def test_nested_values_normalized():
    c = KnowledgeNetwork().add_concept("X")
    e = c.add_experiment({"range": (1, 2)}, {"ok": [1, None, True, 2.5]})
    assert e["conditions"]["range"] == [1, 2]
    assert e["result"] == {"ok": [1, None, True, 2.5]}


def test_timestamp_requires_timezone_and_is_utc():
    c = KnowledgeNetwork().add_concept("X")
    e = c.add_experiment({}, 1)
    assert datetime.fromisoformat(e["timestamp"]).utcoffset().total_seconds() == 0
    net = KnowledgeNetwork.from_dict(_with_experiment_timestamp("2026-12-01T10:00:00+03:00"))
    ts = net.concepts[make_fingerprint("X")].experiments[0]["timestamp"]
    assert ts == "2026-12-01T07:00:00+00:00"
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(_with_experiment_timestamp("2026-12-01")))
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(_with_experiment_timestamp("2026-12-01T10:00:00")))


def _with_experiment_timestamp(ts: str) -> dict:
    # Helper: a serialized network with one experiment whose timestamp is replaced by ts.
    net = KnowledgeNetwork()
    net.add_concept("X")
    net.add_experiment("X", {}, 1)
    data = net.serialize()
    data["concepts"][make_fingerprint("X")]["experiments"][0]["timestamp"] = ts
    return data


def test_experiment_ids_and_timestamps():
    c = KnowledgeNetwork().add_concept("X")
    e1 = c.add_experiment({}, 1)
    e2 = c.add_experiment({}, 2)
    assert e1["id"] != e2["id"]


def test_nested_mutation_isolated():
    c = KnowledgeNetwork().add_concept("X")
    cond = {"temp": {"c": 1}}
    res = {"v": [1]}
    c.add_experiment(cond, res, verified=True)
    # Mutating the inputs after the call must not change the stored record.
    cond["temp"]["c"] = 99
    res["v"].append(2)
    assert c.experiments[0]["conditions"]["temp"]["c"] == 1
    assert c.experiments[0]["result"]["v"] == [1]
    # Mutating a returned copy must not change the stored record either.
    returned = c.experiments[0]
    returned["result"]["v"].append(3)
    assert c.experiments[0]["result"]["v"] == [1]
    c.experiments.append({"fake": True})
    assert len(c.experiments) == 1


def test_global_experiment_id_uniqueness():
    data = _base_data()
    exp = copy.deepcopy(data["concepts"][make_fingerprint("A")]["experiments"])
    data["concepts"][make_fingerprint("B")]["experiments"].append(copy.deepcopy(exp[0]))
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_read_only_views():
    net = KnowledgeNetwork()
    net.add_concept("A")
    def set_concepts():
        net.concepts["x"] = None
    def set_relations():
        net.relations["x"] = {}
    _expect(TypeError, set_concepts)
    _expect(TypeError, set_relations)
    c = net.concepts[make_fingerprint("A")]
    _expect(AttributeError, lambda: setattr(c, "name", "Z"))
    _expect(AttributeError, lambda: setattr(c, "kind", "law"))


def test_fingerprint_collision_refused():
    net = KnowledgeNetwork()
    net.add_concept("Combustion")
    fp = make_fingerprint("Combustion")
    # Simulate a collision by putting a different concept under the same fingerprint.
    net._concepts[fp] = Concept("Electricity")
    _expect(ValueError, lambda: net.add_concept("Combustion"))


def test_link_is_atomic_on_failure():
    net = KnowledgeNetwork()
    net.link("A", "B", "parent", inverse="child", autocreate=True)
    before = net.serialize()
    _expect(ValueError, lambda: net.link("C", "D", "parent", inverse="kin", autocreate=True))
    _expect(ValueError, lambda: net.link("E", "F", "owns", inverse="child", autocreate=True))
    # A failed link must leave the network unchanged.
    assert net.serialize() == before


def test_conflicting_inverse_rejected():
    net = KnowledgeNetwork()
    net.link("A", "B", "parent", inverse="child", autocreate=True)
    assert net.relations["parent"]["inverse"] == "child"
    _expect(ValueError, lambda: net.link("C", "D", "parent", inverse="kin", autocreate=True))
    _expect(ValueError, lambda: net.link("E", "F", "owns", inverse="child", autocreate=True))


def test_directed_and_undirected():
    net = KnowledgeNetwork()
    net.link("A", "B", "adjacent_to", autocreate=True)
    assert net.relations["adjacent_to"]["inverse"] == "adjacent_to"
    assert not net.is_directed("adjacent_to")
    net.link("X", "Y", "causes", inverse="caused_by", directed=True, autocreate=True)
    assert net.is_directed("causes")
    _expect(ValueError, lambda: net.link("P", "Q", "same_as", inverse="same_as",
                                         directed=True, autocreate=True))
    _expect(ValueError, lambda: net.link("R", "S", "near", inverse="near2",
                                         directed=False, autocreate=True))


def test_self_link_rejected():
    net = KnowledgeNetwork()
    net.add_concept("A")
    _expect(ValueError, lambda: net.link("A", " a ", autocreate=False))


def test_invalid_inputs():
    net = KnowledgeNetwork()
    _expect(ValueError, lambda: net.add_concept("   "))
    _expect(ValueError, lambda: net.add_concept(123))
    _expect(ValueError, lambda: net.add_concept("K", kind="Bad Kind"))
    _expect(ValueError, lambda: net.link("A", "B", "Bad Relation", autocreate=True))
    net.add_concept("A"); net.add_concept("B")
    _expect(ValueError, lambda: net.discover_combinations(["A", "B"], size=1))
    _expect(ValueError, lambda: net.discover_combinations(["A", "B"], size=True))
    _expect(ValueError, lambda: net.discover_combinations(["A", "B"], size=2, max_depth=0))
    _expect(ValueError, lambda: net.discover_combinations(["A", "B"], size=2, limit=0))
    _expect(ValueError, lambda: net.discover_combinations(["A", "B"], size=2, limit=-3))
    _expect(ValueError, lambda: net.discover_combinations("AB", size=2))


def test_discover_unknown_concepts():
    net = KnowledgeNetwork()
    net.add_concept("A")
    _expect(KeyError, lambda: net.discover_combinations(["A", "Ghost"], size=2))
    combos = net.discover_combinations(["A", "Ghost"], size=2, allow_unknown=True)
    assert len(combos) == 1


def test_discover_dedupes_duplicates():
    net = KnowledgeNetwork()
    net.add_concept("X"); net.add_concept("Y")
    combos = net.discover_combinations(["X", "x ", " X", "Y"], size=2)
    assert len(combos) == 1
    assert sorted(combos[0]["combination"]) == ["X", "Y"]


def test_kind_conflict_refused():
    net = KnowledgeNetwork()
    net.add_concept("Combustion", kind="principle")
    _expect(ValueError, lambda: net.add_concept("Combustion", kind="concept"))
    assert net.add_concept("Combustion").kind == "principle"
    net.set_concept_kind("Combustion", "law")
    assert net.concepts[make_fingerprint("Combustion")].kind == "law"
    _expect(KeyError, lambda: net.set_concept_kind("Ghost", "law"))


def test_discover_combinations_novelty():
    net = KnowledgeNetwork()
    for n in ["A", "B", "C", "D", "X", "Y", "Z"]:
        net.add_concept(n)
    net.link("A", "B")
    net.link("B", "C")
    assert len(net.discover_combinations(["A", "B", "C"], size=3)) == 0
    combos = net.discover_combinations(["X", "Y", "Z"], size=3)
    assert len(combos) == 1 and combos[0]["status"] == "new_hypothesis"
    assert len(net.discover_combinations(["A", "B", "D"], size=3)) == 0


def test_discover_limit():
    net = KnowledgeNetwork()
    names = [f"N{i}" for i in range(10)]
    assert len(net.discover_combinations(names, size=3, limit=5, allow_unknown=True)) == 5


def test_serialize_roundtrip():
    net = KnowledgeNetwork()
    net.add_concept("Wheat")
    net.add_concept("Bread")
    net.link("Wheat", "Bread", "yields", inverse="from")
    net.add_experiment("Bread", {"flour": "present"}, "loaf", verified=True, source="kitchen")
    net2 = KnowledgeNetwork.from_dict(net.serialize())
    assert set(net2.concepts) == set(net.concepts)
    assert net2.concepts[make_fingerprint("Bread")].status == ConceptStatus.VERIFIED
    assert net2.verify_consistency() == []
    assert net2.get_path("Wheat", "Bread") == ["Wheat", "Bread"]


def test_verify_consistency_structured():
    net = KnowledgeNetwork()
    net.add_concept("A"); net.add_concept("B")
    net.link("A", "B", "parent", inverse="child")
    assert net.verify_consistency() == []
    # Remove one reverse edge by hand to simulate corruption.
    net._links[make_fingerprint("B")] = set()
    issues = net.verify_consistency()
    assert any(i["code"] == "missing_reverse_edge" for i in issues)
    assert all(set(i) == {"code", "message"} for i in issues)


def test_verify_consistency_orphan_and_missing_entries():
    net = KnowledgeNetwork()
    net.add_concept("A")
    net._links["0" * 16] = set()
    assert any(i["code"] == "orphan_links_entry" for i in net.verify_consistency())
    net2 = KnowledgeNetwork()
    net2.add_concept("A")
    del net2._links[make_fingerprint("A")]
    assert any(i["code"] == "missing_links_entry" for i in net2.verify_consistency())


def test_aliases_not_stored_for_spelling_variants():
    net = KnowledgeNetwork()
    net.add_concept("Combustion")
    net.add_concept("combustion ")
    assert net.concepts[make_fingerprint("Combustion")].aliases == set()
    assert net.concepts[make_fingerprint("Combustion")].name == "Combustion"


def test_aliases_rejected_in_schema_v1():
    data = _base_data()
    data["concepts"][make_fingerprint("A")]["aliases"] = ["Other"]
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_typo_raises_by_default():
    net = KnowledgeNetwork()
    net.add_concept("Flour")
    _expect(KeyError, lambda: net.link("Millin", "Flour", "produces", inverse="produced_by"))
    assert make_fingerprint("Millin") not in net.concepts


def _base_data():
    # Helper: a small valid serialized network used by the from_dict tests.
    net = KnowledgeNetwork()
    net.add_concept("A"); net.add_concept("B")
    net.link("A", "B", "parent", inverse="child")
    net.add_experiment("A", {"k": 1}, "r", verified=True)
    net.add_experiment("B", {"k": 2}, "s", refuted=True)
    return net.serialize()


def test_from_dict_rejects_fingerprint_mismatch():
    data = _base_data()
    data["concepts"]["0" * 16] = data["concepts"].pop(make_fingerprint("B"))
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_from_dict_rejects_unknown_edge_target():
    data = _base_data()
    data["links"][make_fingerprint("A")] = [[make_fingerprint("Ghost"), "parent"]]
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_from_dict_rejects_missing_links_entry():
    data = _base_data()

    del data["links"][make_fingerprint("A")]

    _expect(
        ValueError,
        lambda: KnowledgeNetwork.from_dict(data)
    )


def test_from_dict_rejects_orphan_links_entry():
    data = _base_data()

    data["links"]["0" * 16] = []

    _expect(
        ValueError,
        lambda: KnowledgeNetwork.from_dict(data)
    )


def test_empty_links_entries_roundtrip():
    net = KnowledgeNetwork()
    net.add_concept("Lonely")
    net2 = KnowledgeNetwork.from_dict(net.serialize())
    assert make_fingerprint("Lonely") in net2.concepts


def test_from_dict_rejects_duplicate_edges():
    data = _base_data()
    fa, fb = make_fingerprint("A"), make_fingerprint("B")
    data["links"][fa] = [[fb, "parent"], [fb, "parent"]]
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_from_dict_rejects_malformed_experiment():
    data = _base_data()
    data["concepts"][make_fingerprint("B")]["experiments"] = [{"outcome": "maybe"}]
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_from_dict_rejects_schema_problems():
    data = _base_data()
    del data["schema_version"]
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))
    data = _base_data(); data["schema_version"] = 2
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))
    data = _base_data(); data["extra"] = {}
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_from_dict_rejects_bad_fingerprint_key():
    data = _base_data()
    data["concepts"]["XYZ"] = data["concepts"].pop(make_fingerprint("A"))
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_from_dict_rejects_verified_outcome_mismatch():
    data = _base_data()
    exp = data["concepts"][make_fingerprint("B")]["experiments"][0]
    exp["outcome"] = "verified"
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_from_dict_rejects_undefined_relation_and_bad_inverse():
    data = _base_data()
    data["links"][make_fingerprint("A")] = [[make_fingerprint("B"), "ghost"]]
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))
    data = _base_data()
    data["relations"]["parent"] = {"inverse": "nothing"}
    _expect(ValueError, lambda: KnowledgeNetwork.from_dict(data))


def test_concept_identity_protected():
    net = KnowledgeNetwork()
    c = net.add_concept("Combustion")

    original_name = c.name
    original_fp = c.fingerprint

    # Direct writes, including to the mangled private names, must be blocked.
    _expect(AttributeError, lambda: setattr(c, "name", "Electricity"))
    _expect(AttributeError, lambda: setattr(c, "kind", "law"))
    _expect(AttributeError, lambda: setattr(c, "_Concept__name", "Electricity"))
    _expect(AttributeError, lambda: setattr(c, "_Concept__fingerprint", "0" * 16))

    assert c.name == original_name
    assert c.fingerprint == original_fp
    assert net.verify_consistency() == []


def test_concept_kind_changes_only_through_network():
    net = KnowledgeNetwork()
    c = net.add_concept("Combustion")

    net.set_concept_kind("Combustion", "law")

    assert c.kind == "law"
    assert net.verify_consistency() == []


def test_experiments_remain_mutable_through_api():
    net = KnowledgeNetwork()
    c = net.add_concept("Combustion")

    c.add_experiment({}, "fire", verified=True)

    assert c.status == ConceptStatus.VERIFIED
    assert len(c.experiments) == 1


def run_tests() -> str:
    tests = [
        test_fingerprint_determinism,
        test_path_and_relations,
        test_directional_links,
        test_status_is_derived_from_all_experiments,
        test_status_refuted_only,
        test_experiment_rejects_both_flags,
        test_experiment_provenance_recorded,
        test_experiment_input_types,
        test_unsupported_values_rejected,
        test_nested_values_normalized,
        test_timestamp_requires_timezone_and_is_utc,
        test_experiment_ids_and_timestamps,
        test_nested_mutation_isolated,
        test_global_experiment_id_uniqueness,
        test_read_only_views,
        test_concept_identity_protected,
        test_concept_kind_changes_only_through_network,
        test_experiments_remain_mutable_through_api,
        test_fingerprint_collision_refused,
        test_link_is_atomic_on_failure,
        test_conflicting_inverse_rejected,
        test_directed_and_undirected,
        test_self_link_rejected,
        test_invalid_inputs,
        test_discover_unknown_concepts,
        test_discover_dedupes_duplicates,
        test_kind_conflict_refused,
        test_discover_combinations_novelty,
        test_discover_limit,
        test_serialize_roundtrip,
        test_verify_consistency_structured,
        test_verify_consistency_orphan_and_missing_entries,
        test_aliases_not_stored_for_spelling_variants,
        test_aliases_rejected_in_schema_v1,
        test_typo_raises_by_default,
        test_from_dict_rejects_fingerprint_mismatch,
        test_from_dict_rejects_unknown_edge_target,
        test_from_dict_rejects_missing_links_entry,
        test_from_dict_rejects_orphan_links_entry,
        test_empty_links_entries_roundtrip,
        test_from_dict_rejects_duplicate_edges,
        test_from_dict_rejects_malformed_experiment,
        test_from_dict_rejects_schema_problems,
        test_from_dict_rejects_bad_fingerprint_key,
        test_from_dict_rejects_verified_outcome_mismatch,
        test_from_dict_rejects_undefined_relation_and_bad_inverse,
    ]
    for t in tests:
        t()
    return f"All {len(tests)} fingerprint tests passed"


if __name__ == "__main__":
    print(run_tests())