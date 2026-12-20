"""Kontroll av en leveransfil mot Lantmäteriets JSON-schema. Ren Python, utan QGIS och utan andra paket.

Lantmäteriet kräver att en leverans följer datamängdens JSON-schema (för översiktsplan kvalitetskravet ÖP-X01). Schemana
följer med pluginet i ``data/schemas``. Modulen är en liten JSON Schema-kontroll som klarar de nyckelord Lantmäteriets
scheman använder, i både draft-04 (detaljplan 4.1) och 2020-12 (översiktsplan 2.0): ``$ref``, ``type``, ``enum``,
``const``, ``properties``, ``required``, ``additionalProperties``, ``patternProperties``, ``unevaluatedProperties``,
``items``, ``minItems``/``maxItems``, ``minLength``/``maxLength``, ``minimum``/``maximum``, ``pattern``, ``allOf``,
``anyOf``, ``oneOf``, ``not`` och ``format`` (``date``, ``date-time``, ``uuid``, ``uri``). Okända nyckelord hoppas över.
Ett eget paket (till exempel ``jsonschema``) används inte, eftersom pluginet inte ska kräva något som QGIS saknar.

Schemana pekar på GeoJSON-scheman på andra webbplatser (geojson.org och Lantmäteriets ``geojson-1.1.json``). De hämtas
inte: modulen har en egen motsvarighet byggd efter GeoJSON-standarden (RFC 7946), ``GEOJSON`` nedan. Lantmäteriets egen
GeoJSON-fil kan vara strängare på någon punkt.

Den här filen är speglad mellan Rita Detaljplan och Rita Översiktsplan (``tools/check_mirror.py``).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

SCHEMAS = Path(__file__).resolve().parent.parent / "data" / "schemas"
MAX_ERRORS = 50  # fler fel än så visas inte: de beror nästan alltid på samma sak


@dataclass(frozen=True)
class SchemaError:
    path: tuple  # vägen i filen till värdet som är fel, t.ex. ("features", 3, "properties", "namn")
    text: str
    kind: str = field(default="", compare=False)  # nyckelordet som inte uppfylldes (type, const …)

    @property
    def where(self) -> str:
        return format_path(self.path)

    @property
    def feature(self) -> Optional[int]:
        """Numret (från 0) på objektet i ``features`` som felet gäller, eller None."""
        if len(self.path) >= 2 and self.path[0] == "features" and isinstance(self.path[1], int):
            return self.path[1]
        return None


def format_path(path: tuple) -> str:
    """``features[3].properties.namn``"""
    text = ""
    for part in path:
        text += f"[{part}]" if isinstance(part, int) else (f".{part}" if text else str(part))
    return text or "(filen)"


# -- GeoJSON (RFC 7946) -------------------------------------------------------------------------------------------
def _geometry(kind: str, coordinates: dict) -> dict:
    return {"type": "object", "required": ["type", "coordinates"],
            "properties": {"type": {"enum": [kind]}, "coordinates": coordinates, "bbox": {"$ref": "#/definitions/bbox"}}}


_POSITION = {"type": "array", "minItems": 2, "items": {"type": "number"}}
_LINE = {"type": "array", "minItems": 2, "items": _POSITION}
_RING = {"type": "array", "minItems": 4, "items": _POSITION}
_POLYGON = {"type": "array", "items": _RING}
_GEOMETRY_NAMES = ("point", "linestring", "polygon", "multipoint", "multilinestring", "multipolygon", "geometrycollection")
GEOJSON: dict = {"definitions": {
    "bbox": {"type": "array", "minItems": 4, "items": {"type": "number"}},
    "point": _geometry("Point", _POSITION),
    "linestring": _geometry("LineString", _LINE),
    "polygon": _geometry("Polygon", _POLYGON),
    "multipoint": _geometry("MultiPoint", {"type": "array", "items": _POSITION}),
    "multilinestring": _geometry("MultiLineString", {"type": "array", "items": _LINE}),
    "multipolygon": _geometry("MultiPolygon", {"type": "array", "items": _POLYGON}),
    "geometrycollection": {"type": "object", "required": ["type", "geometries"], "properties": {
        "type": {"enum": ["GeometryCollection"]}, "bbox": {"$ref": "#/definitions/bbox"},
        "geometries": {"type": "array", "items": {"$ref": "#/definitions/geometry"}}}},
    "geometry": {"oneOf": [{"$ref": f"#/definitions/{name}"} for name in _GEOMETRY_NAMES]},
    "feature": {"type": "object", "required": ["type", "properties", "geometry"], "properties": {
        "type": {"enum": ["Feature"]}, "id": {"type": ["string", "number"]},
        "properties": {"type": ["object", "null"]}, "bbox": {"$ref": "#/definitions/bbox"},
        "geometry": {"oneOf": [{"type": "null"}, {"$ref": "#/definitions/geometry"}]}}},
    "featurecollection": {"type": "object", "required": ["type", "features"], "properties": {
        "type": {"enum": ["FeatureCollection"]}, "bbox": {"$ref": "#/definitions/bbox"},
        "features": {"type": "array", "items": {"$ref": "#/definitions/feature"}}}},
}}
# geojson.org lägger varje typ i en egen fil (Feature.json, Point.json …)
_GEOJSON_ORG = {"Feature": "feature", "FeatureCollection": "featurecollection", "Point": "point",
                "LineString": "linestring", "Polygon": "polygon", "MultiPoint": "multipoint",
                "MultiLineString": "multilinestring", "MultiPolygon": "multipolygon",
                "GeometryCollection": "geometrycollection", "Geometry": "geometry"}


@lru_cache(maxsize=None)
def _load(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def _document(url: str) -> tuple[dict, str]:
    """(schemadokumentet, pekare in i det) för den del av en ``$ref`` som står före ``#``."""
    name = url.rstrip("/").rsplit("/", 1)[-1]
    if urlparse(url).hostname == "geojson.org":
        return GEOJSON, "/definitions/" + _GEOJSON_ORG[name.removesuffix(".json")]
    if name.startswith("geojson"):
        return GEOJSON, ""
    return _load(name), ""


def _pointer(document: dict, pointer: str) -> Any:
    node: Any = document
    for part in [p for p in pointer.split("/") if p]:
        part = part.replace("~1", "/").replace("~0", "~")
        node = node[int(part)] if isinstance(node, list) else node[part]
    return node


# -- värden ---------------------------------------------------------------------------------------------------------
_TYPE_NAMES = {"object": "ett objekt", "array": "en lista", "string": "en text", "integer": "ett heltal",
               "number": "ett tal", "boolean": "sant eller falskt", "null": "tomt (null)"}


def _is_type(value: Any, kind: str) -> bool:
    if kind == "object":
        return isinstance(value, dict)
    if kind == "array":
        return isinstance(value, list)
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "null":
        return value is None
    if isinstance(value, bool):
        return False
    if kind == "integer":
        return isinstance(value, int) or (isinstance(value, float) and value.is_integer())
    if kind == "number":
        return isinstance(value, (int, float)) and not (isinstance(value, float) and math.isnan(value))
    return True


def _equal(a: Any, b: Any) -> bool:
    """Lika som JSON-värden: ``True`` är inte ``1``, men ``1`` är ``1.0``."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and a == b


_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2})[Tt](\d{2}):(\d{2}):(\d{2})(\.\d+)?([Zz]|[+-]\d{2}:\d{2})$")
_URI = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:[^\s]*$")
_FORMAT_NAMES = {"date": "ett datum (ÅÅÅÅ-MM-DD)", "date-time": "en tidpunkt (ÅÅÅÅ-MM-DDTtt:mm:ss med tidszon)",
                 "uuid": "en UUID", "uri": "en fullständig webbadress (URI)"}


def _valid_date(text: str) -> bool:
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _has_format(value: str, name: str) -> bool:
    if name == "date":
        return bool(_DATE.match(value)) and _valid_date(value)
    if name == "date-time":
        found = _DATE_TIME.match(value)
        if not found or not _valid_date(found.group(1)):
            return False
        hour, minute, second = (int(found.group(i)) for i in (2, 3, 4))
        return hour < 24 and minute < 60 and second <= 60
    if name == "uuid":
        return bool(_UUID.match(value))
    if name == "uri":
        return bool(_URI.match(value))
    return True


def _show(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "…"


# -- kontrollen -----------------------------------------------------------------------------------------------------
class _Validator:
    def __init__(self, document: dict):
        self.root = document

    def check(self, value: Any, schema: Any, document: dict, path: tuple) -> tuple[list[SchemaError], set]:
        """(fel, namnen på egenskaperna i ``value`` som schemat har bedömt). Det andra behövs för
        ``unevaluatedProperties``."""
        if schema is True or schema == {}:
            return [], set()
        if schema is False:
            return [SchemaError(path, "Värdet får inte finnas här.")], set()
        errors: list[SchemaError] = []
        seen: set = set()

        if "$ref" in schema:
            reference = schema["$ref"]
            url, _hash, fragment = reference.partition("#")
            target_document = document
            pointer = fragment
            if url:
                target_document, base = _document(url)
                pointer = base + fragment
            found, evaluated = self.check(value, _pointer(target_document, pointer), target_document, path)
            errors += found
            seen |= evaluated

        kinds = schema.get("type")
        if kinds is not None:
            kinds = [kinds] if isinstance(kinds, str) else kinds
            if not any(_is_type(value, k) for k in kinds):
                wanted = " eller ".join(_TYPE_NAMES.get(k, k) for k in kinds)
                return errors + [SchemaError(path, f"Ska vara {wanted}, är {_show(value)}.", "type")], seen

        if "enum" in schema and not any(_equal(value, option) for option in schema["enum"]):
            options = ", ".join(_show(o) for o in schema["enum"][:8]) + (" …" if len(schema["enum"]) > 8 else "")
            errors.append(SchemaError(path, f"Värdet {_show(value)} är inte tillåtet (tillåtna: {options}).", "enum"))
        if "const" in schema and not _equal(value, schema["const"]):
            errors.append(SchemaError(path, f"Ska vara {_show(schema['const'])}, är {_show(value)}.", "const"))

        if isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                errors.append(SchemaError(path, f"Texten ska ha minst {schema['minLength']} tecken."))
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                errors.append(SchemaError(path, f"Texten får ha högst {schema['maxLength']} tecken."))
            if "pattern" in schema and not re.search(schema["pattern"], value):
                errors.append(SchemaError(path, f"Texten {_show(value)} har inte rätt form "
                                                f"(mönstret {schema['pattern']})."))
            name = schema.get("format")
            if name in _FORMAT_NAMES and not _has_format(value, name):
                errors.append(SchemaError(path, f"Ska vara {_FORMAT_NAMES[name]}, är {_show(value)}."))

        if _is_type(value, "number"):
            if "minimum" in schema and value < schema["minimum"]:
                errors.append(SchemaError(path, f"Ska vara minst {schema['minimum']}, är {_show(value)}."))
            if "maximum" in schema and value > schema["maximum"]:
                errors.append(SchemaError(path, f"Får vara högst {schema['maximum']}, är {_show(value)}."))

        if isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                errors.append(SchemaError(path, f"Listan ska ha minst {schema['minItems']} "
                                                f"{'värde' if schema['minItems'] == 1 else 'värden'}, har {len(value)}."))
            if "maxItems" in schema and len(value) > schema["maxItems"]:
                errors.append(SchemaError(path, f"Listan får ha högst {schema['maxItems']} värden, har {len(value)}."))
            items = schema.get("items")
            if isinstance(items, list):  # draft-04: ett schema per plats
                for i, (item, item_schema) in enumerate(zip(value, items)):
                    errors += self.check(item, item_schema, document, path + (i,))[0]
            elif items is not None:
                for i, item in enumerate(value):
                    errors += self.check(item, items, document, path + (i,))[0]

        if isinstance(value, dict):
            for key in schema.get("required", []):
                if key not in value:
                    errors.append(SchemaError(path, f"Uppgiften {key!r} saknas."))
            properties = schema.get("properties", {})
            patterns = schema.get("patternProperties", {})
            for key, item in value.items():
                matched = False
                if key in properties:
                    matched = True
                    errors += self.check(item, properties[key], document, path + (key,))[0]
                for pattern, item_schema in patterns.items():
                    if re.search(pattern, key):
                        matched = True
                        errors += self.check(item, item_schema, document, path + (key,))[0]
                if matched:
                    seen.add(key)
                elif "additionalProperties" in schema:
                    extra = schema["additionalProperties"]
                    if extra is False:
                        errors.append(SchemaError(path + (key,), f"Uppgiften {key!r} finns inte i schemat."))
                    else:
                        errors += self.check(item, extra, document, path + (key,))[0]
                    seen.add(key)

        for part in schema.get("allOf", []):
            found, evaluated = self.check(value, part, document, path)
            errors += found
            seen |= evaluated
        for keyword in ("anyOf", "oneOf"):
            if keyword not in schema:
                continue
            results = [self.check(value, part, document, path) for part in schema[keyword]]
            passing = [evaluated for found, evaluated in results if not found]
            for evaluated in passing:
                seen |= evaluated
            if not passing:
                errors += _best(results)
            elif keyword == "oneOf" and len(passing) > 1:
                errors.append(SchemaError(path, f"Värdet passar på {len(passing)} sätt, men ska passa på exakt ett."))
        if "not" in schema and not self.check(value, schema["not"], document, path)[0]:
            errors.append(SchemaError(path, "Värdet har en form som inte är tillåten här."))

        if isinstance(value, dict) and "unevaluatedProperties" in schema:
            rest = schema["unevaluatedProperties"]
            for key, item in value.items():
                if key in seen:
                    continue
                if rest is False:
                    errors.append(SchemaError(path + (key,), f"Uppgiften {key!r} finns inte i schemat."))
                else:
                    errors += self.check(item, rest, document, path + (key,))[0]
                seen.add(key)
        return errors, seen


def _best(results: list[tuple[list[SchemaError], set]]) -> list[SchemaError]:
    """Felen från det alternativ (i ``oneOf``/``anyOf``) som troligen var menat: det med minst antal fel på typ och fasta
    värden (ett objekt med fel ``feature:typ`` hör till ett annat alternativ), sedan minst antal fel, sedan det som kom
    längst in i värdet."""
    def key(found: list[SchemaError]):
        return (sum(e.kind in ("type", "const", "enum") for e in found), len(found), -max(len(e.path) for e in found))
    return min((found for found, _seen in results), key=key)


def validate(value: Any, schema_file: str) -> list[SchemaError]:
    """Felen i ``value`` (en inläst JSON-fil) mot schemat ``schema_file`` i ``data/schemas``. Tom lista = filen följer
    schemat. Högst :data:`MAX_ERRORS` fel, och samma fel bara en gång."""
    document = _load(schema_file)
    found, _seen = _Validator(document).check(value, document, document, ())
    return list(dict.fromkeys(found))[:MAX_ERRORS]
