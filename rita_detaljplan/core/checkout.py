"""Checka ut och checka in en plan som ligger i PostGIS.

Att rita direkt mot en databas över nätet blir segt: kartan ritas om och reglerna läser om planens ytor efter varje
ändring, och varje läsning kostar en nätverksfördröjning. Därför arbetar man mot en tillfällig lokal kopia:

* **Checka ut** låser planen i databasen (en rad i planens metadatatabell), kopierar alla tabeller till en lokal
  GeoPackage och pekar om planens lager i projektet dit. Ritandet går sedan lika snabbt som mot en fil.
* **Checka in** skriver tillbaka hela planen i databasen i en enda transaktion (allt eller inget, och bara om låset
  fortfarande är ditt), släpper låset, pekar tillbaka lagren mot databasen och tar bort den lokala kopian.
* **Kasta utcheckningen** släpper låset och tar bort kopian utan att skriva något till databasen.

Så länge planen är utcheckad kan ingen annan checka ut den, och en plan som öppnas direkt från databasen är
skrivskyddad: allt som ändras utan utcheckning skulle annars skrivas över vid nästa incheckning.

Låset är en rad ``checkout`` i ``dp_meta`` med JSON (nyckel, vem, dator, sedan när). Den lokala kopian har samma nyckel
i sin egen ``dp_meta``, så en utcheckning som avbröts (kraschat QGIS, avstängd dator) kan tas upp igen.
"""
from __future__ import annotations

import gc
import getpass
import json
import platform
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from qgis.core import (NULL, QgsApplication, QgsDataProvider, QgsDataSourceUri, QgsFeature, QgsProject, QgsProviderRegistry,
                       QgsVectorLayer)
from qgis.PyQt.QtCore import QDate, QDateTime

from . import geopackage, model, progress, storage
from .project import DB_SCOPE, find_layer, find_plan_group, layer_in_group, saved_db_scope
from .protection import PROTECT_KEY, Protection
from .storage import PostgisError, PostgisStorage, do_block, literal, quote

SCOPE = DB_SCOPE
LOCK_KEY = "checkout"
LOCAL_KEYS = ("checkout_token", "checkout_connection", "checkout_schema", "checkout_plan", "checkout_since")
BATCH = 200  # rader per INSERT
_PLAN_FILTER_RE = re.compile(r'^"plan"\s*=\s*\'((?:[^\']|\'\')*)\'$')

DATABASE, LOCAL, FILE = "database", "local", "file"  # var planen ligger just nu
DB_PROVIDER = storage.PROVIDER  # dataleverantören för databasens lager (byts ut i tester)


def _is_db_layer(layer) -> bool:
    return layer.providerType() == DB_PROVIDER


class CheckoutError(RuntimeError):
    """Något gick fel vid utcheckning eller incheckning. Meddelandet är avsett för användaren."""


@dataclass(frozen=True)
class Lock:
    token: str
    user: str
    host: str
    since: str

    def describe(self) -> str:
        return f"{self.user} på {self.host} sedan {self.since.replace('T', ' ')}"

    def to_json(self) -> str:
        return json.dumps({"token": self.token, "user": self.user, "host": self.host, "since": self.since})

    @classmethod
    def from_json(cls, text: str) -> Optional["Lock"]:
        try:
            data = json.loads(text)
            return cls(str(data["token"]), str(data.get("user", "")), str(data.get("host", "")), str(data.get("since", "")))
        except (ValueError, KeyError, TypeError):
            return None


class LockedError(CheckoutError):
    """Planen är redan utcheckad av någon annan (eller av dig på en annan dator)."""

    def __init__(self, lock: Optional[Lock]):
        self.lock = lock
        who = lock.describe() if lock is not None else "någon annan"
        super().__init__(f"Planen är utcheckad av {who}. Bara en kan redigera planen åt gången.")


class ProtectedError(CheckoutError):
    """Planen är skrivskyddad och kan inte checkas ut förrän skrivskyddet bryts (se ``core.protection``)."""

    def __init__(self, protection: Optional[Protection]):
        self.protection = protection
        by = f" av {protection.describe()}" if protection is not None else ""
        super().__init__(f"Planen är skrivskyddad{by}. Bryt skrivskyddet i databashanteraren för att kunna redigera den.")


# -- låset i databasen -------------------------------------------------------------------------------
def _meta_table(schema: str) -> str:
    return f"{quote(schema)}.{quote(model.META_TABLE)}"


def _token_pattern(token: str) -> str:
    """LIKE-mönster som hittar låsraden med nyckeln. (Ingen JSON-cast: andra rader i ``dp_meta`` är inte JSON och
    databasen kan välja att läsa dem före filtret på nyckeln.)"""
    if not token.isalnum():
        raise ValueError("ogiltig låsnyckel")
    return literal(f'%"token": "{token}"%')


def read_lock(plan: PostgisStorage) -> Optional[Lock]:
    text = plan.read_meta().get(LOCK_KEY)
    return Lock.from_json(text) if text else None


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - saknas t.ex. i vissa tjänstemiljöer
        return "okänd"


def _host() -> str:
    return platform.node() or "okänd dator"


def new_lock() -> Lock:
    return Lock(uuid.uuid4().hex, _user(), _host(), datetime.now().isoformat(timespec="seconds"))


def is_own_lock(lock: Lock) -> bool:
    """Låset tillhör den här användaren på den här datorn (en tidigare utcheckning som kan tas upp igen)."""
    return lock.user == _user() and lock.host == _host()


def acquire_lock(plan: PostgisStorage) -> Lock:
    """Låser planen. Kastar ``LockedError`` om den redan är låst och ``ProtectedError`` om den är skrivskyddad. Låsningen
    är atomär: metadatatabellen (delad av alla planer i schemat) låses kort medan raden läggs in, och skrivskyddet
    kontrolleras i samma steg, så att ingen hinner skydda planen mitt i."""
    lock = new_lock()
    meta = _meta_table(plan.schema)
    plan_literal = literal(plan.plan_id)
    plan._sql(do_block(f"LOCK TABLE {meta} IN EXCLUSIVE MODE; "
                       f"IF NOT EXISTS (SELECT 1 FROM {meta} WHERE \"plan\" = {plan_literal} "
                       f"AND \"key\" IN ({literal(LOCK_KEY)}, {literal(PROTECT_KEY)})) THEN "
                       f"INSERT INTO {meta} (\"plan\", \"key\", \"value\") VALUES "
                       f"({plan_literal}, {literal(LOCK_KEY)}, {literal(lock.to_json())}); "
                       f"END IF;"))
    current = read_lock(plan)
    if current is None or current.token != lock.token:
        if current is None:  # inget lås fick plats: planen är skrivskyddad
            protection = read_protection(plan)
            if protection is not None:
                raise ProtectedError(protection)
        raise LockedError(current)
    return lock


def release_lock(plan: PostgisStorage, token: str) -> None:
    """Släpper låset om det fortfarande är ditt."""
    plan._sql(f"DELETE FROM {_meta_table(plan.schema)} WHERE \"plan\" = {literal(plan.plan_id)} "
              f"AND \"key\" = {literal(LOCK_KEY)} AND \"value\" LIKE {_token_pattern(token)}")


def break_lock(plan: PostgisStorage) -> None:
    """Tar bort låset oavsett vems det är. Den som hade planen utcheckad kan då inte längre checka in den."""
    plan._sql(f"DELETE FROM {_meta_table(plan.schema)} WHERE \"plan\" = {literal(plan.plan_id)} "
              f"AND \"key\" = {literal(LOCK_KEY)}")


# -- skrivskydd ---------------------------------------------------------------------------------------------
def read_protection(plan: PostgisStorage) -> Optional[Protection]:
    """Planens skrivskydd, eller None. En skyddsrad som inte går att tolka räknas ändå som ett skydd (hellre för mycket
    skydd än för lite)."""
    text = plan.read_meta().get(PROTECT_KEY)
    if text is None:
        return None
    return Protection.from_json(text) or Protection("okänd", "okänd dator", "")


def protect(plan: PostgisStorage, reason: str = "") -> Protection:
    """Skrivskyddar planen. Kastar ``CheckoutError`` om planen inte finns eller är utcheckad (checka in den eller bryt
    låset först). En plan som redan är skyddad lämnas som den är. Kontrollen av låset och införandet av skyddet görs i
    samma steg medan metadatatabellen är låst, så att ingen hinner checka ut planen mitt i."""
    if "epsg" not in plan.read_meta():
        raise CheckoutError(f"Planen {plan.plan_id} finns inte i schemat {plan.schema}.")
    protection = Protection(_user(), _host(), datetime.now().isoformat(timespec="seconds"), reason.strip())
    meta = _meta_table(plan.schema)
    plan_literal = literal(plan.plan_id)
    try:
        plan._sql(do_block(f"LOCK TABLE {meta} IN EXCLUSIVE MODE; "
                           f"IF EXISTS (SELECT 1 FROM {meta} WHERE \"plan\" = {plan_literal} AND \"key\" = {literal(LOCK_KEY)}) THEN "
                           f"RAISE EXCEPTION 'Planen är utcheckad och kan inte skrivskyddas. Checka in den eller bryt låset först.'; "
                           f"END IF; "
                           f"IF NOT EXISTS (SELECT 1 FROM {meta} WHERE \"plan\" = {plan_literal} AND \"key\" = {literal(PROTECT_KEY)}) "
                           f"THEN INSERT INTO {meta} (\"plan\", \"key\", \"value\") VALUES "
                           f"({plan_literal}, {literal(PROTECT_KEY)}, {literal(protection.to_json())}); END IF;"))
    except PostgisError as exc:
        raise CheckoutError(str(exc)) from exc
    return read_protection(plan) or protection


def unprotect(plan: PostgisStorage) -> None:
    """Bryter skrivskyddet. Planen kan sedan checkas ut och tas bort igen."""
    try:
        plan._sql(f"DELETE FROM {_meta_table(plan.schema)} WHERE \"plan\" = {literal(plan.plan_id)} "
                  f"AND \"key\" = {literal(PROTECT_KEY)}")
    except PostgisError as exc:
        raise CheckoutError(str(exc)) from exc


# -- var planen ligger ------------------------------------------------------------------------------------
def _read(project: QgsProject, key: str) -> str:
    return project.readEntry(SCOPE, key)[0]


def _write(project: QgsProject, key: str, value: str) -> None:
    project.writeEntry(SCOPE, key, value)


def remember_source(project: QgsProject, plan: PostgisStorage) -> None:
    _write(project, "connection", plan.connection_name)
    _write(project, "schema", plan.schema)
    _write(project, "plan", plan.plan_id)


def db_source(project: QgsProject) -> Optional[PostgisStorage]:
    """Planens plats i databasen: sparad i projektet, annars utläst ur lagrens adress (schema och filtret på
    ``plan``) och matchad mot QGIS anslutningar."""
    connection, schema, plan_id = _read(project, "connection"), _read(project, "schema"), _read(project, "plan")
    if connection and schema and plan_id:
        return PostgisStorage(connection, schema, plan_id)
    layer = find_layer(project, "detaljplan")
    return _layer_source(layer) if layer is not None and _is_db_layer(layer) else None


def _layer_source(layer) -> Optional[PostgisStorage]:
    uri = QgsDataSourceUri(layer.source())
    match = _PLAN_FILTER_RE.match((uri.sql() or "").strip())
    if match is None:
        return None
    plan_id = match.group(1).replace("''", "'")
    for name, known in storage.postgis_connections().items():
        other = QgsDataSourceUri(known.uri())
        if (other.host(), other.port(), other.database()) == (uri.host(), uri.port(), uri.database()):
            return PostgisStorage(name, uri.schema(), plan_id)
    return None


def group_source(project: QgsProject, group) -> Optional[storage.Storage]:
    """Var planen i en viss grupp hör hemma: databasen (också när den är utcheckad) eller filen. None om det inte går att
    avgöra. Projektets uppgifter om databasen gäller den aktiva planen, de andra planernas ligger på deras grupper."""
    layer = layer_in_group(group, "detaljplan")
    if layer is None:
        return None
    if group == find_plan_group(project):
        if state(project) != FILE:
            return db_source(project)
    else:
        saved = saved_db_scope(group)
        if saved.get("checkout_token") or _is_db_layer(layer):
            if saved.get("connection") and saved.get("schema") and saved.get("plan"):
                return PostgisStorage(saved["connection"], saved["schema"], saved["plan"])
            return _layer_source(layer) if _is_db_layer(layer) else None
    path = QgsProviderRegistry.instance().decodeUri("ogr", layer.source()).get("path")
    return storage.GeoPackageStorage(Path(path)) if path else None


def local_path(project: QgsProject) -> Optional[Path]:
    text = _read(project, "checkout_path")
    return Path(text) if text else None


def state(project: QgsProject) -> str:
    """``DATABASE`` (planen läses direkt från databasen), ``LOCAL`` (utcheckad) eller ``FILE`` (vanlig GeoPackage)."""
    layer = find_layer(project, "detaljplan")
    if layer is None:
        return FILE
    if _is_db_layer(layer):
        return DATABASE
    return LOCAL if local_path(project) is not None and _read(project, "checkout_token") else FILE


def checkouts_dir() -> Path:
    return Path(QgsApplication.qgisSettingsDirPath()) / "detaljplan_ngp" / "checkouts"


def copy_path(plan: PostgisStorage, lock: Lock, directory: Optional[Path] = None) -> Path:
    name = storage.file_name(f"{plan.connection_name}_{plan.schema}_{plan.plan_id}_{lock.token[:8]}")
    return (directory or checkouts_dir()) / f"{name}.gpkg"


# -- lager: peka om mellan databasen och den lokala kopian ------------------------------------------------------
def _switch(project: QgsProject, source_for, provider: str) -> None:
    """Pekar om alla planlager. Lagren behåller sina id, sin stil, sina formulär och relationer."""
    changed = []
    for number, layer_def in enumerate(model.LAYERS):
        progress.report("Byter plats på planens lager", number, len(model.LAYERS))
        layer = find_layer(project, layer_def.name)
        if layer is None:
            continue
        if layer.isEditable():
            raise CheckoutError("Avsluta redigeringen (spara eller kasta ändringarna) först.")
        layer.setDataSource(source_for(layer_def), layer.name(), provider, QgsDataProvider.ProviderOptions())
        changed.append(layer)
        if not layer.isValid():
            raise CheckoutError(f"Kunde inte öppna tabellen {layer_def.name} på den nya platsen.")
    for layer in changed:
        layer.triggerRepaint()


def _to_database(project: QgsProject, plan: PostgisStorage) -> None:
    epsg = plan.read_meta().get("epsg")
    _switch(project, lambda layer_def: plan.layer_uri(layer_def, int(epsg) if epsg else None), DB_PROVIDER)
    for layer_def in model.LAYERS:
        layer = find_layer(project, layer_def.name)
        if layer is not None:
            layer.setReadOnly(True)  # bara en utcheckad plan får ändras


def _to_copy(project: QgsProject, path: Path) -> None:
    _switch(project, lambda layer_def: f"{path.as_posix()}|layername={layer_def.name}", "ogr")
    for layer_def in model.LAYERS:
        layer = find_layer(project, layer_def.name)
        if layer is not None:
            layer.setReadOnly(False)


def enforce_read_only(project: QgsProject) -> None:
    """Se till att en plan som läses direkt från databasen är skrivskyddad (även projekt skapade av äldre versioner)."""
    if state(project) != DATABASE:
        return
    for layer_def in model.LAYERS:
        layer = find_layer(project, layer_def.name)
        if layer is not None and not layer.readOnly() and not layer.isEditable():
            layer.setReadOnly(True)


# -- kopiera data ----------------------------------------------------------------------------------------------------
def _copy_layer(source: QgsVectorLayer, target: QgsVectorLayer) -> int:
    fields = target.fields()
    positions = [(index, source.fields().indexOf(field.name())) for index, field in enumerate(fields)]
    features = []
    for old in source.getFeatures():
        new = QgsFeature(fields)
        new.setGeometry(old.geometry())
        for target_index, source_index in positions:
            if source_index >= 0:
                new.setAttribute(target_index, old.attribute(source_index))
        features.append(new)
    if features:
        ok, _ = target.dataProvider().addFeatures(features)
        if not ok:
            raise CheckoutError(f"Kunde inte skriva tabellen {target.name()} i den lokala kopian.")
    return len(features)


def copy_to_geopackage(plan: PostgisStorage, path: Path, extra: Optional[dict[str, str]] = None) -> Path:
    """Kopierar planens alla tabeller från databasen till en ny GeoPackage. Planens uppgifter följer med, utom det som
    hör till schemat, låset och skrivskyddet (en kopia är en ny plan som får ändras); ``extra`` läggs till (eller skriver
    över)."""
    meta = plan.read_meta()
    if "epsg" not in meta:
        raise CheckoutError(f"Planen {plan.plan_id} finns inte i schemat {plan.schema}.")
    kept = {k: v for k, v in meta.items() if k not in ("schema_version", "spec_version", "epsg", LOCK_KEY, PROTECT_KEY)}
    kept.update(extra or {})
    path.parent.mkdir(parents=True, exist_ok=True)
    geopackage.create_geopackage(path, int(meta["epsg"]), kept)
    local = storage.GeoPackageStorage(path)
    for number, layer_def in enumerate(model.LAYERS):
        progress.report(f"Hämtar {layer_def.alias} ur databasen", number, len(model.LAYERS))
        source = plan.make_layer(layer_def)
        if not source.isValid():
            raise CheckoutError(f"Kunde inte läsa tabellen {layer_def.name} i databasen.")
        target = local.make_layer(layer_def)
        _copy_layer(source, target)
        if target.featureCount() != source.featureCount():
            raise CheckoutError(f"Kopian av {layer_def.name} blev inte komplett.")
    return path


def download(plan: PostgisStorage, path: Path, lock: Lock) -> Path:
    """Kopierar planen till en lokal GeoPackage som utcheckningens arbetskopia (märkt med låset)."""
    return copy_to_geopackage(plan, path, {"checkout_token": lock.token, "checkout_connection": plan.connection_name,
                                           "checkout_schema": plan.schema, "checkout_plan": plan.plan_id,
                                           "checkout_since": lock.since})


def local_copies(plan: PostgisStorage, directory: Optional[Path] = None) -> list[tuple[Path, dict]]:
    """Lokala kopior på den här datorn som hör till planen, med sin metadata."""
    found = []
    folder = directory or checkouts_dir()
    for path in sorted(folder.glob("*.gpkg")) if folder.exists() else []:
        try:
            meta = geopackage.read_meta(path)
        except Exception:  # noqa: BLE001 - trasig fil
            continue
        if meta.get("checkout_connection") == plan.connection_name and meta.get("checkout_schema") == plan.schema \
                and meta.get("checkout_plan") == plan.plan_id:
            found.append((path, meta))
    return found


def resumable_copy(plan: PostgisStorage, directory: Optional[Path] = None) -> Optional[tuple[Path, Lock]]:
    """En avbruten utcheckning som går att fortsätta: lokal kopia vars lås fortfarande är ditt."""
    lock = read_lock(plan)
    if lock is None:
        return None
    for path, meta in local_copies(plan, directory):
        if meta.get("checkout_token") == lock.token:
            return path, lock
    return None


# -- checka ut ------------------------------------------------------------------------------------------------------------
def check_out(project: QgsProject, directory: Optional[Path] = None) -> Path:
    """Låser planen och gör en lokal kopia som planens lager pekar mot. Returnerar kopians sökväg."""
    if state(project) != DATABASE:
        raise CheckoutError("Planen ligger inte i en databas.")
    plan = db_source(project)
    if plan is None:
        raise CheckoutError("Hittar inte databasanslutningen för planen bland QGIS sparade anslutningar.")
    if any((find_layer(project, d.name) is not None and find_layer(project, d.name).isEditable()) for d in model.LAYERS):
        raise CheckoutError("Avsluta redigeringen (spara eller kasta ändringarna) först.")
    try:
        plan.require_current()  # före låset: en plan som inte går att checka in igen ska inte checkas ut
        lock = acquire_lock(plan)
    except PostgisError as exc:
        raise CheckoutError(str(exc)) from exc
    path = copy_path(plan, lock, directory)
    cancelled = False
    try:
        download(plan, path, lock)
        with progress.locked():
            _to_copy(project, path)
    except progress.Cancelled:
        cancelled = True  # städas nedan, när lagren har släppt filen (annars går den inte att ta bort på Windows)
    except Exception as exc:
        _cleanup_after_failed_checkout(project, plan, lock, path)
        if isinstance(exc, (CheckoutError, PostgisError)):
            raise CheckoutError(f"Kunde inte checka ut planen: {exc}") from exc
        raise
    if cancelled:
        gc.collect()
        with progress.locked():
            release_after_cancel(plan, lock, path)
        raise progress.Cancelled()
    _write(project, "checkout_path", str(path))
    _write(project, "checkout_token", lock.token)
    remember_source(project, plan)
    return path


def release_after_cancel(plan: PostgisStorage, lock: Lock, path: Path) -> None:
    """Utcheckningen avbröts medan planen hämtades: lagren pekar fortfarande mot databasen, så bara låset och kopian städas."""
    remove_copy(path)
    try:
        release_lock(plan, lock.token)
    except PostgisError as exc:
        raise CheckoutError(f"Utcheckningen avbröts, men låset kunde inte släppas: {exc}") from exc


def resume(project: QgsProject, path: Path, lock: Lock) -> Path:
    """Tar upp en avbruten utcheckning: pekar lagren mot den lokala kopian igen."""
    plan = db_source(project)
    if plan is None:
        raise CheckoutError("Hittar inte databasanslutningen för planen bland QGIS sparade anslutningar.")
    _to_copy(project, path)
    _write(project, "checkout_path", str(path))
    _write(project, "checkout_token", lock.token)
    remember_source(project, plan)
    return path


def _cleanup_after_failed_checkout(project, plan, lock, path) -> None:
    try:
        _to_database(project, plan)
    except Exception:  # noqa: BLE001 - städningen får inte dölja det ursprungliga felet
        pass
    try:
        release_lock(plan, lock.token)
    except Exception:  # noqa: BLE001
        pass
    remove_copy(path)


def remove_copy(path: Path) -> bool:
    """Tar bort kopian (och SQLites hjälpfiler). Returnerar False om något inte gick att ta bort."""
    clean = True
    for suffix in ("", "-wal", "-shm", "-journal"):
        target = Path(str(path) + suffix)
        try:
            if target.exists():
                target.unlink()
        except OSError:
            clean = False
    return clean


# -- checka in ----------------------------------------------------------------------------------------------------------------
def sql_value(value, kind: str) -> str:
    """En cell som SQL-literal för kolumntypen ``kind`` (se ``model``)."""
    if value is None or value is NULL or (hasattr(value, "isNull") and value.isNull()):
        return "NULL"
    if kind == model.BOOL:
        return "true" if value in (True, 1, "1", "true", "True") else "false"
    if kind == model.INT:
        return str(int(value))
    if kind == model.REAL:
        return repr(float(value))
    if isinstance(value, QDateTime):
        return literal(value.toString("yyyy-MM-dd HH:mm:ss")) if value.isValid() else "NULL"
    if isinstance(value, QDate):
        return literal(value.toString("yyyy-MM-dd")) if value.isValid() else "NULL"
    if isinstance(value, datetime):
        return literal(value.strftime("%Y-%m-%d %H:%M:%S"))
    if isinstance(value, date):
        return literal(value.isoformat())
    return literal(value)


def read_rows(layer: QgsVectorLayer, layer_def: model.LayerDef) -> list[dict]:
    """Lagrets rader som ``{kolumn: värde}``: ``fid``, ``geom`` (WKT eller None) och tabellens fält."""
    rows = []
    for feature in layer.getFeatures():
        row = {"fid": feature.id() if layer.fields().indexOf("fid") < 0 else feature.attribute("fid")}
        if layer_def.geometry:
            geometry = feature.geometry()
            row["geom"] = None if geometry is None or geometry.isNull() or geometry.isEmpty() else geometry.asWkt(6)
        for field in layer_def.fields:
            row[field.name] = feature.attribute(field.name) if layer.fields().indexOf(field.name) >= 0 else None
        rows.append(row)
    return rows


def checkin_sql(schema: str, plan_id: str, epsg: int, token: str,
                tables: list[tuple[model.LayerDef, list[dict]]]) -> str:
    """Ett enda SQL-block (``DO``) som i en transaktion kontrollerar att låset är ditt, ersätter planens rader i
    schemats delade tabeller (andra planers rader i samma tabeller rörs inte) med de lokala raderna, och släpper
    låset. Går något fel rullas allt tillbaka.

    ``fid`` sätts INTE explicit: den lokala kopian är en egen, fristående GeoPackage vars ``fid`` börjar om på 1,
    vilket skulle krocka med andra planers rader i samma delade tabell (``fid`` är en gemensam serial-kolumn för
    hela schemat). Databasen får själv tilldela nya ``fid`` vid infogningen – ingenting i pluginet pekar mellan
    tabeller via ``fid``, all koppling sker via ``objektidentitet`` (UUID)."""
    meta = _meta_table(schema)
    plan_literal = literal(plan_id)
    parts = [f"IF NOT EXISTS (SELECT 1 FROM {meta} WHERE \"plan\" = {plan_literal} AND \"key\" = {literal(LOCK_KEY)} "
             f"AND \"value\" LIKE {_token_pattern(token)}) THEN "
             "RAISE EXCEPTION 'Låset på planen tillhör inte längre dig. Planen har inte checkats in.'; END IF;"]
    for layer_def, rows in tables:
        table = f"{quote(schema)}.{quote(layer_def.name)}"
        parts.append(f"DELETE FROM {table} WHERE \"plan\" = {plan_literal};")
        columns = ["plan"] + (["geom"] if layer_def.geometry else []) + [f.name for f in layer_def.fields]
        column_list = ", ".join(quote(c) for c in columns)
        for start in range(0, len(rows), BATCH):
            values = []
            for row in rows[start:start + BATCH]:
                cells = [plan_literal]
                if layer_def.geometry:
                    wkt = row.get("geom")
                    cells.append("NULL" if wkt is None else f"ST_Multi(ST_GeomFromText({literal(wkt)}, {int(epsg)}))")
                cells += [sql_value(row.get(f.name), f.type) for f in layer_def.fields]
                values.append("(" + ", ".join(cells) + ")")
            parts.append(f"INSERT INTO {table} ({column_list}) VALUES {', '.join(values)};")
    parts.append(f"DELETE FROM {meta} WHERE \"plan\" = {plan_literal} AND \"key\" = {literal(LOCK_KEY)};")
    return do_block(" ".join(parts))


def check_in(project: QgsProject) -> tuple[Path, bool]:
    """Skriver planen till databasen, släpper låset, pekar tillbaka lagren och tar bort den lokala kopian.

    Returnerar kopians sökväg och om den kunde tas bort. Vid fel ändras ingenting: låset och kopian finns kvar."""
    if state(project) != LOCAL:
        raise CheckoutError("Planen är inte utcheckad.")
    plan, path, token = db_source(project), local_path(project), _read(project, "checkout_token")
    if plan is None:
        raise CheckoutError("Hittar inte databasanslutningen för planen bland QGIS sparade anslutningar.")
    layers = {d.name: find_layer(project, d.name) for d in model.LAYERS}
    if any(layer is None or layer.isEditable() for layer in layers.values()):
        raise CheckoutError("Avsluta redigeringen (spara eller kasta ändringarna) först.")
    try:
        plan.require_current()  # planen kan ha checkats ut med en äldre version av pluginet
    except PostgisError as exc:
        raise CheckoutError(f"Kunde inte checka in planen: {exc}") from exc
    epsg = int(plan.read_meta().get("epsg") or geopackage.read_meta(path).get("epsg"))
    tables = []
    for number, layer_def in enumerate(model.LAYERS):
        progress.report(f"Läser {layer_def.alias}", number, len(model.LAYERS))
        tables.append((layer_def, read_rows(layers[layer_def.name], layer_def)))
    progress.report("Skriver planen till databasen", now=True)
    try:
        plan._sql(checkin_sql(plan.schema, plan.plan_id, epsg, token, tables))
    except PostgisError as exc:
        raise CheckoutError(f"Kunde inte checka in planen: {exc}") from exc
    with progress.locked():
        _to_database(project, plan)
    for key in ("checkout_path", "checkout_token"):
        _write(project, key, "")
    return path, remove_copy(path)


def discard(project: QgsProject) -> tuple[Path, bool]:
    """Släpper låset och tar bort den lokala kopian utan att skriva något till databasen."""
    if state(project) != LOCAL:
        raise CheckoutError("Planen är inte utcheckad.")
    plan, path, token = db_source(project), local_path(project), _read(project, "checkout_token")
    if plan is None:
        raise CheckoutError("Hittar inte databasanslutningen för planen bland QGIS sparade anslutningar.")
    if any(find_layer(project, d.name) is not None and find_layer(project, d.name).isEditable() for d in model.LAYERS):
        raise CheckoutError("Avsluta redigeringen (spara eller kasta ändringarna) först.")
    try:
        release_lock(plan, token)
    except PostgisError as exc:
        raise CheckoutError(f"Kunde inte släppa låset i databasen: {exc}") from exc
    with progress.locked():
        _to_database(project, plan)
    for key in ("checkout_path", "checkout_token"):
        _write(project, key, "")
    return path, remove_copy(path)
