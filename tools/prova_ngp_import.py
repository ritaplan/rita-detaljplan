"""Provar importen med riktiga planer: läser in varje plan (Lantmäteriets JSON, en fil per plan) i en ny, tom detaljplan,
kör Kontrollera planen, exporterar planen igen och jämför både filen och exporten med Lantmäteriets schema.

    python-qgis tools/prova_ngp_import.py <mapp med *.json> <resultat.csv>
    python-qgis tools/prova_ngp_import.py <mapp med *.json> <resultat.csv> --del 1/4

Kräver QGIS 4 (kör med QGIS egen Python) och ``QT_QPA_PLATFORM=offscreen``. Med ``--del 1/4`` körs bara var fjärde plan:
starta 1/4 till 4/4 i var sitt fönster, med var sin resultatfil, så används fler processorkärnor. Resultatet har en rad per
plan och skrivs efter hand. Summera det med ``tools/sammanstall_ngp_import.py``.

Planerna och resultaten checkas inte in: de är stora, och planerna hämtas ur NGP.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import tempfile
import traceback
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from qgis_app import get_app  # noqa: E402
from qgis.core import QgsProject  # noqa: E402

from rita_detaljplan.controller import SKIPPED, PlanController  # noqa: E402
from rita_detaljplan.core import export_ngp, schemakontroll  # noqa: E402
from rita_detaljplan.core.project import create_plan_project, load_plan  # noqa: E402

SCHEMA = "detaljplan-4.1.json"
COLUMNS = ("fil", "bom", "objekt_in", "typer_in", "kommun", "status", "epsg", "schema_in", "schema_in_fel",
           "ytor", "best", "hoppade", "aldre", "adm", "oversatta", "epsg_ut", "kept", "varningar", "varn_text",
           "hoppade_text", "kept_text", "valid", "fel_grupper", "valid_text", "objekt_ut", "schema_ut", "schema_ut_fel",
           "fel", "undantag", "spar")


def schema_errors(collection) -> tuple[int, str]:
    """Antalet fel mot schemat, och texten för de fem första."""
    errors = schemakontroll.validate(collection, SCHEMA)
    return len(errors), " | ".join(f"{schemakontroll.format_path(e.path)}: {e.text}" for e in errors[:5])


def report_text(lines) -> str:
    return " || ".join(f"{line.count}x {line.table} {line.old_code}: {line.note}" for line in lines)


def error_group(text: str) -> str:
    """Kontrollens feltext utan siffror och katalogkoder, så att samma slags fel räknas ihop."""
    return re.sub(r"\d+", "#", re.sub(r"DP_\w+", "DP_X", text))[:90]


def read_file(path: Path, row: dict) -> dict:
    raw = path.read_bytes()
    row["bom"] = raw.startswith(b"\xef\xbb\xbf")
    collection = json.loads(raw.decode("utf-8-sig"))
    features = collection.get("features", []) if isinstance(collection, dict) else []
    properties = [feature.get("properties") or {} for feature in features]
    plan = next((p for p in properties if p.get("feature:typ") == "detaljplan"), {})
    row.update(objekt_in=len(features), typer_in=dict(Counter(p.get("feature:typ") for p in properties)),
               kommun=plan.get("kommun"), status=plan.get("status"),
               epsg=plan.get("koordinatsystemPlan") or plan.get("koordinatsystem"))
    row["schema_in"], row["schema_in_fel"] = schema_errors(collection)
    return collection


def import_and_export(controller: PlanController, collection: dict, catalog, row: dict) -> None:
    s = controller.import_ngp(collection, catalog)
    row.update(ytor=s.areas, best=s.provisions, hoppade=s.skipped, aldre=s.old, adm=s.administrative,
               oversatta=s.translated, epsg_ut=s.epsg, kept=s.kept, varningar=len(s.warnings),
               varn_text=" | ".join(str(w)[:200] for w in s.warnings[:6]),
               hoppade_text=report_text(line for line in s.report if line.outcome == SKIPPED),
               kept_text=report_text(line for line in s.report if line.note.startswith("Följer inte")))
    issues = controller.validate(catalog)
    groups = Counter(error_group(issue.text) for issue in issues if issue.severity == "fel")
    row.update(valid=dict(Counter(issue.severity for issue in issues)),
               fel_grupper=" || ".join(f"{count}x {text}" for text, count in groups.most_common()),
               valid_text=" | ".join(f"{i.severity}/{i.code}: {i.text}"[:150] for i in issues[:8]))
    exported = controller.export_ngp(catalog)
    row["objekt_ut"] = len(exported.get("features", []))
    row["schema_ut"], row["schema_ut_fel"] = schema_errors(exported)


def try_plan(path: Path, catalog) -> dict:
    """En rad i resultatet. Kraschar importen hamnar felet i ``undantag`` och provet går vidare med nästa plan."""
    row = {"fil": path.name}
    project = QgsProject.instance()
    try:
        collection = read_file(path, row)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            project.clear()
            gpkg, _ = create_plan_project(Path(tmp), "plan", "Test", "9999", 3006)
            load_plan(gpkg, project)
            errors: list[str] = []
            controller = PlanController(errors.append, lambda _text: None)
            try:
                import_and_export(controller, collection, catalog, row)
            finally:
                if controller.editing:
                    controller.stop_editing(False)
                controller.detach()
                project.clear()  # släpper filerna, annars går mappen inte att ta bort i Windows
            row["fel"] = " | ".join(errors[:3])
    except Exception as exc:  # noqa: BLE001 – provet ska fortsätta med nästa plan
        row["undantag"] = f"{type(exc).__name__}: {exc}"[:300]
        row["spar"] = traceback.format_exc()[-600:]
    return row


def part(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)/(\d+)", text)
    if not match or not 1 <= int(match[1]) <= int(match[2]):
        raise argparse.ArgumentTypeError("skriv delen som 1/4, 2/4 …")
    return int(match[1]), int(match[2])


def main() -> int:
    parser = argparse.ArgumentParser(description="Provar importen med en mapp planer i Lantmäteriets JSON-format.")
    parser.add_argument("mapp", type=Path)
    parser.add_argument("resultat", type=Path)
    parser.add_argument("--del", dest="part", type=part, default=(1, 1), metavar="N/M", help="bara del N av M")
    args = parser.parse_args()
    number, parts = args.part
    files = sorted(p for p in args.mapp.glob("*.json") if not p.name.endswith(".ref.json"))[number - 1::parts]
    if not files:
        parser.error(f"inga planer (*.json) i {args.mapp}")
    app = get_app()  # noqa: F841 – måste leva så länge QGIS används
    catalog = export_ngp._bundled_catalog()
    with args.resultat.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, COLUMNS, delimiter=";")
        writer.writeheader()
        for count, path in enumerate(files, 1):
            row = try_plan(path, catalog)
            writer.writerow(row)
            handle.flush()  # det som är klart finns kvar om QGIS kraschar
            print(f"{count}/{len(files)} {path.name}: {row.get('best', 0)} bestämmelser, {row.get('hoppade', 0)} "
                  f"överhoppade, {row.get('schema_ut', '?')} schemafel {row.get('undantag', '')}".rstrip(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
