"""Kontrollsumman och materiallistan till en release, gjorda för zip-filen som faktiskt ligger på releasen.

    python tools/release_assets.py --source <taggens källkod> --zip <releasens zip> --ut <mapp>

Zip-filen byggs på underhållarens dator. Komprimeringen kan skilja mellan datorer (zlib-versionen), så själva filen
jämförs inte byte för byte. I stället byggs en zip ur taggens källkod och innehållet jämförs fil för fil (namn,
CRC-32 och storlek). Stämmer allt skrivs ``<zip>.sha256`` och ``<plugin>-<version>.sbom.cdx.json`` i ``--ut``, med
kontrollsumman för releasens zip-fil. Stämmer det inte avbryts skriptet: då är zip-filen inte byggd ur taggen.

Används av arbetsflödet ``.github/workflows/release-assets.yml``. Ingen QGIS behövs.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import build_sbom
import build_zip


def fingerprint(path: Path) -> dict[str, tuple[int, int]]:
    with zipfile.ZipFile(path) as archive:
        return {info.filename: (info.CRC, info.file_size) for info in archive.infolist()}


def differences(built: Path, released: Path) -> list[str]:
    a, b = fingerprint(built), fingerprint(released)
    return ([f"saknas i releasen: {name}" for name in sorted(a.keys() - b.keys())]
            + [f"finns bara i releasen: {name}" for name in sorted(b.keys() - a.keys())]
            + [f"annat innehåll: {name}" for name in sorted(a.keys() & b.keys()) if a[name] != b[name]])


def make(source: Path, released: Path, out: Path) -> list[Path]:
    version = build_zip.version(source)
    expected = f"{build_zip.PLUGIN}-{version}.zip"
    if released.name != expected:
        raise SystemExit(f"Releasens zip-fil heter {released.name}, men taggen är version {version} ({expected}).")
    with tempfile.TemporaryDirectory() as folder:
        problems = differences(build_zip.build(source, Path(folder)), released)
    if problems:
        raise SystemExit("Zip-filen på releasen är inte byggd ur taggen:\n  " + "\n  ".join(problems))
    out.mkdir(parents=True, exist_ok=True)
    sums = out / f"{released.name}.sha256"
    sums.write_text(f"{build_sbom.sha256(released)}  {released.name}\n", encoding="utf-8", newline="\n")
    sbom = out / f"{build_zip.PLUGIN}-{version}.sbom.cdx.json"
    sbom.write_text(json.dumps(build_sbom.build_sbom(source, released), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8", newline="\n")
    return [sums, sbom]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", type=Path, required=True, help="taggens källkod (repots rot)")
    parser.add_argument("--zip", type=Path, required=True, help="zip-filen som ligger på releasen")
    parser.add_argument("--ut", type=Path, required=True, help="mappen där filerna skrivs")
    args = parser.parse_args(argv)
    for path in make(args.source.resolve(), args.zip.resolve(), args.ut):
        print(f"Skapade {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
