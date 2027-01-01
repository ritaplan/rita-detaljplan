"""Kör testmodulerna var för sig, flera samtidigt. Används av arbetsflödet .github/workflows/tester.yml, men går också
att köra för hand med QGIS egen Python:

    python-qgis tests/run_tests.py                  # alla moduler
    python-qgis tests/run_tests.py test_ngp test_rules
    python-qgis tests/run_tests.py --del 1/3        # den första av tre delar (GitHub delar upp testerna på flera datorer)

Varje modul får en egen process, eftersom flera QGIS-moduler i samma process kan krascha varandra. Den får också en egen
tom hemmapp, så att de inte delar QGIS-profil, och en egen mapp för tillfälliga filer: annars misslyckas QGIS då och då med
att spara ett projekt ("Unable to perform zip") när flera processer sparar samtidigt i samma mapp. Processen avslutas direkt när testerna är klara: QGIS kan krascha när det
stängs ner, och det säger inget om pluginet. En krasch *under* testerna räknas däremot som ett fel, liksom en modul som
fastnar (t.ex. i en dialogruta) eller som inte innehåller några tester.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

TESTS = Path(__file__).resolve().parent
TIMEOUT = 15 * 60  # sekunder per modul


def run_module(name: str) -> None:
    """Körs i den egna processen: testerna i en modul, och sedan slut utan att QGIS stängs ner."""
    import faulthandler
    import unittest

    faulthandler.enable()
    faulthandler.dump_traceback_later(TIMEOUT, exit=True)  # visar var testet har fastnat
    sys.path[:0] = [str(TESTS), str(TESTS.parent)]  # som när "-m unittest discover -s tests" körs från repots rot
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromName(name))
    if not result.testsRun:
        print("Modulen innehåller inga tester", file=sys.stderr)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if result.testsRun and result.wasSuccessful() else 1)


def start(name: str) -> tuple[int, float, str]:
    """(returkod, sekunder, utskrift) för en modul."""
    began = time.monotonic()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8", "HOME": home,
               "QGIS_CUSTOM_CONFIG_PATH": home, "TMPDIR": home, "TEMP": home, "TMP": home}
        done = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--modul", name], cwd=TESTS.parent, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    return done.returncode, time.monotonic() - began, done.stdout


def choose(names: list[str], part: str) -> list[str]:
    """Modulerna i del ``i/n``: de största filerna tar längst tid och delas ut först, så att delarna blir ungefär lika stora."""
    index, _, count = part.partition("/")
    if not (index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count)):
        raise SystemExit(f"Ogiltig del: {part!r} (förväntar t.ex. 1/3)")
    ordered = sorted(names, key=lambda name: (-(TESTS / f"{name}.py").stat().st_size, name))
    return ordered[int(index) - 1::int(count)]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("moduler", nargs="*", help="t.ex. test_ngp (alla om inget anges)")
    parser.add_argument("--del", dest="part", default="1/1", help="vilken del som körs, t.ex. 1/3")
    parser.add_argument("--samtidigt", type=int, default=os.cpu_count() or 1, help="antal moduler samtidigt")
    parser.add_argument("--modul", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.modul:
        run_module(args.modul)
    names = choose([name.removesuffix(".py") for name in args.moduler] or [path.stem for path in TESTS.glob("test_*.py")],
                   args.part)
    failed = []
    with ThreadPoolExecutor(args.samtidigt) as pool:
        running = {pool.submit(start, name): name for name in names}
        for future in as_completed(running):
            name, (code, seconds, output) = running[future], future.result()
            summary = next((line for line in reversed(output.splitlines()) if line.startswith(("OK", "FAILED"))), "")
            print(f"{'OK ' if code == 0 else 'FEL'} {name} ({seconds:.0f} s) {summary}", flush=True)
            if code:
                failed.append(name)
                print(f"{output}\n{name}: avslutades med kod {code}\n", flush=True)
    print(f"\n{len(names) - len(failed)} av {len(names)} moduler gick igenom." + (f" Fel i: {', '.join(sorted(failed))}" if failed
                                                                                  else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
