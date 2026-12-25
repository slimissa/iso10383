"""MICRegistry - read-only access to an iso10383 snapshot."""

from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any, Iterable


def _load_bundled() -> dict[str, Any]:
    """Parse the bundled snapshot.

    Reads through the importlib.resources Traversable and never turns it
    into a filesystem path, so it also works from a zipapp or a frozen
    install, where the data file is not a file on disk.
    """
    resource = files("iso10383").joinpath("data").joinpath("iso10383.json")
    return json.loads(resource.read_text(encoding="utf-8"))


def _load_bundled_succession() -> dict[str, Any]:
    """Parse the bundled succession companion, iso10383-succession.json."""
    resource = files("iso10383").joinpath("data").joinpath("iso10383-succession.json")
    return json.loads(resource.read_text(encoding="utf-8"))


_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso_day(date: str | datetime.date) -> str:
    """A "YYYY-MM-DD" string or a date as "YYYY-MM-DD"; ValueError otherwise."""
    if isinstance(date, datetime.datetime):
        return date.date().isoformat()
    if isinstance(date, datetime.date):
        return date.isoformat()
    if isinstance(date, str) and _DAY.fullmatch(date):
        datetime.date.fromisoformat(date)  # raises ValueError for 2026-02-30
        return date
    raise ValueError(f"date must be YYYY-MM-DD or a datetime.date, not {date!r}")


@dataclass(frozen=True)
class Succession:
    """One edge of iso10383-succession.json (ADR 0018), old -> new.

    `note` is SWIFT's note, verbatim, from the MIC `stated_by`. An edge
    says SWIFT states that `new` replaced `old`; it does not say `new` is
    valid on any date (use `valid_on`).
    """
    old: str
    new: str
    kind: str
    stated_by: str
    note: str
    source_snapshot: str

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Succession":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__})


@dataclass(frozen=True)
class MIC:
    mic: str
    mic_type: str
    status: str
    operating_mic: str
    market_name: str | None = None
    legal_entity_name: str | None = None
    lei: str | None = None
    market_category: str | None = None
    acronym: str | None = None
    country_code: str | None = None
    city: str | None = None
    website: str | None = None
    creation_date: str | None = None
    last_update_date: str | None = None
    last_validation_date: str | None = None
    expiration_date: str | None = None
    note: str | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MIC":
        return cls(**{k: d.get(k) for k in cls.__dataclass_fields__})

    def as_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


class MICRegistry:
    """Load iso10383.json and answer MIC queries.

    Passing no source loads the bundled snapshot. Passing a path reads
    that file. Passing a parsed dict is also accepted. `succession` does
    the same for iso10383-succession.json; it is read on the first
    `successors` or `predecessors` call, from the bundled copy by default.
    """

    def __init__(self, source: str | Path | dict | None = None,
                 succession: str | Path | dict | None = None):
        if source is None:
            data = _load_bundled()
        elif isinstance(source, dict):
            data = source
        else:
            data = json.loads(Path(source).read_text(encoding="utf-8"))

        self._meta: dict[str, Any] = data["meta"]
        self._mics: list[dict[str, Any]] = data["mics"]
        self._by_mic: dict[str, dict[str, Any]] = {
            m["mic"]: m for m in self._mics
        }
        self._succession_source = succession
        self._edges: list[dict[str, Any]] | None = None

    # --- metadata ---

    @property
    def version(self) -> str:
        return self._meta["version"]

    @property
    def updated(self) -> str:
        return self._meta["updated"]

    @property
    def source_snapshot(self) -> str:
        return self._meta["source_snapshot"]

    @property
    def source_generated(self) -> str | None:
        """SWIFT's own publication time, the XML's `generated` attribute as
        published (no timezone), or None when the snapshot does not carry
        meta.source_generated (schema 1.1.0; the refresh writes it).
        `source_snapshot` is the fetch date."""
        return self._meta.get("source_generated")

    @property
    def source_hash(self) -> str:
        return self._meta["source_hash"]

    @property
    def counts(self) -> dict[str, int]:
        return dict(self._meta["counts"])

    @property
    def broken_chains(self) -> list[dict[str, Any]]:
        return list(self._meta.get("broken_chains", []))

    # --- queries ---

    def __len__(self) -> int:
        return len(self._mics)

    def all(self) -> list[MIC]:
        return [MIC.from_dict(m) for m in self._mics]

    def by_mic(self, mic: str) -> MIC | None:
        m = self._by_mic.get(mic.upper())
        return MIC.from_dict(m) if m else None

    def segments(self, mic: str) -> list[MIC]:
        """Direct children of an operating MIC.

        A grandchild whose parent is another segment is not listed
        here. Walk with `operating_mic` for multi-level chains.
        """
        u = mic.upper()
        return [MIC.from_dict(m) for m in self._mics
                if m["mic_type"] == "SEGMENT" and m["operating_mic"] == u]

    def operating_mic(self, mic: str) -> str | None:
        m = self._by_mic.get(mic.upper())
        return m["operating_mic"] if m else None

    def expired(self, since: str | None = None) -> list[MIC]:
        """Expired entries, sorted by (expiration_date, mic) ascending.

        An entry with no expiration_date sorts first. Pass no `since`
        for every expired entry.
        """
        rows = [m for m in self._mics if m["status"] == "EXPIRED"]
        if since:
            rows = [m for m in rows
                    if (m.get("expiration_date") or "") >= since]
        rows.sort(key=lambda m: (m.get("expiration_date") or "", m["mic"]))
        return [MIC.from_dict(m) for m in rows]

    def by_country(self, code: str) -> list[MIC]:
        u = code.upper()
        return [MIC.from_dict(m) for m in self._mics
                if m.get("country_code") == u]

    def by_acronym(self, acronym: str) -> list[MIC]:
        """Every MIC whose `acronym` equals `acronym`, sorted by MIC.

        Exact, not a substring (see `search`); case-insensitive, and
        surrounding whitespace is ignored on both sides, so a value SWIFT
        publishes with a leading space still matches. Several MICs can
        share an acronym (SIX names 14). Empty for no match.
        """
        key = acronym.strip().upper()
        if not key:
            return []
        hits = [m for m in self._mics if (m.get("acronym") or "").strip().upper() == key]
        return [MIC.from_dict(m) for m in sorted(hits, key=lambda m: m["mic"])]

    def by_status(self, status: str) -> list[MIC]:
        u = status.upper()
        return [MIC.from_dict(m) for m in self._mics if m["status"] == u]

    def by_mic_type(self, mic_type: str) -> list[MIC]:
        u = mic_type.upper()
        return [MIC.from_dict(m) for m in self._mics if m["mic_type"] == u]

    def by_category(self, category: str) -> list[MIC]:
        u = category.upper()
        return [MIC.from_dict(m) for m in self._mics
                if m.get("market_category") == u]

    def search(self, query: str) -> list[MIC]:
        q = query.lower()
        return [MIC.from_dict(m) for m in self._mics
                if q in (m.get("market_name") or "").lower()
                or q in (m.get("acronym") or "").lower()]

    def _succession_edges(self) -> list[dict[str, Any]]:
        if self._edges is None:
            src = self._succession_source
            if src is None:
                doc = _load_bundled_succession()
            elif isinstance(src, dict):
                doc = src
            else:
                doc = json.loads(Path(src).read_text(encoding="utf-8"))
            self._edges = list(doc["edges"])
        return self._edges

    def successors(self, mic: str) -> list[Succession]:
        """The succession edges whose `old` is this MIC, in file order.

        One step only: SWIFT's XNYF -> ICUS -> IFUS is
        successors("XNYF") -> ICUS, then successors("ICUS") -> IFUS.
        Empty for a MIC with no edge, or one not in the registry.
        """
        u = mic.upper()
        return [Succession.from_dict(e) for e in self._succession_edges() if e["old"] == u]

    def predecessors(self, mic: str) -> list[Succession]:
        """The succession edges whose `new` is this MIC, in file order."""
        u = mic.upper()
        return [Succession.from_dict(e) for e in self._succession_edges() if e["new"] == u]

    def valid_on(self, mic: str, date: str | datetime.date) -> bool | None:
        """Whether the MIC is valid on `date` in the loaded snapshot (ADR 0017).

        Valid on D means creation_date <= D < expiration_date, a half-open
        interval; a null expiration_date is open-ended. `date` is a
        "YYYY-MM-DD" string or a datetime.date (a datetime is read as its
        date). None means the MIC is not in the registry. A malformed date
        raises ValueError. The answer is the snapshot's (`source_snapshot`):
        a date after it is what the snapshot schedules, and a later
        snapshot can change it.
        """
        day = _iso_day(date)
        m = self._by_mic.get(mic.upper())
        if m is None:
            return None
        end = m.get("expiration_date")
        return m["creation_date"] <= day and (end is None or day < end)

    def validate(self, mics: Iterable[str]) -> tuple[bool, list[str]]:
        missing = [m for m in mics if m.upper() not in self._by_mic]
        return (not missing, missing)
