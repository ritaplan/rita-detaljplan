# Leverans och export

Klicka på <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;**Leverans och export** (pilen uppåt). Dialogen har fem val:

- <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;**Leverera till NGP** – skickar planen till Nationella geodataplattformen.
- <img src="../../rita_detaljplan/icons/file_json.svg" width="18" alt="">&nbsp;**Spara som JSON-fil** – sparar leveransen som en fil.
- <img src="../../rita_detaljplan/icons/archive.svg" width="18" alt="">&nbsp;**Skapa arkivpaket** – se [Arkivpaket](arkivpaket.md). Det levererar ingenting till NGP.
- <img src="../../rita_detaljplan/icons/plan.svg" width="18" alt="">&nbsp;**Spara planområdesgränsen** – bara gränsen, som Shape eller DXF. Se [Planområdesgränsen till Lantmäteriet](#planområdesgränsen-till-lantmäteriet).
- <img src="../../rita_detaljplan/icons/export_dxf.svg" width="18" alt="">&nbsp;**Spara plankartan som DXF** – för CAD-program. Se [Plankartan som DXF](#plankartan-som-dxf).

**Har planen fel** frågar pluginet innan den levereras till NGP eller läggs i ett arkivpaket. Välj **Kontrollera planen** för att se och rätta
felen (se [Kontrollera planen](kontrollera.md)), eller fortsätt ändå. Har planen bara varningar kommer ingen fråga.

[![Film: Leverans och export (2 min)](https://ritaplan.xyz/film/detaljplan/leverans-och-export.jpg)](https://ritaplan.xyz/film/detaljplan/leverans-och-export.mp4)

<!-- BILD: leverans-och-export.png | Dialogen Leverans och export med de fem valen -->

> **Avsluta och spara redigeringen** innan du levererar.

## Spara som JSON-fil

1. Välj <img src="../../rita_detaljplan/icons/file_json.svg" width="18" alt="">&nbsp;**Spara som JSON-fil**.
2. Ska filen levereras till NGP, till exempel via ett annat program, kryssar du i **Filen ska levereras till NGP på annat sätt**. Då blir nästa
   ändring av planen en [ny version](#leverera-en-ändrad-plan-igen). Lämna det tomt om filen bara ska granskas.
   Har planen fel frågar pluginet först.
3. Välj var filen ska sparas.

Filen följer Lantmäteriets format för detaljplan 4.1 (`application/vnd.lm.detaljplan.v4+json`). Den kan till exempel
skickas för granskning eller laddas upp på annat sätt.

Vid exporten

- delas multigeometrier upp i en post per del,
- räknas kopplingen mellan egenskap och användning (`reglerarAnvandningsbestammelse`) fram ur geometrin,
- följer hjälplagren och pluginets egna kolumner inte med,
- skrivs koordinaterna som [öst, nord] med millimeters precision.

> Filen kontrolleras mot Lantmäteriets schema i pluginets tester, men har ännu inte provats i NGP:s
> verifieringsmiljö. Kontrollera i första hand koordinatordningen och ringarnas riktning där.

## Leverera till NGP

> **Kräver producentbehörighet** hos Lantmäteriet. Leveransen är byggd efter Lantmäteriets specifikation men har
> **inte provats mot Lantmäteriets riktiga miljö**. Se [Kända begränsningar](../kanda-begransningar.md).

### Ställ in leveransen första gången

1. Öppna inställningarna med **Inställningar…** i dialogen <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;*Leverans och export*, eller via
   **Rita Detaljplan → <img src="../../rita_detaljplan/icons/install.svg" width="18" alt="">&nbsp;Inställning anslutning NGP…**. Dialogen har tre flikar: **Produktion**, **Verifiering** och
   **Sökning**, var och en med egna adresser och egen nyckel.
2. Välj överst vilken miljö **leveransen går till**: *Verifiering* eller *Produktion*. Börja med *Verifiering*.
3. Välj eller skapa en **autentiseringskonfiguration** av typen *Grundläggande autentisering*, med nyckel och
   hemlighet från Lantmäteriets API-portal, på fliken för den miljön. Uppgifterna sparas i QGIS
   autentiseringsdatabas, inte av pluginet. Leverans kräver en nyckel med producentbehörighet.
4. Klicka på **Kontrollera anslutningen**. Pluginet loggar in och ber tjänsten om hälsan, och fliken visar en grön
   prick (aktiv) eller en röd (med förklaring). **Kontrollera alla** prövar alla flikar som har en nyckel.
5. Vill du i databashanteraren kunna se om planerna finns i NGP använder du fliken **Sökning**. Välj där din
   konsumentnyckel för datamängden Detaljplan och vilken miljö du frågar i (se
   [Se om planen finns i NGP](lagring.md#se-om-planen-finns-i-ngp)).

<!-- BILD: ngp-installningar.png | Inställning anslutning NGP med flikarna Produktion, Verifiering och Sökning -->

Dialogen <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;*Leverans och export* öppnas alltid, även innan inställningarna är gjorda. Då är *Leverera till NGP*
avstängt med en förklaring, men <img src="../../rita_detaljplan/icons/file_json.svg" width="18" alt="">&nbsp;*Spara som JSON-fil* fungerar.

### Leverera

1. Välj <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;**Leverera till NGP**.
2. Kontrollera **miljön** och **kommunkoden** (hämtas från planens kommun).
3. Levererar du till **Produktion** måste du kryssa i *Jag förstår att en godkänd plan publiceras i
   produktionsmiljön*.
4. Starta leveransen. Har planen fel frågar pluginet först, eftersom fel stoppar leveransen hos NGP.

Leveransen körs i bakgrunden. Pluginet registrerar en mottagning, laddar upp planen, väntar på Lantmäteriets
validering och visar sedan status och valideringsrapport.

**Får planen valideringsfel** rättar du felen och levererar igen. Planen laddas då upp på samma mottagning.

### Leverera en ändrad plan igen

Har planen levererats förut levererar du den på samma sätt. Den nya leveransen ersätter den förra i NGP, eftersom planen har samma
identitet.

Dialogen visar vilken version planen får och hur många bestämmelser som är nya, ändrade och borttagna sedan förra leveransen. Planen och
det som har ändrats får nästa versionsnummer och ett nytt datum. Det som är oförändrat behåller sina. Är inget ändrat är versionen densamma.

Pluginet vet att planen är levererad när

- den har levererats härifrån till *Produktion* (leveranser till *Verifiering* räknas inte),
- du har sparat den som JSON-fil och kryssat i **Filen ska levereras till NGP på annat sätt**, eller
- den är [importerad](#importera-en-leverans) som *Samma plan (ändring av detaljplan)*.

Uppgiften ligger i planen, också i databasen, så den följer med till kollegor och kopior. Är planen levererad med ett annat program, eller med
en äldre version av pluginet, importerar du den levererade filen som *Samma plan* och gör ändringen i den.

> Lantmäteriets specifikation säger inte när versionsnumret ska höjas. Att en ny leverans ersätter den förra står där, men det är inte provat
> mot NGP.

## Planområdesgränsen till Lantmäteriet

När planen har fått laga kraft vill Lantmäteriet ha planområdesgränsen som en egen fil, i Shape, DXF eller DWG. Det står i deras
[leveransinstruktion för digitala planleveranser](https://www.lantmateriet.se/globalassets/blanketter/leveransinstruktioner-for-digitala-planleveranser.pdf).
Pluginet sparar den som Shape eller DXF.

1. Välj <img src="../../rita_detaljplan/icons/plan.svg" width="18" alt="">&nbsp;**Spara planområdesgränsen** i dialogen.
2. Välj format, **Shape** eller **DXF**, och var filen ska sparas.
3. Skicka filen till Lantmäteriet tillsammans med de andra handlingarna. Skriv i mejlet vilket koordinatsystem planen har. Meddelandet
   efter exporten säger vilket det är.

| Format | Innehåll |
|---|---|
| **Shape** | Planområdet som en yta. Attributet *TYP* är DETALJPLANEGRÄNS, och planens namn och beteckning följer med. Skicka **alla filerna** (.shp, .shx, .dbf, .prj och .cpg), gärna i en zip. |
| **DXF** | Gränsen som slutna linjer på lagret *DETALJPLANEGRÄNS*. Har planområdet ett hål eller flera delar blir det en linje för varje. |

Inget annat ur planen följer med, eftersom Lantmäteriet bara vill ha själva gränsen.

> Instruktionen säger att gränsen ska heta DETALJPLANEGRÄNS, men inte om den ska vara en linje eller en yta, eller var namnet ska stå i en
> Shape. Filerna är inte provade hos Lantmäteriet. Är planområdesgränsen utflyttad på plankartan ska avståndet anges i mejlet.

## Plankartan som DXF

Välj <img src="../../rita_detaljplan/icons/export_dxf.svg" width="18" alt="">&nbsp;**Spara plankartan som DXF** när någon behöver plankartan i AutoCAD eller ett annat CAD-program. Det är samma export som
i menyn. Vad som följer med och hur kartan visas rätt står under
[Exportera plankartan till DXF](teckenforklaring.md#exportera-plankartan-till-dxf).

## Importera en leverans

Har du en plan i Lantmäteriets JSON-format, till exempel från ett annat verktyg som ArcGIS Pro, kan du skapa en ny
plan från den i stället för att rita.

1. Välj **Rita Detaljplan → <img src="../../rita_detaljplan/icons/import_plan.svg" width="18" alt="">&nbsp;Importera leverans (JSON)…**. Valet finns bara i menyn.
2. Välj filen.
3. Kommun och planbeteckning föreslås från filen, och koordinatsystemet som filen anger (`koordinatsystemPlan`) är
   förvalt. Välj mapp och, vid behov, ett annat koordinatsystem som för en [ny plan](kom-igang.md#skapa-en-ny-plan).
4. Välj under **Importera som** om det är *Samma plan (ändring av detaljplan)* eller *Ny detaljplan (filen är underlag)*.
5. Spara planen med <img src="../../rita_detaljplan/icons/stop.svg" width="18" alt="">&nbsp;**disketten** när importen är klar. Den sparas inte automatiskt.

Planområdet, användnings- och egenskapsytorna med bestämmelser, besluten och handlingarna kommer med.

**Planens identitet.** Planen och bestämmelserna behåller identiteten och versionen från filen, så att planen är samma plan i NGP när du
levererar den igen. Väljer du *Ny detaljplan* i steg 4 får de nya, och planen blir en egen plan.

**Planer som har ändrats** har flera beslut. Alla kommer med, och varje bestämmelse hör till samma beslut som i filen. Du ser dem under
[Planens uppgifter → Beslut](planens-uppgifter.md#avsnittet-beslut).

**Koordinatsystem.** Väljer du ett annat koordinatsystem än det filen anger räknas hela planen om till det du valde (den
ligger kvar på samma plats på marken, bara koordinaterna ändras), och meddelandet efter importen säger det. Anger filen
inget koordinatsystem läggs koordinaterna in som de är i det du valde, så välj då det planen är ritad i. Höjder
påverkas inte av omräkningen.

Bestämmelser som inte finns i den laddade planbestämmelsekatalogen kan inte läsas in. Ytan skapas ändå, men utan just
den bestämmelsen, och meddelandefältet listar vad som hoppades över.

**Planer från andra verktyg.** Importen är provad med 300 publicerade planer ur NGP, från alla kommuner som har planer
där. En antagen plan följer inte alltid de regler pluginet har när du ritar själv. En egenskapsyta får därför gå över
gränsen mellan kvartersmark och allmän plats, bara någon av användningarna under har bestämmelsens form. En bestämmelse
som ändå inte följer reglerna, till exempel en bestämmelse för allmän plats på kvartersmark eller en där ett värde
saknas, behålls som den står i filen. Den visas i importrapporten som *Behölls som den är* med skälet, och <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;*Kontrollera
planen* visar felet. Samma bestämmelse två gånger på samma mark läses in en gång, och ett tomt beslut i filen hoppas
över. Filen får börja med en BOM.

**Planer gjorda med en äldre katalog.** Pluginet har med hela katalogen, så en leverans med bestämmelser som sedan
dess har upphört läses in, också de från före 2020-10-01. Vilket lager en bestämmelse hamnar i avgörs av ytan och typen
i filen: användningsbestämmelser i användningsytor, egenskapsbestämmelser i egenskapsytor, egenskapslinjer eller
egenskapspunkter.

Katalogen säger själv vilken bestämmelse som ersätter en upphörd. Har en gammal bestämmelse **exakt en efterträdare** i
dagens katalog, efter att ha följt hänvisningarna hela vägen, får den importerade bestämmelsen den: den visas som en
vanlig bestämmelse med beteckning på kartan och en plats i teckenförklaringen, och levereras med en referens som finns i
dagens katalog. Filens text ändras inte. Är efterträdaren en fritextbestämmelse blir filens text värdet, och är den en
bestämmelse för äldre bestämmelser (*… är angiven som [äldre bestämmelse]*) blir filens text värdet och orsaken
*eftersom planen är gjord med en äldre planbestämmelsekatalog*. Tal som filen har följer med efter namn, och
våningsantal skrivs som romerska siffror på kartan.

Har den gamla bestämmelsen **flera tänkbara efterträdare**, eller ingen, väljer pluginet ingen av dem, eftersom en gissning
kan ändra vad planen säger. Bestämmelsen behålls då som den är: den gamla katalogreferensen och filens egen text och
värden. Den får en beteckning av sitt värde om den har ett tal, annars en reservbeteckning (ö1, ö2 …), så att ytan
visar att den har en bestämmelse. En äldre grafisk bestämmelse som behålls ritas ändå med dagens symbol, om det är samma teckning: prickmark
(*Prickmark* och *Skyddsområde*), korsmark (*Korsmark* och *Mark där uthus o dyl undantagsvis får uppföras*), ringmark
(*Marken får byggas under/över med körbart bjälklag*) och utfartsförbud. Posten, referensen och texten ändras inte, bara
hur ytan eller linjen ritas. En blandad teckning, till exempel punkt- och ringprickning, har ingen enskild motsvarighet
och ritas inte om.

Vet du vilken post som avses kan du ta bort bestämmelsen och lägga till rätt post med
bestämmelseväljaren.

**Administrativa bestämmelser** (till exempel genomförandetiden eller markreservat) läses också in. De får en egen
egenskapsyta med bestämmelsens text, värde, motiv och gamla katalogreferens, och levereras tillbaka som
administrativa bestämmelser. Vilka användningar de reglerar räknas ut på nytt ur geometrin. Ett undantag är den äldre
administrativa genomförandetiden (”Genomförandetiden är 5 år”): den står redan i planens uppgifter (beslutsinformationen)
och skulle visas två gånger i teckenförklaringen, så den läggs inte som egen bestämmelse. Saknar planens uppgifter
genomförandetid förs värdet dit (5 år blir 60 månader); skiljer de sig åt gäller planens uppgift och rapporten varnar.

**Importrapporten.** När importen är klar öppnas en rapport som visar hur översättningen gjordes, bestämmelse för
bestämmelse: vad bestämmelsen hette och sa i filen, vad den blev i planen (katalogkod och beteckning på kartan), på vilken
sorts yta, hur många ytor den ligger på och hur det gjordes. Varje rad har ett av sex utfall: *fanns i dagens katalog*,
*bytt mot efterträdare* (med de värden som fylldes i), *behölls som den är* (med skälet, till exempel att katalogen pekar
ut flera efterträdare), *administrativ*, *ingår i planens uppgifter* (genomförandetiden, se ovan) och *hoppades över* (med skälet). Rapporten visar också koordinatsystemet och
eventuella omräkningar och varningar. Du kan filtrera på utfall, kopiera rapporten som text eller spara den som en
CSV-fil (semikolon, öppnas i Excel) och lägga den vid planhandlingarna.

Meddelandet efter importen säger hur många bestämmelser som fick en efterträdare (gammal och ny post), och hur många som
behölls utan översättning och vilka de var. I valideringen
visas en varning per text. Leveransen stoppas inte av dem, men Lantmäteriet avgör vid leverans om de godtas.

Ytor, linjer och punkter i flera delar (*multiyta*, *multilinje* och *multipunkt*) läses in. NGP tar inte emot sådana i
en detaljplan, men filer från andra program kan innehålla dem. När planen exporteras från pluginet blir varje del en egen
geometri. En geometri som pluginet inte kan läsa hoppas över, och varningen säger vilken bestämmelse det var
(formuleringen och objektets identitet).

Har en linje eller punkt en **vertikal avgränsning**, till exempel ett utfartsförbud med *nedåt*, behålls den och följer
med när planen exporteras. Den får finnas på punkter, linjer och ytor (DP-0015). Höjdvärden kan pluginet bara spara på
ytor: har linjen eller punkten också ett höjdvärde säger importen att det inte lästes in.

Anger två bestämmelser av samma slag **olika värden på samma mark**, till exempel största byggnadsarea 25 % och 30 %,
varnar importen med formuleringarna, objektens identiteter och hur stor ytan är. Båda läses in: oftast är en av ytorna fel
i programmet filen kommer ifrån, och ska rättas där. Höjdavgränsningar som inte möts räknas inte, och bestämmelser som
reglerar olika saker (huvudbyggnad och komplementbyggnad) inte heller.

## Nästa steg

- [Teckenförklaring och plankarta](teckenforklaring.md)
- [Arkivpaket](arkivpaket.md)
