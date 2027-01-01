# Kom igång

Här installerar du pluginet, skapar din första plan och lär känna verktygsfälten.

[![Film: Kom igång, från installation till ett ritat planområde (2,5 min)](https://ritaplan.xyz/film/detaljplan/kom-igang.jpg)](https://ritaplan.xyz/film/detaljplan/kom-igang.mp4)

## Innan du börjar

- Du behöver **QGIS 4.0 eller senare**. Pluginet är testat med QGIS 4.4 på Windows 11 och Fedora 45.
- Pluginet är en tidig version. Läs [Kända begränsningar](../kanda-begransningar.md) innan du använder det i ett
  skarpt planärende.

## Installera pluginet

Du kan installera på två sätt. Det andra sättet gör att nya versioner syns direkt i QGIS.

> **Orden skiljer mellan versioner av QGIS.** I QGIS 4.4 heter menyn **Insticksmoduler** i stället för **Tillägg**, och tilläggen
> kallas insticksmoduler också i fönstret. Stegen är desamma.

### Alternativ 1: från en zip-fil

1. Ladda ned `rita_detaljplan-<version>.zip` från
   [Releases](https://github.com/ritaplan/rita-detaljplan/releases).
2. Starta QGIS och välj **Tillägg → Hantera och installera tillägg… → Installera från ZIP**.
3. Peka ut zip-filen och klicka på **Installera tillägg**.
4. Kontrollera under **Installerade** att *Rita Detaljplan* är ikryssat.

### Alternativ 2: som pluginkälla

1. Välj **Tillägg → Hantera och installera tillägg… → Inställningar**.
2. Klicka på **Lägg till…** längst ned, under listan med källor (*Centralkataloger med tillägg*, i QGIS 4.4 *Arkiv för insticksmoduler*).
3. Ange ett valfritt namn och den här adressen:
   `https://raw.githubusercontent.com/ritaplan/rita-detaljplan/main/plugins.xml`
4. Kryssa i **Visa även experimentella tillägg**.
5. Gå till **Alla**, sök på *Rita Detaljplan* och klicka på **Installera experimentell tillägg**.

<!-- BILD: installera-pluginkalla.png | Dialogen Hantera och installera tillägg, fliken Inställningar med pluginkällan tillagd -->

> **Uppdatera** genom att installera en nyare zip-fil på samma sätt, eller via pluginkällan.
> Hade du det äldre pluginet *Detaljplan NGP* (mappen `detaljplan_ngp`) ska du ta bort det.

När pluginet är installerat finns verktygsfältet **Rita Detaljplan** högst upp i QGIS och menyn **Rita Detaljplan**
bland QGIS menyer för tillägg.

## Skapa en ny plan

1. Välj **Rita Detaljplan → <img src="../../rita_detaljplan/icons/new.svg" width="18" alt="">&nbsp;Ny detaljplan…** eller klicka på ikonen *Ny detaljplan* i verktygsfältet.
2. Fyll i dialogen:
   - **Kommun** – välj i listan. Du kan skriva för att söka bland alla 290 kommuner.
   - **Planbeteckning** – används också som namn på filen.
   - **Lagras i** – *Lokal fil* (GeoPackage) eller *PostGIS-databas*. Välj GeoPackage om du är osäker.
     Se [Lagring och databaser](lagring.md).
   - **Mapp** – var QGIS-projektet sparas.
   - **Koordinatsystem** – SWEREF 99.
   - **Katalogversion** – vilken version av Boverkets planbestämmelsekatalog planen ritas med. Välj *Senaste* för en ny
     plan (se nedan).
   - **Digitaliseringsläge** – kryssa bara i om du digitaliserar en äldre plan (se nedan).
3. Klicka på **OK**.

<!-- BILD: ny-plan-dialog.png | Dialogen Ny detaljplan med kommun, planbeteckning och koordinatsystem ifyllda -->

Pluginet skapar planen och ett QGIS-projekt med snappning påslagen. Planens lager hamnar i en egen grupp i
lagerpanelen, med samma namn som planen. Andra lager som du redan har öppna, till exempel en grundkarta, ligger kvar
orörda.

**Hur projektfilen sparas:**

- Har den öppna kartan **aldrig sparats** (till exempel ett nystartat QGIS) sparas den som planens nya projektfil.
  Grundkartan och allt annat kommer då med i samma fil.
- Är kartan **redan sparad** under ett annat namn rörs den filen inte. Planens projektfil skapas då bredvid.

### Katalogversion

Boverkets planbestämmelsekatalog ändras över tid, och en plan ska ha bestämmelser som gällde när den påbörjades. Pluginet
har med hela katalogen, med alla bestämmelser som funnits, och **Katalogversion** väljer vilka som kan väljas när du
tilldelar bestämmelser: bara de som gällde den dagen. Versionerna är de som Boverket har publicerat sedan 2020-10-01
(2020-10-01, 2021-10-14, 2022-11-01, 2024-05-02 och 2025-12-01). *Senaste* är rätt för en ny plan.

Välj en äldre version när du arbetar vidare på en plan som påbörjades med en äldre katalog. Du kan byta version senare
under <img src="../../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;*Planens uppgifter*. Bytet ändrar inte bestämmelser som redan är satta: det styr bara vad som visas i listorna.

Före 2020-10-01 fanns bestämmelserna i en annan form, utan geometrityp, och går inte att välja i listorna. En plan från
den tiden digitaliserar du i stället med tolkningsbestämmelserna (se nedan).

### Digitalisera en äldre plan

Ska du föra över en äldre, analog plan till digital form kryssar du i **Jag digitaliserar en äldre plan**. Du kan
också slå på läget senare under <img src="../../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;*Planens uppgifter*.

I digitaliseringsläget:

- krävs inga motiv till planbestämmelserna,
- visas tolkningsbestämmelserna för äldre planer direkt när du tilldelar bestämmelser.

Läget gäller bara den planen och sparas i projektet.

> **Viktigt:** Slå av digitaliseringsläget innan du levererar en ny plan. NGP kräver motiv för planer som påbörjats
> efter 2021.

## Verktygsfälten

Pluginet har två verktygsfält. Knapparna visas som ikoner; håll muspekaren över en ikon för att se vad den gör.

<!-- BILD: verktygsfalt-oversikt.png | Det övre verktygsfältet Rita Detaljplan med sina grupper -->

### Det övre verktygsfältet

Knapparna ligger i grupper, med ett streck mellan. En knapp med en liten pil har fler verktyg: klicka på pilen för att se dem.

| Grupp | Knappar | Läs mer |
|---|---|---|
| **Plan** | <img src="../../rita_detaljplan/icons/new.svg" width="18" alt="">&nbsp;**Ny detaljplan**, <img src="../../rita_detaljplan/icons/open.svg" width="18" alt="">&nbsp;**Öppna** (en meny med fil, databas och senaste planer), <img src="../../rita_detaljplan/icons/database.svg" width="18" alt="">&nbsp;**Databashanteraren** (under pilen: <img src="../../rita_detaljplan/icons/checkout.svg" width="18" alt="">&nbsp;**Checka ut** / <img src="../../rita_detaljplan/icons/checkin.svg" width="18" alt="">&nbsp;**Checka in**) och <img src="../../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;**Planens uppgifter** | [Lagring](lagring.md), [Planens uppgifter](planens-uppgifter.md) |
| **Redigera** | <img src="../../rita_detaljplan/icons/start.svg" width="18" alt="">&nbsp;**Pennan** öppnar planlagren för redigering och byts då mot <img src="../../rita_detaljplan/icons/stop.svg" width="18" alt="">&nbsp;**disketten**, som avslutar och frågar om ändringarna ska sparas. <img src="../../rita_detaljplan/icons/undo.svg" width="18" alt="">&nbsp;**Ångra**, <img src="../../rita_detaljplan/icons/redo.svg" width="18" alt="">&nbsp;**Gör om**, <img src="../../rita_detaljplan/icons/select.svg" width="18" alt="">&nbsp;**Markera** och <img src="../../rita_detaljplan/icons/deselect.svg" width="18" alt="">&nbsp;**Avmarkera alla**. | [Rita planen](rita-planen.md) |
| **Rita** | <img src="../../rita_detaljplan/icons/plan.svg" width="18" alt="">&nbsp;Planområde, <img src="../../rita_detaljplan/icons/use.svg" width="18" alt="">&nbsp;användning, <img src="../../rita_detaljplan/icons/property.svg" width="18" alt="">&nbsp;egenskap (under pilen: <img src="../../rita_detaljplan/icons/property_secondary.svg" width="18" alt="">&nbsp;sekundär egenskap), <img src="../../rita_detaljplan/icons/line.svg" width="18" alt="">&nbsp;egenskapslinje, <img src="../../rita_detaljplan/icons/point.svg" width="18" alt="">&nbsp;egenskapspunkt, <img src="../../rita_detaljplan/icons/fill_use.svg" width="18" alt="">&nbsp;**Fyll användning**, <img src="../../rita_detaljplan/icons/fill_property.svg" width="18" alt="">&nbsp;**Fyll egenskap** och <img src="../../rita_detaljplan/icons/helper.svg" width="18" alt="">&nbsp;hjälplinje (under pilen: <img src="../../rita_detaljplan/icons/helper_area.svg" width="18" alt="">&nbsp;hjälpyta, <img src="../../rita_detaljplan/icons/helper_point.svg" width="18" alt="">&nbsp;hjälppunkt och <img src="../../rita_detaljplan/icons/import_geometry.svg" width="18" alt="">&nbsp;**Importera geometrier**) | [Rita planen](rita-planen.md) |
| **Bestämmelser** | <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Tilldela bestämmelser**, <img src="../../rita_detaljplan/icons/copy.svg" width="18" alt="">&nbsp;**Kopiera bestämmelser** och <img src="../../rita_detaljplan/icons/text.svg" width="18" alt="">&nbsp;**Text**, som flyttar en text (under pilen: <img src="../../rita_detaljplan/icons/labels.svg" width="18" alt="">&nbsp;**Dölj texter**) | [Bestämmelser](bestammelser.md) |
| **Leverera** | <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;**Kontrollera planen** (skölden, vars färg visar den senaste kontrollen), <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;**Leverans och export** och <img src="../../rita_detaljplan/icons/planbeskrivning.svg" width="18" alt="">&nbsp;**Tagga planbeskrivning** | [Kontrollera planen](kontrollera.md), [Leverans och export](leverera.md), [Tagga planbeskrivning](tagga-planbeskrivning.md) |
| **AI** | <img src="../../rita_detaljplan/icons/ai.svg" width="18" alt="">&nbsp;**AI-assistent** | [AI-assistenten](ai-assistent.md) |

Egenskap och hjälplager visar det verktyg du valde sist.

### Det flytande verktygsfältet

Ett andra verktygsfält flyter halvgenomskinligt längst ned i kartfönstret, ungefär som i ett CAD-program. Det syns bara
medan du redigerar. Du kan dölja det helt med **Rita Detaljplan → Rita Detaljplan – fler verktyg**.

<!-- BILD: flytande-verktygsfalt.png | Det flytande verktygsfältet längst ned i kartfönstret under redigering -->

Här finns:

- samma knappar som ovan: <img src="../../rita_detaljplan/icons/select.svg" width="18" alt="">&nbsp;**Markera**, <img src="../../rita_detaljplan/icons/deselect.svg" width="18" alt="">&nbsp;**Avmarkera alla**, <img src="../../rita_detaljplan/icons/text.svg" width="18" alt="">&nbsp;**Text**, <img src="../../rita_detaljplan/icons/labels.svg" width="18" alt="">&nbsp;**Dölj texter**, <img src="../../rita_detaljplan/icons/fill_use.svg" width="18" alt="">&nbsp;**Fyll användning** och
  <img src="../../rita_detaljplan/icons/fill_property.svg" width="18" alt="">&nbsp;**Fyll egenskap**,
- **Dela objekt**, **Lägg till hål**, **Slå ihop valda objekt** och **Brytpunkter**,
- **Trimma/Förläng objekt**,
- **Spårning**, **Parallell** och **Vinkelrätt** – samma knappar som i QGIS egna verktygsfält.

### Tangentbordsgenvägar

Alla pluginets verktyg går att styra från tangentbordet. Det gör att du kan växla mellan att rita, markera och sätta
planbestämmelser utan att flytta musen till verktygsfältet.

1. Öppna **Inställningar → Kortkommandon…** (*Settings → Keyboard Shortcuts*) i QGIS.
2. Skriv *Rita Detaljplan* i sökrutan. Där finns varje verktyg under namn som **Rita Detaljplan: Rita användningsområden**,
   **Rita Detaljplan: Planbestämmelser**, **Rita Detaljplan: Markera**, **Rita Detaljplan: Börja rita planbestämmelser** med
   flera.
3. Välj ett verktyg, klicka på **Ändra** och tryck den tangentkombination du vill ha.

Ett tryck gör samma sak som ett klick på knappen: ritverktyg och andra växlingsknappar slås på och av, och en knapp som är
grå (till exempel för att ingen plan är öppen) gör ingenting. Inga genvägar är förvalda, så inget krockar med QGIS egna
genvägar eller andra tillägg. Genvägarna sparas i din QGIS-profil. Undvik enkla bokstäver utan Ctrl, Alt eller Skift, som
också skrivs i formulär och tabeller i QGIS.

## Pluginets fönster

Alla fönster öppnas på samma ställe, mitt över kartan. Flytta ett fönster genom att dra i rubrikraden och ändra storleken
genom att dra i en kant. Fönstret öppnas lika stort nästa gång.

## Nästa steg

Fortsätt med [Rita planen](rita-planen.md).
