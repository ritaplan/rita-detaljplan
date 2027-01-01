# Utveckling – Rita Detaljplan

För dig som vill köra koden, testerna eller bidra. Se även [CONTRIBUTING](../CONTRIBUTING.md).

## Utveckling

Kräver QGIS 4.x (testat med 4.2.2). Kodlistorna genereras från `spec/` med vanlig Python:

```
python tools/generate_codelists.py       # kodlistor från spec/
python tools/update_bundled_catalog.py   # ny kopia av planbestämmelsekatalogen (kräver nätverk)
```

Kör testerna med QGIS egen Python (sätt `QGIS_ROOT` om QGIS ligger någon annanstans):

```
tests\run_tests.bat
```

På GitHub körs alla tester i QGIS på Linux vid varje pull request och varje ändring i `main` (arbetsflödet
`.github/workflows/tester.yml`). `tests/run_tests.py` kör modulerna var för sig, flera samtidigt, och går också att använda
lokalt. QGIS-versionen står i `tests/miljo.yml`.

Installera pluginet i din QGIS-profil under utveckling (skapar en länk, ändrar inget annat):

```
powershell -File tools\install_dev.ps1
```

Starta om QGIS och aktivera **Rita Detaljplan** under *Tillägg → Hantera tillägg*.

Bygg installationspaketet (zip-filen som läggs på GitHub Releases) med:

```
python tools/build_zip.py     # skapar dist/rita_detaljplan-<version>.zip
```

Versionen läses ur `rita_detaljplan/metadata.txt`. Så gör du en ny version: uppdatera `version` där och i
[CHANGELOG](../CHANGELOG.md), kör testerna, bygg zip-filen, generera pluginkällan (`python tools/build_plugins_xml.py`,
skriver `plugins.xml` som checkas in med versionen), tagga (`git tag v0.1.0`) och lägg zip-filen på en Release. När
releasen publiceras lägger arbetsflödet `.github/workflows/release-assets.yml` dit kontrollsumman och materiallistan,
efter att ha kontrollerat att zip-filens innehåll är detsamma som taggens; se efter i Actions att det blev grönt (det kan
köras om för hand med taggen). Bygg därför zip-filen ur en ren, incheckad arbetskopia. Materiallistan kan också göras
lokalt med `python tools/build_sbom.py`; skriptet stoppar om koden fått ett beroende som inte är listat, och då
uppdateras listan och [säkerhetsbeskrivningen](sakerhet.md) medvetet. Rättar releasen ett säkerhetsfel, ange det under
rubriken *Säkerhet* i ändringsloggen.
`plugins.xml` är det QGIS pluginhanterare läser när repot används som pluginkälla (se [README](../README.md)); den pekar
på zip-filen i Releasen, så skapa Releasen direkt efter att du pushat.

En kandidat till en version (release candidate) får numret `1.0.0-rc1`, sedan `1.0.0-rc2` och så vidare, med samma gång som
ovan och taggen `v1.0.0-rc1`. QGIS sorterar dem före `1.0.0`. Låt `experimental=True` stå kvar i `metadata.txt` för en
kandidat.

Exempellayouternas mallar (`rita_detaljplan/data/layouts/plankarta-<format>-<riktning>.qpt`, A1–A4 liggande och stående)
byggs ur A2-mallen `tools/layouts/plankarta-a2-liggande-original.qpt`, en plankarta ritad i QGIS layoutläge. Ändra i
den (i layoutläget, *Spara som mall*) och bygg om med QGIS egen Python:

```
python-qgis tools/build_layouts.py     # skriver de åtta mallarna; checka in dem
```

## Prova importen med riktiga planer

Inför en ny version går det att läsa in många publicerade planer på en gång och se om något blivit sämre. Lägg planerna
(Lantmäteriets JSON, en fil per plan, till exempel hämtade ur NGP) i en mapp utanför repot och kör:

```
set QT_QPA_PLATFORM=offscreen
"C:\Program Files\QGIS 4.2.2\bin\python-qgis.bat" tools\prova_ngp_import.py C:\planer resultat.csv
python tools\sammanstall_ngp_import.py resultat.csv
```

Varje plan läses in i en ny detaljplan, kontrolleras och exporteras igen, och exporten jämförs med Lantmäteriets schema.
Lägg till `--del 1/4` … `--del 4/4` i var sitt fönster, med var sin resultatfil, om planerna är många, och summera alla
filerna tillsammans. Checka inte in planerna eller resultaten.

## Struktur

```
rita_detaljplan/       pluginet (det som installeras)
  controller.py       håller reglerna igång medan man ritar (hierarki, session, tilldelning)
  core/               logik utan GUI: model, codelists (genererad), geopackage, project, symbology, rules,
                      assignments (tilldela bestämmelser), catalog + bestammelse + rows (ren Python), catalog_store
  icons/              ikoner (SVG). Samma fil i ljust och mörkt tema: teckningen har en vit kant bakom sig
  data/               medföljande kopia av planbestämmelsekatalogen och stilbiblioteket, exempellayouterna (layouts/)
  gui/                dialoger och kartverktyg; alla dialoger ärver DialogWindow i dialog_window.py (hjälplagren: import_dialog.py, importen i core/importer.py)
  planbeskrivning/    Tagga planbeskrivning (se nedan)
spec/                 Lantmäteriets scheman (källa till kodlistor och konformitetstester)
tools/                generatorer och utvecklingsskript
tests/                enhetstester (spec-konformitet + QGIS-funktionstester); PREMIS 3.0-schemat (`rita_detaljplan/data/schemas/premis-v3-0.xsd`) är Library of
                      Congress PREMIS 3.0-schema, oförändrat, och används för att validera arkivpaketet (kräver lxml)
```

### Tagga planbeskrivning

Knappen *Tagga planbeskrivning* öppnar programmet i `rita_detaljplan/planbeskrivning/`, som taggar planbeskrivningar
(Word) enligt BFS 2020:8 och Lantmäteriets Planbeskrivning 2.0:

```
planbeskrivning/
  pbkarna/            kärnan, ren Python (ingen Qt, ingen QGIS): taggar och XML-del (planbeskrivning.py), läsa och
                      tagga .docx (planbeskrivning_docx.py), kontroll mot BFS 2020:8, läsa en plan ur GeoPackage/
                      QGIS-projekt (plankarta.py, geometri.py), utbytesfil (utbyte.py)
  pbapp/              fönstret: session.py (logiken utan Qt), pages.py (de fyra stegen), theme.py, widgets.py, main.py
    qt/               Qt-importer: PyQt6 via qgis.PyQt i QGIS, PySide6 fristående
gui/planbeskrivning_host.py   QgisHost: ger programmet den aktiva planen och tar emot syfte och motiv
```

Programmet går också att köra fristående, utan QGIS (med PySide6 installerat, `pip install PySide6`):

```
python -m rita_detaljplan.planbeskrivning [planbeskrivning.docx] [plan.qgz | plan.gpkg | leverans.json]
python tools/skapa_exempel.py      # exemplet kv. Lärkan i exempel/ (knappen Öppna exemplet i fristående läge)
```

Plankartan kan vara ett QGIS-projekt (`.qgz`/`.qgs`), en GeoPackage (`.gpkg`) eller en leverans i Lantmäteriets JSON-format
(`.json`, detaljplan 4.1, samma fil som *Spara som JSON-fil* skriver, eller en från ett annat verktyg). Läsarna finns i
`pbkarna/plankarta.py` (`read_json`) och `pbkarna/geometri.py` (`read_karta_json`). Leveransen har inga beteckningar
(e1, a1 …), så bestämmelserna matchas mot planbeskrivningen på sin text, inte på beteckningen.

Testerna (`tests/test_planbeskrivning*.py`) körs med resten av sviten. Kärnans och fönstrets tester behöver inte QGIS
men körs då med PySide6. Den klickbara skissen av gränssnittet finns i `docs/planbeskrivning-skiss.html`.

## Speglade filer mellan Rita Detaljplan och Rita Översiktsplan

Några moduler finns i båda pluginen med nästan samma innehåll (arkivpaketet, NGP-klienten, dialogerna för leverans och
inställningar m.fl.). `python tools/check_mirror.py` jämför dem (efter att pluginens namn bytts mot ett gemensamt) med
skillnaderna som godkändes sist (`tools/mirror_baseline.json`) och säger till om bara den ena ändrats. Ändra båda, kör
med `--show` för att se skillnaderna och sedan med `--update` för att godkänna nuläget. Rita Översiktsplan ska ligga i
`../rita-oversiktsplan` (eller anges med `--other`).

**Varför det inte finns en gemensam kärna (beslut 2026-11-01).** De 11 speglade filerna är ungefär 1 900 rader av
35 000 och ändras sällan, och `check_mirror.py` fångar redan om den ena glider ifrån den andra. En gemensam kärna
(eget paket som läggs in i varje zip, med relativa importer så att pluginen inte krockar) kostar mer än den sparar.
Byt till en kärna om ett tredje plugin tillkommer, om de speglade filerna börjar ändras ofta eller om skillnaderna växer.
Förarbetet, att göra skillnaderna till inställningar, har inte gjorts.

## Datamodellen och NGP

Leveransen till NGP är JSON (GeoJSON-baserad `FeatureCollection`, mediatyp
`application/vnd.lm.detaljplan.v4+json`) via Lantmäteriets uppdaterings-API: registrera mottagning →
registrera förändringar → ladda upp domänobjekt → vänta på asynkron validering. Verifieringsmiljö:
`api-ver.lantmateriet.se`. Se `spec/` för scheman och API-beskrivning.

Testerna i `tests/test_spec_conformance.py` kontrollerar att modellens fält finns i schemat, att
obligatoriska fält är markerade och att kodlistorna är aktuella.

## Vägkarta

1. ✅ Skelett, datamodell, "Ny detaljplan"
2. ✅ Bestämmelseväljare mot Boverkets planbestämmelsekatalog (öppna data, UUID och formuleringar)
3. ✅ Validering enligt DP-Krav och DP-regler (stoppande fel och varningar)
4. ✅ Export till NGP-JSON (`detaljplan-4.1`) + mot schemat
5. ✅ Uppladdning till NGP (VER) med statusuppföljning och valideringsrapport (overifierad mot NGP)
6. ✅ Teckenförklaring som verktyg i layoutläget (plankartemallen gör användaren själv)
7. ✅ 3D (kropp och yta med höjdvärde, schema 11)
8. ⬜ Ändringsplaner, 3D-vy i QGIS
