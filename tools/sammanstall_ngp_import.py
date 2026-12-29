"""Summerar resultatet från ``tools/prova_ngp_import.py``: vad som hoppades över, vad som inte följer reglerna, och vilka
fel schemat och Kontrollera planen hittade. Kör den på resultatet från två versioner och jämför.

    python tools/sammanstall_ngp_import.py <resultat.csv> [fler.csv ...]

Flera filer räknas ihop (delarna från ``--del``). Ingen QGIS behövs.
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path

TOTALS = ("objekt_in", "objekt_ut", "best", "hoppade", "kept", "aldre", "oversatta", "adm")


def number(row: dict, column: str) -> int:
    return int(row.get(column) or 0)


def show(title: str, counts: Counter, limit: int) -> None:
    print(f"\n{title}: {sum(counts.values())}")
    for key, count in counts.most_common(limit):
        print(f"  {count:>7}  {key}")


def parts(rows: list[dict], column: str, separator: str) -> list[str]:
    return [text for row in rows for text in (row.get(column) or "").split(separator) if text]


def report_counts(rows: list[dict], column: str) -> Counter:
    counts: Counter = Counter()
    for text in parts(rows, column, " || "):
        if match := re.match(r"(\d+)x (\S+) (\S*): (.*)", text, re.DOTALL):
            counts[f"{match[2]} {match[3][:55]}: {match[4][:90]}"] += int(match[1])
    return counts


def summarize(rows: list[dict]) -> None:
    def plans(column: str) -> int:
        return sum(number(row, column) > 0 for row in rows)

    crashed = [row for row in rows if row.get("undantag")]
    print(f"Planer: {len(rows)}, varav {len(crashed)} kraschade")
    for row in crashed:
        print(f"  {row['fil']}: {row['undantag'][:200]}")
    for column in TOTALS:
        print(f"{column}: {sum(number(row, column) for row in rows)}")
    print(f"Planer med överhoppade bestämmelser: {plans('hoppade')}, som inte följer reglerna: {plans('kept')}")
    print(f"Planer med schemafel: {plans('schema_in')} i filen från NGP, {plans('schema_ut')} i exporten")

    show("Överhoppade bestämmelser", report_counts(rows, "hoppade_text"), 25)
    show("Behölls men följer inte reglerna", report_counts(rows, "kept_text"), 25)
    for column, title in (("schema_in_fel", "Schemafel i filen från NGP"), ("schema_ut_fel", "Schemafel i exporten")):
        show(title, Counter(re.sub(r"\d+", "*", text)[:150] for text in parts(rows, column, " | ")), 10)
    show("Varningar vid importen",
         Counter(re.sub(r"'[^']*'|”[^”]*”|\d+", "*", text)[:110] for text in parts(rows, "varn_text", " | ")), 15)

    errors: Counter = Counter()
    for text in parts(rows, "fel_grupper", " || "):
        if match := re.match(r"(\d+)x (.*)", text, re.DOTALL):
            errors[match[2]] += int(match[1])
    show("Fel i Kontrollera planen", errors, 20)
    print(f"Planer utan fel i Kontrollera planen: "
          f"{sum(not row.get('fel_grupper') and not row.get('undantag') for row in rows)}")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rows: list[dict] = []
    for name in sys.argv[1:]:
        with Path(name).open(encoding="utf-8", newline="") as handle:
            rows += csv.DictReader(handle, delimiter=";")
    summarize(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
