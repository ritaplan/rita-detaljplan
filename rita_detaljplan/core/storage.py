"""Var planen lagras: en lokal GeoPackage eller en plan i ett delat schema i en PostGIS-databas.

Båda lagringssätten har samma tabeller (se :mod:`model`). ``load_plan`` och resten av pluginet arbetar mot
``Storage`` och behöver inte veta vilket det är. Ett PostGIS-schema delas av alla planer som lagts i det (databas-
anslutningen är en av QGIS sparade PostgreSQL-anslutningar, så inloggningen sköts av QGIS): varje tabell har en
``plan``-kolumn som skiljer planernas rader åt, och varje QGIS-lager är tabellen filtrerad på just den planens
identifierare (``PostgisStorage.plan_id``). Det innebär att alla planer i samma schema delar koordinatsystem (SRID:et
sitter i geometrikolumnens definition, som är gemensam för schemat) – behövs flera SWEREF 99-zoner får de olika
scheman. Schemat och tabellerna skapas bara första gången (``CREATE ... IF NOT EXISTS``); en ny plan i ett schema
som redan finns lägger bara till sina rader.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

from qgis.core import Qgis, QgsCredentials, QgsDataSourceUri, QgsProviderRegistry, QgsVectorLayer

from . import geopackage, model

PROVIDER = "postgres"
SCHEMA_TABLE = "dp_schema"  # en rad per schema-övergripande nyckel (schema_version, epsg) – delas av alla planer
_SCHEMA_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_TRANSLITERATE = str.maketrans({"å": "a", "ä": "a", "ö": "o", "é": "e", "ü": "u"})

_SQL_TYPES = {model.TEXT: "text", model.INT: "integer", model.REAL: "double precision", model.DATE: "date",
              model.DATETIME: "timestamp", model.BOOL: "boolean"}
_WKB = {"MultiPolygon": Qgis.WkbType.MultiPolygon, "MultiLineString": Qgis.WkbType.MultiLineString,
        "MultiPoint": Qgis.WkbType.MultiPoint}


class PostgisError(RuntimeError):
    """Något gick fel mot databasen. Meddelandet är avsett för användaren."""


_SERVER_ERROR = re.compile(r"returned \S+ \[(.*)", re.DOTALL)


def _server_message(error: str, sql: str) -> str:
    """Databasens eget meddelande ur felet från QGIS. Det innehåller annars hela SQL-satsen, som vid en incheckning är hela
    planen, och meddelandet går då inte att läsa. Känns felet inte igen lämnas det som det är."""
    match = _SERVER_ERROR.search(error.replace(sql, "", 1))
    lines = match.group(1).strip().rstrip("]").strip().splitlines() if match else []
    return re.sub(r"^\w+:\s+", "", lines[0]).strip() if lines else error


def _execute(connection, sql: str):
    try:
        return connection.executeSql(sql)
    except PostgisError:
        raise
    except Exception as exc:  # QgsProviderConnectionException m.fl.
        raise PostgisError(f"Databasen svarade med ett fel: {_server_message(str(exc), sql)}") from exc


# -- namn och SQL (rena funktioner) ---------------------------------------------------------
def schema_name(text: str) -> str:
    """Gör fri text (plannamn eller planbeteckning) till ett giltigt schema- eller plan-id: gemener, a–z, siffror
    och understreck, börjar med en bokstav."""
    name = re.sub(r"[^a-z0-9_]+", "_", (text or "").strip().lower().translate(_TRANSLITERATE)).strip("_")
    if name and not name[0].isalpha():
        name = "dp_" + name
    return name[:63]


def _is_valid_identifier(name: str) -> bool:
    return bool(_SCHEMA_RE.match(name or ""))


def is_valid_schema(name: str) -> bool:
    return _is_valid_identifier(name) and name not in ("public", "information_schema") \
        and not name.startswith("pg_")


def is_valid_plan_id(name: str) -> bool:
    return _is_valid_identifier(name)


_NOT_IN_FILE_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def file_name(text: str) -> str:
    """Namn ur databasen eller QGIS (schema, plan-id, anslutning) som del av ett filnamn: tecken som byter mapp eller inte
    får stå i ett filnamn blir understreck. Pluginet skapar bara scheman och plan-id med a–z, siffror och understreck, men
    den som kan skriva i databasen kan lägga in andra."""
    return _NOT_IN_FILE_NAME.sub("_", str(text)).strip(" .") or "plan"


def do_block(body: str) -> str:
    """PL/pgSQL-satserna ``body`` som ett ``DO``-block, alltså i en transaktion. Dollarcitatet väljs så att det inte
    förekommer i innehållet, till exempel i ett skäl till skrivskydd."""
    tag, n = "dp", 0
    while f"${tag}$" in body:
        n += 1
        tag = f"dp{n}"
    return f"DO ${tag}$ BEGIN {body} END ${tag}$"


def quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _column(field: model.FieldDef) -> str:
    return f"{quote(field.name)} {_SQL_TYPES[field.type]}"


def _wanted(existing: Optional[dict[str, bool]], table: str, index: Optional[str] = None) -> bool:
    """Om tabellen, eller dess index ``index``, ska skapas. ``existing`` är det som redan finns i schemat (namn -> om
    användaren får ändra det, se ``existing_relations``). Bara det som saknas skapas, eftersom PostgreSQL kräver att man
    äger tabellen för att skapa index (även med ``IF NOT EXISTS``) och sätta kommentarer. Ett index som saknas på en
    tabell som någon annan äger lämnas därför."""
    existing = existing or {}
    if index is None:
        return table not in existing
    return index not in existing and existing.get(table, True)


def _table_ddl(schema: str, layer_def: model.LayerDef, epsg: int,
               existing: Optional[dict[str, bool]] = None) -> list[str]:
    columns = ['"fid" serial PRIMARY KEY', '"plan" text NOT NULL']
    if layer_def.geometry:
        columns.append(f'"geom" geometry({layer_def.geometry}, {int(epsg)})')
    columns += [_column(field) for field in layer_def.fields]
    table = f"{quote(schema)}.{quote(layer_def.name)}"
    statements = []
    new_table = _wanted(existing, layer_def.name)
    if new_table:
        statements.append(f"CREATE TABLE IF NOT EXISTS {table} ({', '.join(columns)})")
    plan_index, geom_index = layer_def.name + "_plan_idx", layer_def.name + "_geom_idx"
    if _wanted(existing, layer_def.name, plan_index):
        statements.append(f"CREATE INDEX IF NOT EXISTS {quote(plan_index)} ON {table} (\"plan\")")
    if layer_def.geometry and _wanted(existing, layer_def.name, geom_index):
        statements.append(f"CREATE INDEX IF NOT EXISTS {quote(geom_index)} ON {table} USING gist (\"geom\")")
    if new_table:
        statements.append(f"COMMENT ON TABLE {table} IS {literal(layer_def.alias)}")
    return statements


def _meta_table_ddl(schema: str, existing: Optional[dict[str, bool]] = None) -> list[str]:
    """Metadatatabellen (en rad per plan och nyckel, t.ex. namn/syfte/status): delas av alla planer i schemat."""
    table = f"{quote(schema)}.{quote(model.META_TABLE)}"
    index = model.META_TABLE + "_plan_key_idx"
    statements = []
    if _wanted(existing, model.META_TABLE):
        statements.append(f'CREATE TABLE IF NOT EXISTS {table} ("fid" serial PRIMARY KEY, "plan" text NOT NULL, '
                          '"key" text NOT NULL, "value" text)')
    if _wanted(existing, model.META_TABLE, index):
        statements.append(f'CREATE UNIQUE INDEX IF NOT EXISTS {quote(index)} ON {table} ("plan", "key")')
    return statements


def _schema_table_ddl(schema: str, existing: Optional[dict[str, bool]] = None) -> list[str]:
    """Schemats egna (icke plan-specifika) nycklar: schema_version och epsg, gemensamma för alla planer i schemat."""
    if not _wanted(existing, SCHEMA_TABLE):
        return []
    table = f"{quote(schema)}.{quote(SCHEMA_TABLE)}"
    return [f'CREATE TABLE IF NOT EXISTS {table} ("key" text PRIMARY KEY, "value" text)']


def ensure_schema(schema: str, epsg: int, create_schema: bool = True,
                  existing: Optional[dict[str, bool]] = None) -> list[str]:
    """SQL som skapar det delade schemats tabeller (samma som GeoPackage-planens), om de inte redan finns. Körs vid
    varje ny plan: det som redan finns (``existing``, se ``existing_relations``) rörs inte, så i ett schema som har allt
    blir listan tom och en ny plan kräver bara rätt att läsa och skriva. Med ``create_schema`` skapas också schemat. Det
    ska bara göras när schemat saknas: PostgreSQL kräver rätt att skapa scheman i databasen även för
    ``CREATE SCHEMA IF NOT EXISTS`` på ett schema som finns, och många kommuner ger användarna rätt bara i ett eget
    schema."""
    statements = [f"CREATE SCHEMA IF NOT EXISTS {quote(schema)}"] if create_schema else []
    statements += _schema_table_ddl(schema, existing)
    for layer_def in model.LAYERS:
        statements += _table_ddl(schema, layer_def, epsg, existing)
    statements += _meta_table_ddl(schema, existing)
    return statements


def postgis_upgrade(schema: str, version: int, epsg: int) -> list[str]:
    """SQL som uppgraderar ett schema från schemaversion ``version`` till nuvarande (gäller alla planer i schemat,
    eftersom tabellerna delas)."""
    statements: list[str] = []
    # ytlagren som fanns före schema 10 (egenskapspunkterna skapas sist, redan med alla kolumner)
    old_area_layers = tuple(layer_def for layer_def in model.AREA_LAYERS if layer_def is not model.EGENSKAP_PUNKT)
    if version < 4:
        statements += _table_ddl(schema, model.HJALPLINJE, epsg)
    if version < 5:
        for layer_def in old_area_layers:
            for field in model.LABEL_FIELDS:
                if field.name in ("label_w", "label_rot"):
                    continue  # kommer med schema 7 respektive 12
                statements.append(f"ALTER TABLE {quote(schema)}.{quote(layer_def.name)} "
                                  f"ADD COLUMN IF NOT EXISTS {_column(field)}")
    if version < 6:
        statements.append(f"ALTER TABLE {quote(schema)}.{quote(model.BESTAMMELSE.name)} "
                          f"ADD COLUMN IF NOT EXISTS {_column(model.ORDNING)}")
    if version < 7:  # textens bredd på alla ytor, sekundär egenskapsgräns på egenskapsytorna
        width = next(field for field in model.LABEL_FIELDS if field.name == "label_w")
        for layer_def in old_area_layers:
            statements.append(f"ALTER TABLE {quote(schema)}.{quote(layer_def.name)} "
                              f"ADD COLUMN IF NOT EXISTS {_column(width)}")
        statements.append(f"ALTER TABLE {quote(schema)}.{quote(model.EGENSKAP_YTA.name)} "
                          f"ADD COLUMN IF NOT EXISTS {_column(model.SEKUNDAR)}")
    if version < 9:  # hjälpytor och hjälppunkter (efter de äldre stegen, så att de behåller sina platser)
        statements += _table_ddl(schema, model.HJALPYTA, epsg)
        statements += _table_ddl(schema, model.HJALPPUNKT, epsg)
    if version < 10:  # egenskapspunkter
        statements += _table_ddl(schema, model.EGENSKAP_PUNKT, epsg)
    if version < 11:  # bestämmelsens höjd
        for field in model.HEIGHT_FIELDS:
            statements.append(f"ALTER TABLE {quote(schema)}.{quote(model.BESTAMMELSE.name)} "
                              f"ADD COLUMN IF NOT EXISTS {_column(field)}")
    if version < 12:  # textens vinkel på alla ytlager (inklusive egenskapspunkterna)
        rotation = next(field for field in model.LABEL_FIELDS if field.name == "label_rot")
        for layer_def in model.AREA_LAYERS:
            statements.append(f"ALTER TABLE {quote(schema)}.{quote(layer_def.name)} "
                              f"ADD COLUMN IF NOT EXISTS {_column(rotation)}")
    if version < 13:  # flera beslut
        for layer_def, field in model.DECISION_LINKS:
            statements.append(f"ALTER TABLE {quote(schema)}.{quote(layer_def.name)} "
                              f"ADD COLUMN IF NOT EXISTS {_column(field)}")
    if version < 14:  # vad en ändring har tagit bort
        statements.append(f"ALTER TABLE {quote(schema)}.{quote(model.BESLUTSINFORMATION.name)} "
                          f"ADD COLUMN IF NOT EXISTS {_column(model.ANDRINGAR)}")
    statements.append(f"UPDATE {quote(schema)}.{quote(SCHEMA_TABLE)} SET \"value\" = "
                      f"{literal(str(model.SCHEMA_VERSION))} WHERE \"key\" = 'schema_version'")
    return statements


def is_newer(version) -> bool:
    """Om schemaversionen (ur planens metadata) är nyare än den här versionen av pluginet känner till."""
    return str(version or "").isdigit() and int(version) > model.SCHEMA_VERSION


def newer_message(where: str) -> str:
    return (f"{where} har ändrats med en nyare version av Rita Detaljplan än den du har. Uppdatera pluginet under Insticksprogram "
            "→ Hantera och installera insticksprogram.")


LOCK_TIMEOUT = "10s"  # så länge uppgraderingen väntar på att andra ska släppa tabellerna
BUSY_MESSAGE = "Någon annan använder tabellerna just nu. Försök igen om en stund."


def run_upgrade(connection, schema: str, version: int, epsg: int) -> None:
    """Uppgraderar schemat från ``version`` i ett enda block. Bara den som äger tabellerna får ändra dem; går det inte är
    schemat som förut. (Kördes stegen ett i taget kunde en annan användare hinna skapa en ny tabell, som den då ägde,
    innan nästa steg stoppades, och sedan kunde inte ens ägaren uppgradera.)

    Ändringen måste vänta tills ingen annan läser tabellerna, och medan den väntar får ingen annan läsa dem. Någon som har
    lämnat en fråga öppen skulle alltså kunna låsa både QGIS och databasen för alla. Därför ges den upp efter
    ``LOCK_TIMEOUT``."""
    statements = " ".join(f"{statement};" for statement in postgis_upgrade(schema, version, epsg))
    block = do_block(f"SET LOCAL lock_timeout = {literal(LOCK_TIMEOUT)}; {statements} "
                     f"EXCEPTION WHEN lock_not_available THEN RAISE EXCEPTION {literal(BUSY_MESSAGE)};")
    try:
        _execute(connection, block)
    except PostgisError as exc:
        if BUSY_MESSAGE in str(exc):
            raise PostgisError(f"Schemat {schema} behöver uppgraderas till den här versionen av pluginet. {BUSY_MESSAGE}") from exc
        raise PostgisError(f"Schemat {schema} är skapat med en äldre version av pluginet och behöver uppgraderas, men det "
                           "gick inte. Den som äger tabellerna i schemat (eller en databasadministratör) behöver öppna en "
                           f"plan i det en gång. {exc}") from exc


# -- lagringssätt ---------------------------------------------------------------------------
def layer_address(uri: QgsDataSourceUri) -> str:
    """Lagrets adress, utan lösenord. Adressen sparas i projektfilen, så ett lösenord får aldrig stå i den: det skulle ligga
    i klartext för alla som får filen. En inloggningskonfiguration (``authcfg``) står kvar som en hänvisning, men skrivs
    inte ut som användarnamn och lösenord. Ett lösenord som anslutningen har sparat lämnas i stället till QGIS
    inloggningscache (bara i minnet, bara medan QGIS är igång), som lagren frågar innan de ber om lösenordet, så att man
    inte behöver skriva det igen. Öppnas projektet i ett nytt QGIS frågar QGIS en gång efter lösenordet, som vanligt."""
    user, password = uri.username(), uri.password()
    uri.setPassword("")
    if password:
        # nyckeln är adressen utan lösenord, så som QGIS letar upp den när lagret ansluter
        QgsCredentials.instance().put(uri.connectionInfo(False), user, password)
    return uri.uri(False)


class Storage:
    """Där en plans tabeller finns."""
    kind = ""

    @property
    def name(self) -> str:  # standardnamn på planen (gruppen i lagerpanelen) innan den fått ett namn
        raise NotImplementedError

    def read_meta(self) -> dict[str, str]:
        raise NotImplementedError

    def write_meta(self, key: str, value: str) -> None:
        raise NotImplementedError

    def upgrade(self) -> bool:
        raise NotImplementedError

    def make_layer(self, layer_def: model.LayerDef) -> QgsVectorLayer:
        raise NotImplementedError

    def describe(self) -> str:
        raise NotImplementedError


class GeoPackageStorage(Storage):
    kind = "geopackage"

    def __init__(self, path):
        # alltid absolut: en relativ sökväg tolkas mot processens arbetsmapp, som QGIS och filväljare byter, och då
        # går lagren inte att öppna för redigering ("Kan inte återöppna datakälla i uppdateringsläge")
        self.path = Path(os.path.abspath(path))

    @property
    def name(self) -> str:
        return self.path.stem

    def read_meta(self) -> dict[str, str]:
        return geopackage.read_meta(self.path)

    def write_meta(self, key: str, value: str) -> None:
        geopackage.write_meta(self.path, key, value)

    def upgrade(self) -> bool:
        return geopackage.upgrade(self.path)

    def make_layer(self, layer_def: model.LayerDef) -> QgsVectorLayer:
        return QgsVectorLayer(f"{self.path.as_posix()}|layername={layer_def.name}", layer_def.alias, "ogr")

    def describe(self) -> str:
        return self.path.name

    def __eq__(self, other):
        return isinstance(other, GeoPackageStorage) and other.path == self.path

    def __hash__(self):
        return hash(self.path)


def postgis_connections() -> dict:
    """Sparade PostgreSQL-anslutningar i QGIS (namn -> anslutning)."""
    metadata = QgsProviderRegistry.instance().providerMetadata(PROVIDER)
    return dict(metadata.connections()) if metadata is not None else {}


class PostgisStorage(Storage):
    kind = "postgis"

    def __init__(self, connection_name: str, schema: str, plan_id: str, connection=None):
        self.connection_name = connection_name
        self.schema = schema
        self.plan_id = plan_id
        self._connection = connection
        self._epsg_cache: Optional[int] = None

    @property
    def name(self) -> str:
        return self.plan_id

    @property
    def connection(self):
        if self._connection is None:
            found = postgis_connections().get(self.connection_name)
            if found is None:
                raise PostgisError(f"Databasanslutningen {self.connection_name} finns inte i QGIS.")
            self._connection = found
        return self._connection

    def _sql(self, sql: str):
        return _execute(self.connection, sql)

    def read_schema_meta(self) -> dict[str, str]:
        """Schemats egna nycklar (schema_version, epsg): gemensamma för alla planer i schemat."""
        try:
            rows = self._sql(f'SELECT "key", "value" FROM {quote(self.schema)}.{quote(SCHEMA_TABLE)}')
        except PostgisError:
            return {}
        return {row[0]: row[1] for row in rows}

    def read_meta(self) -> dict[str, str]:
        try:
            rows = self._sql(f'SELECT "key", "value" FROM {quote(self.schema)}.{quote(model.META_TABLE)} '
                             f'WHERE "plan" = {literal(self.plan_id)}')
        except PostgisError:
            return {}
        meta = {row[0]: row[1] for row in rows}
        if meta:  # bara en riktig plan (annars ska t.ex. load_plan se en tom meta och neka)
            meta.update(self.read_schema_meta())
        return meta

    def write_meta(self, key: str, value: str) -> None:
        """Sätter en uppgift i planens metadata, i ett enda steg. Kastar ``PostgisError``."""
        table = f"{quote(self.schema)}.{quote(model.META_TABLE)}"
        self._sql(do_block(f'DELETE FROM {table} WHERE "plan" = {literal(self.plan_id)} AND "key" = {literal(key)}; '
                           f'INSERT INTO {table} ("plan", "key", "value") VALUES '
                           f'({literal(self.plan_id)}, {literal(key)}, {literal(value)});'))

    def upgrade(self) -> bool:
        schema_meta = self.read_schema_meta()
        version = schema_meta.get("schema_version", "")
        if not version.isdigit() or not 3 <= int(version) < model.SCHEMA_VERSION:
            return False
        run_upgrade(self.connection, self.schema, int(version), int(schema_meta["epsg"]))
        return True

    def require_current(self) -> None:
        """Ser till att schemat har den här versionens tabeller innan en plan hämtas ur det eller skrivs till det, och
        uppgraderar det annars. Ett projekt som öppnas direkt i QGIS går förbi ``load_plan``, som annars gör det. Kastar
        ``PostgisError`` om det inte går, eller om schemat är nyare än pluginet: då skulle det nya i planen försvinna vid
        incheckningen, som skriver om planens rader med de kolumner pluginet känner till."""
        if is_newer(self.read_schema_meta().get("schema_version")):
            raise PostgisError(newer_message(f"Schemat {self.schema}"))
        self.upgrade()

    def layer_uri(self, layer_def: model.LayerDef, epsg: Optional[int] = None, subset: Optional[str] = None) -> str:
        """Adressen till lagret. ``subset`` är ett eget urval (SQL); utan det visas bara den här planens rader."""
        uri = QgsDataSourceUri(self.connection.uri())
        geometry = "geom" if layer_def.geometry else ""
        where = subset if subset is not None else f'"plan" = {literal(self.plan_id)}'
        uri.setDataSource(self.schema, layer_def.name, geometry, where, "fid")
        # fid är primärnyckel: hoppa över leverantörens kontroll av att den är unik (en fråga per lager)
        uri.setParam("checkPrimaryKeyUnicity", "0")
        if layer_def.geometry:
            if epsg:
                uri.setSrid(str(epsg))
            uri.setWkbType(_WKB[layer_def.geometry])
        return layer_address(uri)

    def _open(self, uri: str, alias: str) -> QgsVectorLayer:  # särskilt för att kunna bytas ut i tester
        # Ingen standardstil ur databasen: pluginet sätter egen symbologi, och varje lager sparar då frågor över nätet.
        options = QgsVectorLayer.LayerOptions()
        options.loadDefaultStyle = False
        return QgsVectorLayer(uri, alias, PROVIDER, options)

    def _epsg(self) -> Optional[int]:
        """Schemats koordinatsystem. Läses en gång (det ligger fast), inte en gång per lager."""
        if self._epsg_cache is None:
            epsg = self.read_schema_meta().get("epsg")
            self._epsg_cache = int(epsg) if epsg else None
        return self._epsg_cache

    def make_layer(self, layer_def: model.LayerDef, subset: Optional[str] = None) -> QgsVectorLayer:
        return self._open(self.layer_uri(layer_def, self._epsg(), subset), layer_def.alias)

    def describe(self) -> str:
        return f"{self.connection_name} · {self.schema} · {self.plan_id}"

    def __eq__(self, other):
        return isinstance(other, PostgisStorage) and (other.connection_name, other.schema, other.plan_id) == \
            (self.connection_name, self.schema, self.plan_id)

    def __hash__(self):
        return hash((self.connection_name, self.schema, self.plan_id))


def as_storage(source) -> Storage:
    """Tar emot en sökväg (GeoPackage) eller ett ``Storage``."""
    return source if isinstance(source, Storage) else GeoPackageStorage(source)


def _needs_owner(schema: str) -> str:
    return (f"Schemat {schema} saknar något som pluginet behöver, och det gick inte att lägga till. Den som äger "
            "tabellerna i schemat (eller en databasadministratör) behöver skapa en plan i det en gång.")


def create_postgis_plan(connection_name: str, schema: str, plan_id: str, epsg: int,
                        meta: Optional[dict[str, str]] = None, connection=None) -> PostgisStorage:
    """Lägger till en ny plan i ett schema i databasen: skapar schemat med alla tabeller om det inte redan finns
    (annars återanvänds det, och måste ha samma koordinatsystem), och avbryter utan ändringar om planidentifieraren
    redan finns i schemat."""
    if not is_valid_schema(schema):
        raise PostgisError("Schemanamnet får bara innehålla gemener a–z, siffror och understreck och måste börja med "
                           "en bokstav.")
    if not is_valid_plan_id(plan_id):
        raise PostgisError("Planidentifieraren får bara innehålla gemener a–z, siffror och understreck och måste "
                           "börja med en bokstav.")
    if epsg not in geopackage.epsg_codes():
        raise ValueError(f"EPSG:{epsg} är inte en tillåten SWEREF 99-projektion (EPSG:3006–3018)")
    plan = PostgisStorage(connection_name, schema, plan_id, connection)
    try:
        plan._sql("SELECT postgis_version()")
    except PostgisError as exc:
        raise PostgisError("Databasen saknar PostGIS (eller anslutningen fungerar inte). "
                           f"Aktivera tillägget med CREATE EXTENSION postgis. {exc}") from exc
    existing = plan.read_schema_meta()
    if existing:  # schemat finns redan (från en tidigare plan): återanvänd det, men kräv samma koordinatsystem
        existing_epsg = int(existing.get("epsg", epsg))
        if existing_epsg != int(epsg):
            raise PostgisError(f"Schemat {schema} finns redan, med koordinatsystem EPSG:{existing_epsg}. Alla "
                               f"planer i samma schema måste dela koordinatsystem: välj EPSG:{existing_epsg}, eller "
                               "ett annat schema.")
        version = existing.get("schema_version", "")
        if is_newer(version):
            raise PostgisError(newer_message(f"Schemat {schema}"))
        if version.isdigit() and int(version) < model.SCHEMA_VERSION:
            run_upgrade(plan.connection, schema, int(version), existing_epsg)
        if plan_exists(plan.connection, schema, plan_id):  # bara meningsfullt att fråga om schemat redan fanns
            raise PostgisError(f"Det finns redan en plan med identifieraren {plan_id} i schemat {schema}.")
    schema_was_there = bool(existing) or schema_exists(plan.connection, schema)  # då rör vi aldrig schemat i övrigt
    relations = existing_relations(plan.connection, schema) if schema_was_there else {}
    if model.META_TABLE in relations and may_write(plan.connection, schema) is False:
        raise PostgisError(f"Du har inte rätt att lägga till planer i schemat {schema}. Be den som sköter databasen om "
                           "SELECT, INSERT, UPDATE och DELETE på tabellerna och USAGE på sekvenserna.")
    statements = ensure_schema(schema, epsg, create_schema=not schema_was_there, existing=relations)
    if schema_was_there and statements and may_create(plan.connection, schema) is False:
        if model.META_TABLE in relations:  # schemat har redan planer: något saknas i det
            raise PostgisError(_needs_owner(schema))
        raise PostgisError(f"Du har inte rätt att skapa tabeller i schemat {schema}. Välj ett schema där du har den "
                           "rätten, eller be den som sköter databasen om den (CREATE på schemat).")
    if not schema_was_there and may_create(plan.connection) is False:
        raise PostgisError(f"Schemat {schema} finns inte, och du får inte skapa nya scheman i databasen. Välj ett "
                           "schema som redan finns och som du har rätt att skapa tabeller i, eller be den som sköter "
                           "databasen om ett.")
    try:
        for statement in statements:
            plan._sql(statement)
    except PostgisError as exc:
        if not schema_was_there:  # schemat var nyskapat av oss: ett halvskapat schema är värre än inget, städa bort det
            try:
                plan._sql(f"DROP SCHEMA IF EXISTS {quote(schema)} CASCADE")
            except PostgisError:
                pass
            raise
        raise PostgisError(f"{_needs_owner(schema)} {exc}") from exc
    values = {"schema_version": str(model.SCHEMA_VERSION), "epsg": str(int(epsg))} if not existing else {}
    if values:
        inserts = ", ".join(f"({literal(k)}, {literal(v)})" for k, v in values.items())
        plan._sql(f'INSERT INTO {quote(schema)}.{quote(SCHEMA_TABLE)} ("key", "value") VALUES {inserts}')
    plan_values = {"spec_version": model.SPEC_VERSION, **(meta or {})}
    inserts = ", ".join(f"({literal(plan_id)}, {literal(k)}, {literal(v)})" for k, v in plan_values.items())
    plan._sql(f'INSERT INTO {quote(schema)}.{quote(model.META_TABLE)} ("plan", "key", "value") VALUES {inserts}')
    return plan


def list_schemas(connection) -> list[str]:
    return [row[0] for row in _execute(connection, "SELECT schema_name FROM information_schema.schemata")]


def schema_exists(connection, schema: str) -> bool:
    """Om schemat finns i databasen. Frågar systemkatalogen, som visar alla scheman: ``information_schema`` visar bara
    dem som användaren har någon rätt i."""
    return bool(_execute(connection, f"SELECT 1 FROM pg_catalog.pg_namespace WHERE nspname = {literal(schema)}"))


def existing_relations(connection, schema: str) -> dict[str, bool]:
    """Tabeller, index och sekvenser som redan finns i schemat: namn -> om användaren har ägarens rätt till dem (är
    ägaren, ingår i den ägande rollen eller är administratör)."""
    rows = _execute(connection, "SELECT c.relname, pg_has_role(c.relowner, 'USAGE') FROM pg_catalog.pg_class c "
                                "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                                f"WHERE n.nspname = {literal(schema)}")
    return {row[0]: str(row[1]).lower() in ("true", "t", "1") for row in rows}


def may_create(connection, schema: Optional[str] = None) -> Optional[bool]:
    """Om användaren får skapa tabeller i ``schema`` (som ska finnas), eller utan schema: skapa nya scheman i
    databasen. None när databasen inte svarar på frågan (då försöker pluginet ändå och visar databasens fel)."""
    return _yes_or_no(connection, f"SELECT has_schema_privilege({literal(schema)}, 'CREATE')" if schema
                      else "SELECT has_database_privilege(current_database(), 'CREATE')")


def may_write(connection, schema: str) -> Optional[bool]:
    """Om användaren får läsa och lägga till rader i ett schema som pluginet redan har tabeller i (prövat på
    metadatatabellen och dess sekvens, som ger nya rader sitt nummer). None när databasen inte svarar på frågan."""
    return _yes_or_no(connection,
                      "SELECT has_schema_privilege(n.oid, 'USAGE') AND has_table_privilege(c.oid, 'SELECT') AND "
                      "has_table_privilege(c.oid, 'INSERT') AND has_sequence_privilege(s.oid, 'USAGE, UPDATE') "
                      "FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                      "JOIN pg_catalog.pg_class s ON s.relnamespace = n.oid "
                      f"AND s.relname = {literal(model.META_TABLE + '_fid_seq')} "
                      f"WHERE n.nspname = {literal(schema)} AND c.relname = {literal(model.META_TABLE)}")


def _yes_or_no(connection, sql: str) -> Optional[bool]:
    """Svaret på en ja/nej-fråga till databasen, eller None om den inte kan svara."""
    try:
        rows = _execute(connection, sql)
    except PostgisError:
        return None
    if not rows or rows[0][0] is None:
        return None
    return str(rows[0][0]).lower() in ("true", "t", "1")


def list_plugin_schemas(connection) -> list[str]:
    """Scheman i databasen som pluginet delar mellan planer (har tabellen ``dp_schema``)."""
    rows = _execute(connection, "SELECT table_schema FROM information_schema.tables WHERE table_name = "
                                f"{literal(SCHEMA_TABLE)} ORDER BY table_schema")
    return [row[0] for row in rows]


def count_plans_by_status(connection, schema: str) -> dict[str, int]:
    """Antal planer per planstatus i ett schema (planer utan status räknas under tom text)."""
    rows = _execute(connection, f'SELECT "status", count(DISTINCT "plan") FROM {quote(schema)}.{quote(model.DETALJPLAN.name)} '
                                'GROUP BY "status"')
    counts: dict[str, int] = {}
    for status, number in rows:
        key = "" if str(status) in ("None", "NULL") else str(status)  # NULL kommer som None eller QVariant NULL
        counts[key] = counts.get(key, 0) + int(number)
    return counts


def list_plans_in_schema(connection, schema: str) -> list[str]:
    """Planidentifierarna för planerna (skapade med pluginet) i ett schema."""
    rows = _execute(connection, f'SELECT DISTINCT "plan" FROM {quote(schema)}.{quote(model.META_TABLE)} '
                                'ORDER BY "plan"')
    return [row[0] for row in rows]


def plan_exists(connection, schema: str, plan_id: str) -> bool:
    rows = _execute(connection, f'SELECT 1 FROM {quote(schema)}.{quote(model.META_TABLE)} '
                                f'WHERE "plan" = {literal(plan_id)} LIMIT 1')
    return bool(rows)
