"""Presets (named settings) and snippets (pieces of text for the prompt) of the Generate page."""

import json
import sqlite3
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .clock import Clock
from .config import Settings
from .db import Database
from .errors import UserError
from .models import get_adapter, services_with
from .models.catalog import CatalogModel, channels_at, model_by_key
from .models.video import FRAMES
from .project_use import project_in_use, renamed_to
from .projects import list_projects
from .prompt_text import MAX_TEXT_CHARS, clean_text
from .services import SERVICES

KINDS = ("image", "video")
MAX_NAME_CHARS = 60
MAX_VALUE_CHARS = 60  # more than any value of a model has
KEEP_DELETED = timedelta(days=1)  # how long "Undo" can bring an entry back
OUTPUT_VALUES = {"image": ("aspect", "tier", "count"), "video": ("inputs", "aspect", "tier", "duration")}


class EntryError(UserError):
    """A refused request; `reason` is name, name_taken, text, model, changed, gone or form (not what the page sends)."""

    def __init__(self, reason: str, key: str, **params: object) -> None:
        super().__init__(f"preset or snippet refused: {reason}", key, **params)
        self.reason = reason


def gone() -> EntryError:
    return EntryError("gone", "error.entry_gone")


def not_from_the_page() -> EntryError:
    return EntryError("form", "error.form_incomplete")


@dataclass(frozen=True)
class Entry:
    id: int
    version: int
    name: str
    project: str  # empty: all projects
    orphan: bool  # its project no longer exists


@dataclass(frozen=True)
class Preset(Entry):
    kind: str
    service: str  # empty: as in Settings
    before: str
    after: str
    values: dict[str, str]  # as in the form; an empty channel is the first one


@dataclass(frozen=True)
class Snippet(Entry):
    text: str
    kind = ""  # one list for images and clips


def find_model(key: str, kind: str) -> CatalogModel | None:
    try:
        return model_by_key(key, kind)
    except UserError:
        return None


def _checked_name(name: str) -> str:
    name = " ".join(name.split())
    if not 1 <= len(name) <= MAX_NAME_CHARS:
        raise EntryError("name", "error.entry_name", max=MAX_NAME_CHARS)
    return name


def _checked_text(text: str) -> str:
    text = clean_text(text)
    if len(text) > MAX_TEXT_CHARS:
        raise EntryError("text", "error.text_too_long", max=MAX_TEXT_CHARS)
    return text


def _values_of(model: CatalogModel, kind: str, values: Mapping[str, Any]) -> dict[str, str]:
    """What a preset keeps of the form: the output values and the settings that the model has at one of its services."""
    adapters = [get_adapter(model.family, service) for service in services_with(model.family, model.variant)]
    offered = [adapter.capabilities(model.variant, channel) for adapter in adapters for channel in adapter.channels]
    settings = [setting.name for caps in offered for setting in caps.settings]
    kept = {name: values[name] for name in ("channel", *OUTPUT_VALUES[kind], *settings) if name in values}
    if any(not isinstance(value, str) or len(value) > MAX_VALUE_CHARS for value in kept.values()):
        raise not_from_the_page()
    if kind == "video" and not any(caps.aspect_possible(kept.get("inputs", FRAMES)) for caps in offered):
        kept.pop("aspect", None)
    channel = kept.pop("channel", "")
    return {"model": model.key, "channel": "" if channel in [adapter.channels[0] for adapter in adapters] else channel,
            **{name: value for name, value in kept.items() if value}}


class _Store:
    """The entries of one table; every list keeps its own order and names."""

    table: str
    kind_sql: str  # what tells the lists of the table apart
    empty: dict[str, Any]  # every field of an entry, with the value of one that is not given

    def __init__(self, settings: Settings, db: Database, clock: Clock) -> None:
        self.settings = settings
        self.db = db
        self.clock = clock

    def checked_kind(self, kind: object) -> str:
        raise NotImplementedError

    def _entry(self, row: sqlite3.Row, projects: Collection[str]) -> Any:
        raise NotImplementedError

    def _columns(self, kind: str, fields: dict[str, Any], stored: Any | None) -> dict[str, Any]:
        """The columns besides name and project."""
        raise NotImplementedError

    @contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        """A transaction that locks before it reads, so that no other request changes what it has checked."""
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn

    def _rows(self, conn: sqlite3.Connection, kind: str) -> list[sqlite3.Row]:
        return conn.execute(f"SELECT * FROM {self.table} WHERE {self.kind_sql} = ? AND deleted_at IS NULL "
                            "ORDER BY position, id", (kind,)).fetchall()

    def _row(self, conn: sqlite3.Connection, entry_id: int, deleted: bool = False) -> sqlite3.Row:
        row = conn.execute(f"SELECT * FROM {self.table} WHERE id = ?", (entry_id,)).fetchone()
        if row is None or (row["deleted_at"] is not None and not deleted):
            raise gone()
        return row

    def _projects(self, rows: Sequence[sqlite3.Row]) -> set[str]:
        """The existing projects; not read from the share if no row belongs to one."""
        return set(list_projects(self.settings)) if any(row["project"] for row in rows) else set()

    def kind_of(self, entry_id: int) -> str:
        """The list of an entry, also of a deleted one; empty if there is none."""
        with self.db.connect() as conn:
            row = conn.execute(f"SELECT {self.kind_sql} FROM {self.table} WHERE id = ?", (entry_id,)).fetchone()
        return row[0] if row else ""

    def listed(self, project: str, kind: str = "") -> list[Any]:
        """The entries of the project, those for all projects and those whose project no longer exists."""
        with self.db.connect() as conn:
            rows = self._rows(conn, kind)
        projects = self._projects(rows)
        return [self._entry(row, projects) for row in rows
                if row["project"] == project or row["project"] not in projects]

    def get(self, entry_id: int) -> Any:
        with self.db.connect() as conn:
            row = self._row(conn, entry_id)
        return self._entry(row, self._projects([row]))

    def _checked(self, kind: str, fields: Mapping[str, Any], projects: Collection[str],
                 stored: Any | None = None) -> dict[str, Any]:
        """The columns of `fields`; what they leave out is taken from the stored entry."""
        if any(name not in self.empty or type(value) is not type(self.empty[name]) for name, value in fields.items()):
            raise not_from_the_page()
        fields = ({name: getattr(stored, name) for name in self.empty} if stored else self.empty) | fields
        project = fields["project"]
        if project not in ("", stored.project if stored else "", *projects):
            project = renamed_to(self.settings, self.db, project)  # the page is older than the rename
            if project is None:
                raise not_from_the_page()
        return {"name": _checked_name(fields["name"]), "project": project,
                **self._columns(kind, fields, stored)}

    def _refuse_taken(self, conn: sqlite3.Connection, kind: str, name: str, project: str, projects: Collection[str],
                      entry_id: int = 0) -> None:
        """A name stands once among the entries that one project shows together."""
        for row in self._rows(conn, kind):
            # not in projects: for all projects, or without one; both kinds are listed in every project
            together = row["project"] == project or row["project"] not in projects or project not in projects
            if together and row["id"] != entry_id and row["name"].casefold() == name.casefold():
                if row["project"] in ("", project):
                    raise EntryError("name_taken", "error.entry_name_taken", name=row["name"])
                raise EntryError("name_taken", "error.entry_name_taken_in", name=row["name"], project=row["project"])

    @project_in_use()
    def create(self, kind: str, fields: Mapping[str, Any]) -> Any:
        kind = self.checked_kind(kind)
        projects = set(list_projects(self.settings))
        columns = self._checked(kind, fields, projects)
        with self._writing() as conn:
            self._refuse_taken(conn, kind, columns["name"], columns["project"], projects)
            # deleted entries count too: "Undo" brings them back to their place
            columns["position"] = conn.execute(f"SELECT COALESCE(MAX(position), 0) + 1 FROM {self.table}").fetchone()[0]
            names, marks = ", ".join(columns), ", ".join("?" * len(columns))
            entry_id = conn.execute(f"INSERT INTO {self.table} ({names}) VALUES ({marks})",
                                    tuple(columns.values())).lastrowid
            return self._entry(self._row(conn, entry_id), projects)

    @project_in_use()
    def update(self, entry_id: int, version: int | None, fields: Mapping[str, Any]) -> Any:
        """Refused if the entry no longer has this version; None overwrites it all the same."""
        projects = set(list_projects(self.settings))
        with self._writing() as conn:
            stored = self._entry(self._row(conn, entry_id), projects)
            if version not in (None, stored.version):
                raise EntryError("changed", "error.entry_changed")
            columns = self._checked(stored.kind, fields, projects, stored)
            # Two entries can come to share a name when a project folder disappears; the rest stays editable.
            if (columns["name"].casefold(), columns["project"]) != (stored.name.casefold(), stored.project):
                self._refuse_taken(conn, stored.kind, columns["name"], columns["project"], projects, entry_id)
            assignments = ", ".join(f"{name} = ?" for name in columns)
            conn.execute(f"UPDATE {self.table} SET {assignments}, version = version + 1 WHERE id = ?",
                         (*columns.values(), entry_id))
            return self._entry(self._row(conn, entry_id), projects)

    def delete(self, entry_id: int) -> None:
        with self._writing() as conn:
            self._row(conn, entry_id)
            conn.execute(f"UPDATE {self.table} SET deleted_at = ? WHERE id = ?", (self.clock().isoformat(), entry_id))

    def restore(self, entry_id: int) -> Any:
        projects = set(list_projects(self.settings))
        with self._writing() as conn:
            row = self._row(conn, entry_id, deleted=True)
            entry = self._entry(row, projects)
            if row["deleted_at"] is not None:
                self._refuse_taken(conn, entry.kind, entry.name, entry.project, projects)
                conn.execute(f"UPDATE {self.table} SET deleted_at = NULL WHERE id = ?", (entry_id,))
            return entry

    def sort(self, kind: str, ids: Sequence[int]) -> None:
        """The given entries swap their positions; the others keep theirs, deleted ids are skipped."""
        kind = self.checked_kind(kind)
        with self._writing() as conn:
            positions = {row["id"]: row["position"] for row in self._rows(conn, kind)}
            given = [entry_id for entry_id in dict.fromkeys(ids) if entry_id in positions]
            places = sorted(positions[entry_id] for entry_id in given)
            conn.executemany(f"UPDATE {self.table} SET position = ? WHERE id = ?", zip(places, given, strict=True))


class Presets(_Store):
    table = "presets"
    kind_sql = "kind"
    empty = {"name": "", "project": "", "service": "", "before": "", "after": "", "values": {}}

    def checked_kind(self, kind: object) -> str:
        if kind not in KINDS:
            raise not_from_the_page()
        return kind

    def _entry(self, row: sqlite3.Row, projects: Collection[str]) -> Preset:
        return Preset(id=row["id"], version=row["version"], name=row["name"], project=row["project"],
                      orphan=row["project"] not in ("", *projects), kind=row["kind"], service=row["service"],
                      before=row["prompt_before"], after=row["prompt_after"], values=json.loads(row["values_json"]))

    def _columns(self, kind: str, fields: dict[str, Any], stored: Preset | None) -> dict[str, Any]:
        values, service = fields["values"], fields["service"]
        if service not in ("", *SERVICES):
            raise not_from_the_page()
        model = find_model(values.get("model", ""), kind)
        if model is not None:
            values = _values_of(model, kind, values)
        elif stored is not None and values.get("model") == stored.values["model"]:
            values = stored.values  # no longer in the catalog: name, texts and project can still change
        else:
            raise EntryError("model", "error.model")
        if model is not None and service and values["channel"] not in channels_at(model, service):
            values = values | {"channel": ""}
        return {"kind": kind, "service": service, "values_json": json.dumps(values, ensure_ascii=False),
                "prompt_before": _checked_text(fields["before"]), "prompt_after": _checked_text(fields["after"])}


class Snippets(_Store):
    table = "snippets"
    kind_sql = "''"
    empty = {"name": "", "project": "", "text": ""}

    def checked_kind(self, kind: object) -> str:
        return Snippet.kind

    def _entry(self, row: sqlite3.Row, projects: Collection[str]) -> Snippet:
        return Snippet(id=row["id"], version=row["version"], name=row["name"], project=row["project"],
                       orphan=row["project"] not in ("", *projects), text=row["text"])

    def _columns(self, kind: str, fields: dict[str, Any], stored: Snippet | None) -> dict[str, Any]:
        text = _checked_text(fields["text"])
        if not text:
            raise EntryError("text", "error.entry_text")
        return {"text": text}


def purge_deleted(db: Database, now: datetime) -> int:
    """Remove presets and snippets deleted more than KEEP_DELETED ago; return how many."""
    cutoff = (now - KEEP_DELETED).isoformat()
    with db.connect() as conn:
        return sum(conn.execute(f"DELETE FROM {store.table} WHERE deleted_at < ?", (cutoff,)).rowcount
                   for store in (Presets, Snippets))
