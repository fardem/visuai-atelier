"""Daily comparison of what the services offer with the models and prices of this version.

It takes over changed prices of kie.ai and BeatAPI and reports everything else, new models only for reAPI.
"""

import hashlib
import json
import logging
import re
import threading
from collections.abc import Callable, Collection, Mapping
from datetime import datetime, timedelta
from typing import Any

from . import __version__
from .beatapi import prices as beatapi_prices
from .beatapi import settings as beatapi_settings
from .clock import Clock
from .connections import CONNECTORS
from .db import Database
from .kie import settings as kie_settings
from .kie.price_check import Difference, expected_rows, gone_models
from .kie.prices import base_name
from .models import get_adapter, services_with
from .models.catalog import all_models
from .reapi.mcp import McpToolError
from .services import SERVICES, AccountError, without_key

RETRY_AFTER = timedelta(hours=1)  # after a failed try
RESULTS_SETTING = "service_check"  # service → last result; every page reads it, so the baselines are kept apart
BASELINE_SETTING = "service_check.baseline"  # and the service, e.g. ".reapi"
SCHEMA_NOISE = frozenset({"title", "default", "examples", "format"})
# Some schemas state a limit only in the description, e.g. "720p, 1080p, or 4k".
NUMBER = re.compile(r"\d+(?:[.:,]\d+)*(?:[kp]\b)?")
logger = logging.getLogger("visuai_atelier")

# ["new", id], ["gone", id], ["schema", id, field, hash or ""], ["added", id, optional field, hash],
# ["taken", row, credits in prices.py, credits taken over], ["price", row, credits in use, credits listed or None]
# or ["unlisted", row]
Finding = list[Any]
Answer = tuple[list[Finding], dict[str, Any]]  # with the settings to store


def built_in_ids(service: str = "reapi") -> set[str]:
    """The id at the service of every model and channel that this version can send."""
    models = [model for model in all_models() if service in services_with(model.family, model.variant)]
    return {adapter.model_id(model.variant, channel)
            for model in models for adapter in [get_adapter(model.family, service)] for channel in adapter.channels}


def _rules(part: Any) -> Any:
    """`part` of a schema without wording and order: they change no request."""
    if isinstance(part, dict):
        rules = {name: _rules(value) for name, value in part.items()
                 if name not in SCHEMA_NOISE | {"description", "properties"}}
        if numbers := NUMBER.findall(str(part.get("description", "")).lower()):
            rules["description"] = sorted(set(numbers))
        if "properties" in part:  # its names are fields, also one called "format"
            rules["properties"] = {name: _rules(value) for name, value in part["properties"].items()}
        return rules
    if isinstance(part, list):
        return sorted(map(_rules, part), key=lambda rules: json.dumps(rules, sort_keys=True))
    return part


def field_states(schema: Mapping[str, Any]) -> dict[str, str]:
    """Field → hash of its rules; `additionalProperties` holds only whether other fields are refused.

    Another way to hash makes every stored baseline differ: change BASELINE_SETTING with it.
    """
    required = schema.get("required") or ()
    rules = {name: [_rules(rule), name in required] for name, rule in schema["properties"].items()}
    rules["additionalProperties"] = schema.get("additionalProperties") is not False
    return {name: hashlib.sha256(json.dumps(rule, sort_keys=True).encode()).hexdigest()[:12]
            for name, rule in rules.items()}


def _require_half(found: int, known: int, what: str) -> None:
    """A list with other names or cut short is no news about each entry."""
    if found * 2 < known:
        raise AccountError(f"only {found} of {known} known {what} in the answer")


def _model_findings(db: Database, service: str, listed: Collection[str], schema_of: Callable[[str], Mapping[str, Any]],
                    stopped: Callable[[], bool], report_new: bool = True) -> Answer:
    """The listed ids and their schemas compared with the first answers, which are stored."""
    setting = f"{BASELINE_SETTING}.{service}"
    baseline = db.get_setting(setting, {})
    built_in, listed = built_in_ids(service), set(listed)
    _require_half(len(built_in & listed), len(built_in), "models")
    findings = []
    if report_new:
        known = baseline.setdefault("models", sorted(listed))
        findings = [["new", name] for name in sorted(listed - built_in - set(known))]
    findings += [["gone", name] for name in sorted(built_in - listed)]
    schemas = baseline.setdefault("schemas", {})
    unreadable = 0
    for name in sorted(built_in & listed):
        if stopped():
            break
        try:
            schema = schema_of(name)
            now = field_states(schema)
        except McpToolError:  # one model without a schema does not hide the news about the others
            logger.warning("service check of %s: no readable schema for %s", service, name)
            unreadable += 1
            continue
        before = schemas.setdefault(name, now)
        optional = now.keys() - before.keys() - set(schema.get("required") or ())
        findings += [["added" if field in optional else "schema", name, field, now.get(field, "")]
                     for field in sorted(before.keys() | now.keys()) if before.get(field) != now.get(field)]
    _require_half(len(built_in & listed) - unreadable, len(built_in), "schemas")
    return findings, {setting: baseline}


def reapi_findings(db: Database, account: Any, stopped: Callable[[], bool]) -> Answer:
    listed = {model["id"] for model in account.list_models() if model["endpoint"] in ("images", "videos")}
    return _model_findings(db, "reapi", listed, account.get_model_schema, stopped)


def _price_findings(differences: list[Difference], known: int, setting: str, gone: Collection[str] = ()) -> Answer:
    """`known`: number of prices in prices.py. The prices to take over replace the ones stored under `setting`.

    The rows of the models in `gone` are left out.
    """
    missing = sum(difference.theirs is None for difference in differences)  # a pattern can match several rows
    _require_half(max(known - missing, 0), known, "prices")
    findings = [["unlisted", found.name] if not found.listed
                else ["taken", found.name, found.ours, found.theirs] if found.taken_over
                else ["price", found.name, found.used, found.theirs]
                for found in differences if found.model not in gone]
    return findings, {setting: {found.key: found.used for found in differences if found.used != found.ours}}


def kie_findings(db: Database, account: Any, stopped: Callable[[], bool]) -> Answer:
    """kie.ai has no list of models: one without a row in its price list counts as gone."""
    found = account.price_differences()
    gone = gone_models(found)
    findings, prices = _price_findings(found, len(expected_rows()), kie_settings.KEY_PRICES, gone)
    return [["gone", name] for name in sorted(built_in_ids("kie")) if base_name(name) in gone] + findings, prices


def beatapi_findings(db: Database, account: Any, stopped: Callable[[], bool]) -> Answer:
    schemas = account.model_schemas()
    findings, baseline = _model_findings(db, "beatapi", schemas, schemas.__getitem__, stopped, report_new=False)
    found = account.price_differences()
    gone = {finding[1] for finding in findings if finding[0] == "gone"}
    more, prices = _price_findings(found, len(beatapi_prices.LISTED), beatapi_settings.KEY_PRICES, gone)
    return findings + more, baseline | prices


FINDINGS = {"reapi": reapi_findings, "kie": kie_findings, "beatapi": beatapi_findings}


def _per_tokens(service: str, row: str) -> bool:
    """Whether the row of the price list names a price per million tokens."""
    if service == "beatapi":
        return row in {f"{model}-{kind}" for model, kinds in beatapi_prices.RATES.items() for kind in kinds}
    return service == "kie" and row.casefold().startswith("gpt-image-2-6-")


def _unread(result: Mapping[str, Any]) -> list[Finding]:
    read = set(map(tuple, result.get("read", [])))
    return [finding for finding in result.get("findings", []) if tuple(finding) not in read]


class ServiceCheck:
    def __init__(self, db: Database, clock: Clock, accounts: Mapping[str, Any], usable: Callable[[], list[str]]) -> None:
        """`usable` names the services that are switched on and have a key."""
        self.db = db
        self.clock = clock
        self.accounts = accounts
        self._usable = usable
        self._lock = threading.Lock()  # held while a result is changed, not during the requests
        self._stopping = threading.Event()
        self._thread = threading.Lock()  # held from the start of a thread to its end
        self._waiting: set[str] = set()  # services that the thread still has to ask

    def _results(self) -> dict[str, dict[str, Any]]:
        return self.db.get_setting(RESULTS_SETTING, {})

    def _due(self, result: Mapping[str, Any] | None) -> bool:
        """Once a day (UTC), an hour after a failed try, and once for each new version."""
        if result is None or result["version"] != __version__:
            return True
        now, tried_at = self.clock(), datetime.fromisoformat(result["tried_at"])
        return now - tried_at >= RETRY_AFTER if result["error"] else now.date() > tried_at.date()

    def due(self) -> list[str]:
        results = self._results()
        services = [service for service in FINDINGS if self._due(results.get(service))]
        usable = self._usable() if services else []
        return [service for service in services if service in usable and self.accounts.get(service) is not None]

    def start_due(self) -> None:
        """Do the checks that are due in a thread of their own, so that the page that asks for it does not wait."""
        due = self.due()
        if not due or self._stopping.is_set() or not self._thread.acquire(blocking=False):
            return
        self._waiting = set(due)
        threading.Thread(target=self._run_and_release, name="service-check", daemon=True).start()

    def _run_and_release(self) -> None:
        try:
            self.run_due()
        except Exception:
            logger.exception("service check failed")
        finally:
            self._waiting = set()
            self._thread.release()

    def run_due(self) -> None:
        for service in self.due():
            if self._stopping.is_set():
                return
            self.run(service)
            self._waiting.discard(service)

    def run(self, service: str) -> None:
        """Ask the service and store the result; a failed try leaves the last result as it is."""
        account = self.accounts.get(service)
        if account is None:
            return  # its key was removed while another service was asked
        api_key = CONNECTORS[service].load(self.db).api_key
        findings, values, error, unexpected = [], {}, None, None
        try:
            findings, values = FINDINGS[service](self.db, account, self._stopping.is_set)
        except AccountError as exc:
            error = without_key(str(exc), api_key)
        except Exception as exc:
            error, unexpected = "unexpected answer", exc
        if self._stopping.is_set():
            return  # shutdown closes the accounts; the check is still due at the next start
        now = self.clock().isoformat()
        with self._lock:
            results = self._results()
            last = results.get(service, {"findings": [], "read": [], "checked_at": None})
            result = last | {"version": __version__, "tried_at": now, "error": error}
            if error is None:
                result |= {"checked_at": now, "findings": findings,
                           "read": [finding for finding in last["read"] if finding in findings]}
            self.db.set_settings(values | {RESULTS_SETTING: results | {service: result}})
        if error is not None:
            logger.warning("service check of %s failed: %s", service, error, exc_info=unexpected)
        elif added := [finding for finding in findings if finding not in last["findings"]]:
            logger.info("service check of %s: %s", service, added)

    def view(self, service: str) -> dict[str, Any]:
        """What the settings show: the last try, the last result, the findings that nobody marked as read and, read or
        not, the models that are gone."""
        result = self._results().get(service, {"tried_at": None, "error": None, "checked_at": None})
        found: dict[str, list[Finding]] = {}
        for kind, *finding in _unread(result):
            found.setdefault(kind, []).append(finding)
        micros = SERVICES[service].micros

        def fields(kind: str) -> dict[str, list[str]]:
            """Names of the fields → the models with exactly these fields."""
            by_model: dict[str, list[str]] = {}
            for model, field, _ in found.get(kind, []):
                by_model.setdefault(model, []).append(field)
            by_fields: dict[str, list[str]] = {}
            for model, names in by_model.items():
                by_fields.setdefault(", ".join(names), []).append(model)
            return by_fields

        def prices(kind: str) -> list[tuple[str, int, int | None, bool]]:
            """Name, old and new price, and whether they are per million tokens."""
            return [(row, micros(ours), micros(theirs), _per_tokens(service, row))
                    for row, ours, theirs in found.get(kind, [])]

        return {
            "tried_at": result["tried_at"],
            "error": result["error"],
            "checked_at": result["checked_at"],
            "running": service in self._waiting,
            "unread": bool(found),
            "new": [finding[0] for finding in found.get("new", [])],
            "gone": [finding[0] for finding in found.get("gone", [])],
            "fields": fields("schema"),
            "added": fields("added"),
            "taken": prices("taken"),
            "prices": prices("price"),
            "unlisted": [finding[0] for finding in found.get("unlisted", [])],
            "not_offered": [name for kind, name, *_ in result.get("findings", []) if kind == "gone"],
        }

    def warning(self, service: str, model: str) -> str:
        """Why jobs of the model id may fail: "gone", "changed" (until marked as read) or ""."""
        result = self._results().get(service, {})
        if ["gone", model] in result.get("findings", []):
            return "gone"
        return "changed" if any(finding[:2] == ["schema", model] for finding in _unread(result)) else ""

    def mark_read(self, service: str, checked_at: str) -> None:
        """Hide the findings of the result of `checked_at`; nothing if a newer one is stored."""
        with self._lock:
            results = self._results()
            result = results.get(service)
            if result and result["checked_at"] == checked_at:
                self.db.set_setting(RESULTS_SETTING, results | {service: result | {"read": result["findings"]}})

    def unread(self) -> bool:
        """Whether a usable service has findings that nobody marked as read."""
        waiting = {service for service, result in self._results().items() if _unread(result)}
        return bool(waiting) and not waiting.isdisjoint(self._usable())

    def stop(self) -> None:
        """A run in progress ends after its current request and stores nothing."""
        self._stopping.set()
