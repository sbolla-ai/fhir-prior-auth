"""Governed FHIR access: SMART scopes, single-patient context, and a tamper-evident audit log.

Every read the agent makes goes through GovernedFhir. It enforces, on our side (defense in depth, even if
the EHR also enforces):
  * SMART App Launch scopes, v2 (`patient/Observation.rs`, granular `?category=...`) and v1 (`.read`, `.*`)
  * patient context: the agent can only read the patient it was launched for
  * an audit record for every request, allowed or denied, with no clinical content in it
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[2]


class AccessDenied(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- SMART scopes
@dataclass(frozen=True)
class Scope:
    context: str          # patient | user | system
    resource: str         # FHIR type or *
    perms: frozenset      # subset of c r u d s
    params: tuple         # granular constraints, e.g. (("category", "...|laboratory"),)


_V2 = re.compile(r"^(patient|user|system)/([A-Za-z*]+)\.([cruds]+)(?:\?(.+))?$")
_V1 = re.compile(r"^(patient|user|system)/([A-Za-z*]+)\.(read|write|\*)$")


def parse_scopes(scope_string: str) -> list[Scope]:
    """Parse SMART scopes. v1 suffixes map to v2 per the spec: .read -> rs, .write -> cud, .* -> cruds.
    Non-resource scopes (openid, launch, fhirUser...) are ignored here."""
    out = []
    for s in scope_string.split():
        if m := _V2.match(s):
            params = tuple(sorted(urllib.parse.parse_qsl(m.group(4) or "")))
            out.append(Scope(m.group(1), m.group(2), frozenset(m.group(3)), params))
        elif m := _V1.match(s):
            perms = {"read": "rs", "write": "cud", "*": "cruds"}[m.group(3)]
            out.append(Scope(m.group(1), m.group(2), frozenset(perms), ()))
    return out


def allows(scopes: list[Scope], resource: str, perm: str, category: str | None = None) -> bool:
    """True if any scope grants `perm` on `resource`. A granular scope (?category=...) only matches
    requests for that category, so a labs-only token can't read vital signs or notes."""
    for s in scopes:
        if s.context != "patient" or s.resource not in (resource, "*") or perm not in s.perms:
            continue
        wanted = dict(s.params).get("category")
        if wanted is None or (category is not None and wanted.split("|")[-1] == category):
            return True
    return False


def granted_categories(scopes: list[Scope], resource: str) -> list[str]:
    """Categories a granular scope allows for this resource type (e.g. ['laboratory'])."""
    cats = [dict(s.params).get("category") for s in scopes
            if s.context == "patient" and s.resource in (resource, "*") and "s" in s.perms and dict(s.params).get("category")]
    return sorted({c.split("|")[-1] for c in cats})


# ---------------------------------------------------------------- audit
class AuditLog:
    GENESIS = "0" * 64

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        lines = self.path.read_text().splitlines() if self.path.exists() else []
        self.last = json.loads(lines[-1])["hash"] if lines else self.GENESIS

    @staticmethod
    def _digest(prev: str, body: dict) -> str:
        return hashlib.sha256((prev + json.dumps(body, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()

    def record(self, **event) -> None:
        if {"hash", "prev_hash"} & event.keys():
            raise ValueError("reserved audit field")
        with self.lock:
            body = {"ts": round(time.time(), 3), **event}
            entry = {**body, "prev_hash": self.last, "hash": self._digest(self.last, body)}
            with self.path.open("a") as f:
                f.write(json.dumps(entry, sort_keys=True) + "\n")
            self.last = entry["hash"]

    def verify(self) -> tuple[bool, int | None]:
        prev = self.GENESIS
        for i, line in enumerate(self.path.read_text().splitlines() if self.path.exists() else []):
            e = json.loads(line)
            body = {k: v for k, v in e.items() if k not in ("hash", "prev_hash")}
            if e["prev_hash"] != prev or e["hash"] != self._digest(prev, body):
                return False, i
            prev = e["hash"]
        return True, None


def pseudonym(patient_id: str) -> str:
    """Audit logs identify the patient by a one-way hash, never by ID or name."""
    return hashlib.sha256(f"epa:{patient_id}".encode()).hexdigest()[:12]


# ---------------------------------------------------------------- stores
class FhirStore(Protocol):
    def search(self, resource_type: str, params: dict) -> list[dict]: ...


class LocalStore:
    """Serves synthetic bundles from data/patients/. Supports the few search params the agent uses."""

    def __init__(self, folder: Path = ROOT / "data" / "patients"):
        self.resources: list[dict] = []
        for p in sorted(Path(folder).glob("*.json")):
            self.resources += [e["resource"] for e in json.loads(p.read_text())["entry"]]

    def search(self, resource_type: str, params: dict) -> list[dict]:
        pid = params.get("patient")
        out = []
        for r in self.resources:
            if r["resourceType"] != resource_type:
                continue
            if resource_type == "Patient":
                if r["id"] == params.get("_id"):
                    out.append(r)
                continue
            ref = (r.get("subject") or r.get("patient") or {}).get("reference", "")
            if ref != f"Patient/{pid}":
                continue
            if "category" in params and not any(c.get("code") == params["category"] for cat in r.get("category", []) for c in cat.get("coding", [])):
                continue
            out.append(r)
        return out


class HttpFhirStore:
    """Plain FHIR REST client with paging. Works with the open SMART sandbox (https://r4.smarthealthit.org)
    or, with a bearer token from a SMART launch, a protected EHR endpoint."""

    def __init__(self, base_url: str, token: str | None = None, timeout: float = 20, max_pages: int = 10):
        self.base, self.token, self.timeout, self.max_pages = base_url.rstrip("/"), token, timeout, max_pages

    def _get(self, url: str) -> dict:
        headers = {"Accept": "application/fhir+json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=self.timeout) as resp:
            return json.loads(resp.read())

    def search(self, resource_type: str, params: dict) -> list[dict]:
        url = f"{self.base}/{resource_type}?{urllib.parse.urlencode(params)}"
        out, seen_ids, seen_urls = [], set(), set()
        for _ in range(self.max_pages):
            seen_urls.add(url)
            bundle = self._get(url)
            for e in bundle.get("entry", []):
                r = e.get("resource", {})
                if r.get("resourceType") == resource_type and r.get("id") not in seen_ids:  # servers can repeat entries across pages
                    seen_ids.add(r.get("id"))
                    out.append(r)
            nxt = next((l["url"] for l in bundle.get("link", []) if l.get("relation") == "next"), None)
            if not nxt or nxt in seen_urls:  # stop on a missing or looping 'next' link
                break
            url = nxt
        return out


# ---------------------------------------------------------------- governed access
class GovernedFhir:
    def __init__(self, store: FhirStore, scopes: str, patient_id: str, audit: AuditLog, actor: str = "agent:dtr-filler"):
        self.store, self.scopes, self.patient_id, self.audit, self.actor = store, parse_scopes(scopes), patient_id, audit, actor

    def search(self, resource_type: str, patient: str | None = None, category: str | None = None) -> list[dict]:
        outcome, count = "ok", 0
        try:
            if patient is not None and patient != self.patient_id:
                raise AccessDenied("wrong_patient", "Access is limited to the patient in launch context")
            if not allows(self.scopes, resource_type, "s", category):
                raise AccessDenied("scope", f"Token scopes do not allow searching {resource_type}" + (f" ({category})" if category else ""))
            params = {"_id": self.patient_id} if resource_type == "Patient" else {"patient": self.patient_id}
            if category:
                params["category"] = category
            results = self.store.search(resource_type, params)
            # Never trust the server blindly: drop anything not about the context patient.
            results = [r for r in results if resource_type == "Patient" or
                       (r.get("subject") or r.get("patient") or {}).get("reference") == f"Patient/{self.patient_id}"]
            count = len(results)
            return results
        except AccessDenied as e:
            outcome = f"denied:{e.code}"
            raise
        finally:
            self.audit.record(event="fhir_search", actor=self.actor, patient=pseudonym(self.patient_id),
                              resource_type=resource_type, category=category, outcome=outcome, count=count)
