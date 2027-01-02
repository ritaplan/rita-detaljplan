# Ändringslogg

Formatet följer [Keep a Changelog](https://keepachangelog.com/sv/1.1.0/), versionsnumren [Semantic Versioning](https://semver.org/lang/sv/).

## [Ej utgivet]

### Rättat

- **En yta som når några centimeter in på en annan användning går att dela och ge bestämmelse**
  - Ritade du till exempel prickmark längs en gata och hamnade några centimeter in på gatan delades ytan inte mellan
    kvarteren, och bestämmelsen gick inte att lägga till. Nu klipps den smala remsan bort.
- **En rektangel med skriven bredd hamnar alltid på den sida av linjen där muspekaren är.** Var muspekaren nära en gräns
  kunde den hamna på andra sidan.

## [0.3.8] – skriv måtten direkt när du ritar

### Nytt

- **Skriv måtten direkt när du ritar**
  - En liten ruta vid muspekaren visar längd och vinkel. Skriv siffrorna, gå till nästa fält med Tab och sätt punkten med Enter.
  - Cirkeln har radie och rektangeln längd, vinkel och bredd. Rutan fungerar också med Flytta, Kopiera och Brytpunkter.
  - Måtten och låsen är QGIS egna, så panelen Avancerad digitalisering visar samma värden. Slår du på QGIS egen ruta visas den
    i stället, och inställningen läggs tillbaka när du slutar redigera.

### Ändrat

- **Panelen Avancerad digitalisering syns inte längre när du redigerar**
  - Funktionerna är på ändå. Vill du se panelen väljer du *Visa → Paneler → Avancerad digitalisering* i QGIS.
  - Stänger du av Avancerad digitalisering är den av tills du börjar redigera nästa gång.

### Rättat

- **Vanlig muspekare över raden med ritverktyg**, i stället för ritverktygets hårkors.
- **AI-assistenten tappar inte längre en fråga** när Python råkar städa minnet just som appen ansluter. Appen fick då aldrig något
  svar.
- **Inget pythonfel när du väljer ett ritverktyg efter att ha uppdaterat pluginet** utan att starta om QGIS.
- **Avancerad digitalisering slås inte längre på när du ritar i andra lager** utan att redigera en plan.

## [0.3.7] – ritverktyg med kortkommandon i kartans nederkant

### Nytt

- **Ritverktyg i kartans nederkant**
  - Raden ersätter det flytande verktygsfältet och har fler av QGIS verktyg: rektangel, cirkel, ellips, månghörning, kurva,
    flytta, kopiera, rotera, skala, omforma, fasa eller avrunda hörn, parallellförskjut, ta bort hål och mät.
  - Besläktade verktyg delar knapp, och knappen visar det du använde sist.
- **Kortkommandon för ritverktygen**
  - Varje verktyg visar sitt kortkommando i menyn, och du kan ändra det direkt där.
  - Verktygen får kortkommandon från början, till exempel `F` för Flytta. Tangenter som redan används lämnas i fred.

### Ändrat

- **Pluginet installeras bara från zip-filen**
  - Det går inte längre att installera eller uppdatera via pluginets adress (pluginkällan) i QGIS. Ladda ned zip-filen från
    GitHub och välj *Installera från ZIP*, också när du uppdaterar.
  - Ett plugin som redan är installerat fungerar som förut.

## [0.3.6] – färre knappar i verktygsfältet längst ned

### Ändrat

- **Det flytande verktygsfältet längst ned i kartan**
  - Fältet har nu bara verktygen som ändrar formen på det du har ritat, i tre grupper med streck mellan: Markera och Avmarkera
    alla, sedan Brytpunkter, Dela, Slå ihop, Lägg till hål och Trimma/Förläng, och sist Spårning, Parallell och Vinkelrätt.
  - Text, Dölj texter, Fyll användning och Fyll egenskap finns bara i det övre verktygsfältet.

## [0.3.5] – planområdesgräns och DXF i Leverans och export

### Nytt

- **Planområdesgränsen till Lantmäteriet**
  - Dialogen *Leverans och export* har fått valet **Spara planområdesgränsen**. Det sparar bara gränsen, som Shape eller DXF, med namnet
    DETALJPLANEGRÄNS som Lantmäteriet vill ha när planen har fått laga kraft.
  - En Shape innehåller planområdet som en yta, med planens namn och beteckning. En DXF innehåller gränsen som slutna linjer.
  - Meddelandet efteråt säger vilket koordinatsystem planen har och, för Shape, vilka filer som ska skickas med.
  - Filerna är inte provade hos Lantmäteriet.
- **Plankartan som DXF i samma dialog**
  - Exporten till DXF finns nu också i *Leverans och export*. Den är kvar i menyn.
- **Ytor av slutna gränser när en ritning importeras**
  - *Importera geometrier* har fått rutan **Gör ytor av slutna gränser**. En sluten linje, eller linjer som möts, blir en yta i
    *Hjälpytor*, som du sedan kan ge en bestämmelse. Förut blev de hjälplinjer, och ytan fick ritas om.
  - Rutan är ikryssad från början för DXF och DWG. Linjer som inte sluter någon yta blir hjälplinjer som förut.

### Ändrat

- **Planens kontroll i Leverans och export**
  - Rutan med kontrollen är borttagen ur dialogen. Har planen fel frågar pluginet i stället när du levererar den till NGP eller skapar ett
    arkivpaket. Du kan öppna *Kontrollera planen*, fortsätta ändå eller avbryta. Bara varningar ger ingen fråga.

### Rättat

- Texten om leveransen klipptes i *Leverans och export* när man kom tillbaka från inställningarna.
- Handboken säger nu vilka DWG-filer som går att importera, och rekommenderar DXF.
- Handbokens kapitel *Leverera planen* heter nu *Leverans och export*.

## [0.3.4] – exportera plankartan till DXF

### Nytt

- **Exportera plankartan till DXF**
  - Välj *Rita Detaljplan → Exportera plankartan till DXF…* i menyn. Filen är gjord för AutoCAD och andra CAD-program.
  - Kartan ser ut som i QGIS: gränsernas streck och bredd, användningarnas färger, prickmark, korsmark och ringprickad mark,
    utfartsförbud, stängsel, lutningspilar och beteckningar. QGIS egen DXF-export tappar det mesta av det.
  - Varje slags gräns, mönster och användning ligger på ett eget lager som börjar med *DP_*, och beteckningarna är texter som går
    att redigera.
  - Alla beteckningar följer med, även de som kartan döljer för att de krockar med en annan text. Teckenförklaringen, bestämmelsernas
    text, hjälplagren och grundkartan följer inte med.
  - Filen är provad i LibreCAD, men ännu inte i AutoCAD eller DWG TrueView. Handboken beskriver hur den visas rätt i CAD-programmen.

## [0.3.3] – säkrare uppgradering av en delad databas

### Rättat

- **Uppgraderingen av en delad databas är provad mot en riktig PostGIS-databas**
  - Ett schema från 0.2.23 med åtta planer uppgraderades utan att något i planerna ändrades.
  - Öppnade man ett sparat projekt direkt i QGIS, innan databasen var uppgraderad, gick planen att checka ut men inte att checka in igen.
    Nu uppgraderas databasen först. Har du inte rätt till det får du veta det innan planen checkas ut.
  - En plan som checkades ut med en äldre version går att checka in. Måste databasansvarig uppgradera först är din kopia och låset kvar.
  - Har någon lämnat en fråga öppen mot databasen ger uppgraderingen upp efter tio sekunder. Förut väntade QGIS utan gräns, och alla andra
    som läste planerna fick också vänta.
- **Databasen är nyare än pluginet**
  - Meddelandet säger att du ska uppdatera pluginet. Förut stod det att planen var för gammal och att du skulle skapa en ny.
  - En sådan plan går inte att checka ut eller in, så att det som den nyare versionen har lagt till inte försvinner.
- **Kortare felmeddelanden från databasen**
  - Bara databasens eget meddelande visas. Förut följde hela SQL-satsen med, vid en incheckning hela planen.

## [0.3.2] – leverera en ändrad plan igen till NGP

### Nytt

- **Leverera en ändrad plan igen som en ny version i NGP**
  - Har planen levererats förut ersätter den nya leveransen den förra. *Leverans och export* visar vilken version planen får och hur många
    bestämmelser som är nya, ändrade och borttagna.
  - Planen och det som har ändrats får nästa versionsnummer och ett nytt datum. Det som är oförändrat behåller sina.
  - Levereras filen på annat sätt kryssar du i *Filen ska levereras till NGP på annat sätt*, så att nästa ändring blir en ny version.
  - En importerad plan (*Samma plan*) räknas som levererad. Leveranser till verifieringsmiljön gör det inte.
  - Det är byggt efter Lantmäteriets specifikation men inte provat mot NGP.

### Rättat

- **Koordinatkryssen på plankartan följer planens koordinatsystem**
  - I exempellayouterna ritades kryssen alltid i SWEREF 99 TM. I en plan i till exempel SWEREF 99 18 00 blev de sneda och fick koordinater
    i fel system.
  - Även raden om koordinatsystem under *Upplysningar* följer nu kartan i layouten.
  - En layout som redan är skapad ändras inte. Skapa en ny exempellayout, eller välj rätt koordinatsystem för rutnätet i kartans egenskaper.
- **En tidigare leverans återanvänds bara för samma plan**
  - Har projektet flera planer kunde en plan förut laddas upp på mottagningen för en annan. Dialogen sa också att den förra leveransen fick
    valideringsfel fast den hade gått igenom.

## [0.3.1] – ändring av detaljplan

Versionen har samma innehåll som 0.2.24, som den ersätter. Numret är höjt eftersom planerna får ett nytt schema.

### Nytt

- **Ändring av detaljplan: lägg till ett beslut om ändring**
  - Under *Planens uppgifter → Beslut* finns *Lägg till ändring*. En plan kan ha flera ändringar, var och en med egna datum och egen
    genomförandetid.
  - Bestämmelser som du sedan lägger till eller ändrar hör till ändringen. Med *Bestämmelser…* ser du vilket beslut varje bestämmelse hör till,
    och kan ändra det.
  - Ändrar du en ytas form hör dess bestämmelser också till ändringen. *Borttaget och ändrat…* visar vad ändringen har tagit bort och ändrat, med
    texten som den var, så att du kan kopiera den till planbeskrivningen.
  - *Kontrollera planen* säger till om en bestämmelse inte hör till något beslut.

### Rättat

- **En importerad plan förblir samma plan i NGP**
  - Planen och bestämmelserna behåller filens identitet, version och datum. Förut fick de nya, så att planen blev en annan plan i NGP
    när den levererades igen.
  - I importrutan väljer du *Samma plan (ändring av detaljplan)* eller *Ny detaljplan (filen är underlag)*. Som ny detaljplan får allt
    nya identiteter. Valet finns också när du importerar en leverans till databasen.
- **Alla beslut följer med när en plan som har ändrats importeras**
  - Förut lästes bara det första beslutet in. Nu finns alla under *Planens uppgifter → Beslut*, där du väljer vilket du vill se eller ändra.
  - Varje bestämmelse och beslutshandling hör till samma beslut som i filen, också när planen levereras igen.
  - Teckenförklaringen skriver ut genomförandetiden för varje beslut, och kontrollen säger vilket beslut en uppgift saknas i.

### Ändrat

- **Planer får schema 14**
  - Ett delat PostGIS-schema uppgraderas av den första med rätt att ändra tabellerna som öppnar en plan där. Äldre versioner av pluginet kan sedan
    inte öppna planerna, så alla som delar databasen behöver uppdatera.

## [0.2.24] – ändring av detaljplan

Ersatt av 0.3.1, som har samma innehåll.

## [0.2.23] – sparande räknas inte som en ändring

### Rättat

- **Kontrollera planen säger inte längre att planen har ändrats när den bara har sparats**
  - Med panelen öppen kontrolleras planen när den sparas, men knappen sa ändå "Kontrollera igen (planen har ändrats)".
  - Knappen säger inte heller till när redigeringen bara startas. Den följer nu skölden på Kontrollera planen i verktygsfältet.

## [0.2.22] – Ta bort plan fungerar igen

### Rättat

- **Ta bort plan… i databashanteraren fungerar igen**
  - Knappen gav ett Pythonfel i stället för frågan om planen ska tas bort, så det gick inte att ta bort planer där.

### Ändrat

- **Handboken visar verktygens ikoner**
  - Nämns ett verktyg, en knapp eller ett menyval som har en ikon i pluginet står ikonen före namnet.
- **Ny film i handboken: Sätta upp en databas**
  - Den visar hur den som ansvarar för databasen ansluter, slår på PostGIS, skapar tabellerna och ger rättigheter.

## [0.2.21] – rättningar i Tagga planbeskrivning

### Rättat

- **Tagga planbeskrivning: ”Tagga inte” gäller nu också filen**
  - Förut ändrades bara listan. Avsnittet fick ändå en tagg i leveranskopian och granskningskopian.
  - Kontrollen säger nu också till om du väljer bort något som måste finnas, till exempel syftet.
- **Tagga planbeskrivning: panelen till höger klipps inte längre av**
  - Med temat *Konsekvenser* eller *Planeringsförutsättningar* hamnade en del av rutorna och knapparna utanför panelen.
- **Tagga planbeskrivning: antalet avsnitt och motiv stämmer när filen har sparats**
  - Ett avsnitt som gäller en viss bestämmelse räknades som ett motiv.
- **Meddelandet när du öppnar flera planer ur databasen räknar rätt**
  - Öppnade du två planer skrivskyddat stod det *Laddade 2 planer från databasen och 2 skrivskyddade*, som om det vore fyra.
  - Nu står det *Laddade 2 planer från databasen: 2 skrivskyddade*.

### Ändrat

- **Handboken har fem nya filmer**
  - De visar hur man kontrollerar planen, levererar den, gör teckenförklaring och plankarta, arbetar med lagring och databaser
    och taggar planbeskrivningen.

## [0.2.20] – kalendern i datumrutorna går att läsa

### Rättat

- **Datumrutornas kalender blir inte längre gul**
  - När rutan var gul, som *Datum påbörjat* innan det är ifyllt, blev också kalendern gul. Raden med veckodagar kunde bli svart.
  - Nu har kalendern sina vanliga färger, och den sista veckan i månaden syns hel.

### Ändrat

- **Handboken har två nya filmer**
  - En visar hur man tilldelar, ändrar och kopierar bestämmelser.
  - En visar hur man fyller i planens uppgifter, handlingar och motiv.

## [0.2.19] – egenskapsområden delas vid användningsgränsen

### Ändrat

- **Ett egenskapsområde som ritas över flera användningsområden delas vid användningsgränsen**
  - Förut klipptes det bara när användningsformen skilde, till exempel mellan gata och kvartersmark. Låg det över två
    kvarter, till exempel bostäder och skola, fortsatte samma yta över gränsen.
  - Enligt Boverkets allmänna råd gäller en egenskapsgräns fram till användningsgränsen (BFS 2020:6, 3.4). Nu får varje
    användningsområde sitt eget egenskapsområde.
  - Delarna markeras, så att de kan få samma bestämmelse på en gång. Har ytan redan bestämmelser får alla delar dem.
  - Flyttas användningsgränsen följer delningen med, om områdena på båda sidor har samma bestämmelser.
  - Planer som redan är ritade ändras inte när de öppnas. Ytan delas när den, användningen under den eller deras
    bestämmelser ändras.
- **Handboken har en ny film om att rita planen**
  - Den visar planområde, användningsområden, egenskapsområden och hur man flyttar en gräns i efterhand.

## [0.2.18] – rullisten hoppar inte i Tilldela bestämmelser

### Rättat

- **Tilldela bestämmelser: rullisten hoppar inte längre**
  - När fönstret växte, till exempel när man valde en bestämmelse, blinkade en rullist till i högerkanten och fälten blev
    smalare en kort stund. Ibland blev den kvar fast allt redan syntes.
  - Nu visas den bara när skärmen är för låg för innehållet.
  - Med skärmen skalad, till exempel till 150 %, kunde fönstret också skaka en pixel upp och ned. Det gör det inte längre.

### Ändrat

- **Handboken har en ny introfilm**
  - Den visar en plan från början till slut, med svensk text i bilden.
  - De fem äldre filmerna är borttagna, eftersom de visade det gamla verktygsfältet och de gamla dialogerna. Nya kommer
    efter hand.

## [0.2.17] – byggnadsarean gäller på varje del av kvarteret

### Ändrat

- **Bestämmelser "inom användningsområdet" läggs på varje del där det går att bygga**
  - Det gäller största och minsta byggnads- och bruttoarea, till exempel *e₁*. Förut blev det en yta över hela kvarteret med en
    enda beteckning, så att de andra delarna såg oreglerade ut när prickmark eller andra egenskapsgränser delade kvarteret.
  - Nu får varje del bestämmelsen, tillsammans med sina egna: *e₁ h₁* i båda delarna. En egenskapsgräns gäller fram till nästa
    egenskapsgräns enligt Boverkets allmänna råd, och kartan och leveransen säger nu samma sak.
  - Prickmark och ringmark (bara byggnadsverk under mark) får inte bestämmelsen. Korsmark får den, eftersom komplementbyggnader
    räknas in i byggnadsarean.
  - Andelen räknas fortfarande på hela användningsområdet, och teckenförklaringen har en rad.
  - AI-assistenten följer samma regel när den ritar och tilldelar.
  - Är kvarteret inte uppdelat blir det en yta, som förut.
- **Ny prickmark och nya egenskapsytor delar upp bestämmelsen:** ritar du dem efteråt flyttas *e₁* till delarna där det går att
  bygga.

### Nytt

- **Kontrollera planen säger till när en del saknar bestämmelsen**, och när en yta från en äldre version ligger kvar under
  prickmark. **Dela upp på delarna** rättar den.
- **AI:n kan lägga en sådan bestämmelse direkt på användningsområdet.**

## [0.2.16] – AI:n passar in plankartor på rätt plats

### Nytt

- **AI:n passar in plankartor på rätt plats, mot fastighetsgränserna**
  - Skriv till exempel *"Passa in plankartan i QGIS mot fastighetsgränserna"* i Claude. Lägg först in fastighetsgränser och
    fastighetsbeteckningar i projektet.
  - AI:n läser av några punkter på kartan, och Rita Detaljplan räknar ut skala och vridning. Du och AI:n får veta hur stort felet är i
    varje punkt, och vilken punkt som inte stämmer med de andra.
  - Finns fastighetsgränser i projektet letar pluginet upp samma gränser på kartan och finjusterar läget. Går det inte att avgöra
    vilka streck som är gränserna säger pluginet till i stället för att gissa. Har en del av gränserna ändrats
    sedan kartan ritades går pluginet efter dem som finns kvar, och säger att läget är osäkrare.
  - Skannade kartor som har sparats med fel upplösning känns igen, så att skalan ändå blir rätt.
  - Kartan läggs som bakgrund under planen, i en egen fil bredvid projektet.
  - AI:n kan se gränserna ovanpå kartan och kontrollera att de stämmer innan den ritar.
  - AI:n kan rita direkt efter kartan, och punkter som ligger intill en fastighetsgräns läggs exakt på den.
  - Tipset i AI-panelen berättar hur du passar in en karta och hur du importerar bestämmelserna.
  - Kräver att du klickar på **Installera** i AI-assistenten en gång till.
- **AI:n hittar rätt bland många fastigheter:** den kan söka i ett lager efter till exempel en fastighetsbeteckning.

## [0.2.15] – AI:n läser gamla och inskannade planer bättre

### Nytt

- **AI:n kan förstora plankartan i en pdf**
  - En pdf som bifogas i Claude förminskas innan AI:n ser den. På en stor plankarta blev små siffror, som byggnadshöjder, då
    fel eller oläsliga. AI:n läser nu sidan i förstorade delar direkt ur filen och får veta vilka delar som återstår.
  - Första gången öppnas en filruta i QGIS där du väljer pdf:en, om du inte har skrivit hela sökvägen i chatten. Markera både
    plankartan och bestämmelserna om de är egna filer.
  - Kräver att du klickar på **Installera** i AI-assistenten en gång till.
- **Inskannade kartor behöver inte vara pdf:er:** AI:n kan också läsa tif, png och jpg.
- **AI:n vet hur bestämmelser såg ut under olika tider:** var de stod, vad bokstäver och tecken betydde och hur kraven
  formulerades, från före 1950 till i dag.
- **Utklipp ur pdf:en i Bestämmelser från pdf:** markera en rad och se biten av plankartan där bestämmelsen står.
- **Siffrorna läses två gånger:** skiljer sig läsningarna markeras raden *Kontrollera*.
- **AI:n ser hur kommuner har översatt samma formulering** i sina digitala planer i NGP, och hur många som valde vad.
- **AI:n kommer ihåg dina rättningar:** byter du bestämmelse på en rad och importerar den, föreslås samma bestämmelse nästa gång
  formuleringen dyker upp, även i en annan plan. **Glöm mina val** i Bestämmelser från pdf tar bort dem.

### Ändrat

- **Val av bestämmelse för äldre planer följer Boverket:** dagens bestämmelse när den betyder samma sak, annars bestämmelsen
  *"har inte tolkats"* i rätt kategori med planens egen text. Fritext är till för nya planer. Prickmark, korsmark och vind i planer
  till och med 2012 blir *"har inte tolkats"*. Byter du bestämmelse föreslås ditt val nästa gång, också när kravet är skrivet på ett
  annat sätt.
- **Bestämmelser ur äldre planer:** AI:n får besked om siffror som inte finns i texten, ovanliga höjder, texter med flera krav
  och sådant som brukar finnas men saknas i listan.
- **Sökning i katalogen:** ord och hela meningar ur äldre planer, till exempel byggnadshöjd eller *"Av tomt som omfattar med F
  betecknat område får högst en femtedel bebyggas"*, ger nu träffar på de bestämmelser som används i dag. Det gäller
  AI-assistentens sökning.

## [0.2.14] – vertikal avgränsning på linjer och punkter behålls

### Rättat

- **Vertikal avgränsning på linjer och punkter behålls**
  - Importen tog bort den, eftersom pluginet utgick från att den bara får finnas på ytor. Lantmäteriets specifikation 4.1
    tillåter den på punkt, linje och yta (DP-0015).
  - Den följer nu med när planen levereras, till exempel ett utfartsförbud med *nedåt*.
  - *Kontrollera planen* varnar inte längre för den.
  - I planer som redan är inlästa är avgränsningen borttagen. Läs in filen igen för att få tillbaka den.
  - Har linjen eller punkten också ett höjdvärde säger importen att höjden inte lästes in. Pluginet kan bara spara höjder
    på ytor.

## [0.2.13] – AI-assistentens lista följer det senaste

### Ändrat

- **AI-assistentens panel**
  - Rutorna överst är grå. Symbolerna har kvar sina färger.
  - Listan rullar ned till det senaste som hänt, också när panelen har varit minimerad eller ändrat storlek. Rullar du upp
    stannar den där tills något nytt händer.

### Rättat

- Kryssen i AI-assistentens rutor hamnade ute i kanten när listan gick att rulla.
- Claude kunde stå två gånger i panelens rubrik, den andra gången som "local-agent-mode".

## [0.2.12] – det går att rita direkt efter Planens uppgifter

### Rättat

- **Det gick inte att rita efter Planens uppgifter**
  - Om man klickade på OK i **Planens uppgifter** utan att först klicka på pennan såg ritknapparna ut att fungera, men lagren var
    låsta. Klick på till exempel hjälplinje gjorde ingenting.
  - Nu öppnas hela planen för redigering, precis som med pennan.
- **Tagga planbeskrivning:** samma fel är rättat när syfte och motiv läggs på planen.

## [0.2.11] – importera planbestämmelser från en pdf med AI

### Nytt

- **Importera planbestämmelser från en pdf**
  - Bifoga plankartan i Claude eller ChatGPT och skriv "Importera planbestämmelserna till QGIS". AI:n letar upp varje bestämmelse i
    Boverkets katalog och lämnar en lista. Ytorna följer inte med.
  - Listan öppnas i ett eget fönster, med pdf:ens text bredvid den översatta. Osäkra rader är inte ikryssade. Dubbelklicka för att
    ändra en rad. Bara du kan klicka på **Importera**.
  - De importerade bestämmelserna finns under **Från pdf** i Tilldela bestämmelser. Pdf:ens beteckning behålls när det går.
  - Kräver att du klickar på **Installera** i AI-assistenten en gång till.
- **Rutor i AI-assistenten:** hur du använder den, ett tips och ansvarstexten. Alla syns när panelen öppnas, och varje ruta går att
  stänga med ett kryss. Behöver kopplingen uppdateras står det i en egen röd ruta överst.
- Panelen påminner om att den måste vara öppen för att kopplingen ska fungera. Den går att minimera.
- AI-assistenten kan söka i katalogen utan att en yta är ritad, och efter flera bestämmelser på en gång.

### Ändrat

- Ikonerna för att rita egenskapsområde och sekundär egenskapsgräns är enklare: en grön yta, som i ikonen Fyll egenskap, med
  gränsens streckning.
- Ikonen Ny detaljplan har samma gula, orange och gröna färg som användningarna på kartan.
- Ikonerna Rita användning och Fyll användning har samma gula färg som bostäder på kartan.
- **Kontrollera planen:** rutorna för NGP-kontroll och Topologikontroll är lika breda, och listorna får mer av höjden. Rubriken,
  antalet fel och varningar och det som visas står på en rad över listan, och knapparna på en rad under den. **Kontrollera igen**
  ligger i panelens titelrad, eftersom den gäller båda rutorna. Knappen *Fyll återstoden med en användningsyta* heter nu
  *Fyll återstoden*.

## [0.2.10] – nya dialoger, senaste planer under Öppna och förlopp som går att avbryta

### Nytt

- **Ny ruta för Ny detaljplan**
  - Till vänster ligger en stadsplan från 1906, med pluginets märke, version och en länk till ritaplan.xyz.
    Till höger ligger fälten, som är desamma som förut.
  - Rutan fyller kartfönstret, som QGIS startruta, och följer med när kartfönstret ändras. Fälten syns alltid.
- **Förlopp i stället för timglas**
  - Ett fönster visar vad som händer och hur långt det har kommit när en plan checkas ut eller in, öppnas från databasen,
    importeras, exporteras, kopieras eller tas bort, och när ett arkivpaket skapas. Går det fort visas inget fönster.
  - **Avbryt** finns där det är säkert och lämnar inget halvfärdigt: en avbruten utcheckning släpper låset, och halva filer tas
    bort. Behandlas flera planer blir de som redan är klara kvar. En incheckning går inte att avbryta.
- **Fönster minns sin storlek**
  - Drar du ut en dialog öppnas den lika stor nästa gång, på samma ställe som de andra. Den blir aldrig större än skärmen.
- **Senaste planer under Öppna**
  - Knappen **Öppna** visar en meny: från fil, från databasen och de fem planer du senast arbetade med, med kommun,
    status och när. Ett klick öppnar planen. Är den redan öppen blir den aktiv.
  - Är kartan tom öppnas projektet som planen låg i, så att bakgrundskartan kommer med.
  - En plan vars fil har flyttats eller tagits bort är grå. **Rensa listan** tömmer listan.
- **Tilldela bestämmelser utan att kartan låses**
  - Fönstret Tilldela bestämmelser ligger över kartan. Klicka på en yta, ändra dess bestämmelser och klicka på nästa yta.
    Verktyget är på tills du väljer ett annat, och fönstret ligger kvar där du ställer det.
  - Listan över ytans bestämmelser visar fem rader från början och växer när de blir fler.
  - Fönstret är så högt som innehållet kräver och får två spalter på en låg skärm. Det ligger nedanför QGIS meddelanden.
  - Ligger ytor på varandra väljer du med flikarna **Användning** och **Egenskaper**. Valet följer med till nästa yta.
  - Bestämmelser som redan finns i planen läggs till med ett klick under **Finns redan i planen**.
  - Kvalitet, höjd, reglerar annan plan och indexera om ligger under **Mer**.
  - Fönstret följer med när du ångrar eller sparar. Ytan är markerad i kartan bara medan fönstret visar den.

### Ändrat

- **Alla dialoger har samma stil som AI-assistenten**
  - Lätt rundade hörn, egen rubrikrad med kryss, uppgifter som hör ihop i samma ruta och en blå knapp för det som dialogen är
    till för. Det gäller också frågor som *Vill du spara ändringarna?*
  - **Planens uppgifter** har en meny till vänster i stället för flikar. En bock visar att avsnittets krav är
    uppfyllda och ett kryss att något måste rättas.
  - *Kontrollera planen* har samma stil. Rutorna är lika höga, resultatet och filtren står på en rad, och *Kontrollera igen* har
    fått en symbol.
  - AI-assistentens panel är inte längre genomskinlig.
  - *Tagga planbeskrivning* har samma stil.
  - Dialogerna öppnas på samma ställe, mitt över kartan och nedanför QGIS meddelanden. De håller sig inom kartfönstret, så att
    panelerna syns. Ryms inte innehållet där går de utanför, men aldrig utanför skärmen.
  - När en dialog görs större växer listor och textfält, och övriga fält hålls ihop.
  - Fönstret flyttas i rubrikraden och ändrar storlek i kanterna. Stilen följer ljust och mörkt tema.
- **Färre knappar i verktygsfältet**
  - Knappar som hör ihop delar plats, och pilen bredvid visar resten: 29 knappar har blivit 24. Inget verktyg har tagits bort, och
    kortkommandona är desamma.
- **Symboler i pluginets meny**
  - Varje val i menyn har en symbol framför sig, samma som i verktygsfältet när knappen finns där.
- **Hjälplinjer, hjälpytor och hjälppunkter har samma turkos som sina ikoner**
  - Planer som redan är sparade ritas om när de öppnas. En färg du själv har valt får vara kvar.
- **Ikonerna syns i mörkt tema**
  - Ikonerna har fått en vit kant, så att de svarta linjerna syns också mot mörk bakgrund. Samma ikoner används i ljust och mörkt
    tema.
  - **Egenskapspunkt** har en ny symbol, en röd punkt. Planområde är fylld med vitt, och hjälplinjerna har en mörkare
    turkos som syns bättre i ljust tema.
  - **Fyll användning** och **Fyll egenskap** har var sin färghink, gul och grön, så att de inte förväxlas med ritverktygen.
  - Det flytande verktygsfältet i kartan är mörkt i mörkt tema.

## [0.2.9] – rättat fel i AI-assistentens panel

### Rättat

- **Pythonfel i AI-assistentens panel**
  - Felet "list.remove(x): x not in list" kunde komma om en ändring var markerad i listan när planen sparades eller ändringen av
    annat skäl inte längre gick att ångra. Planen påverkades inte.

### Ändrat

- **AI-assistentens panel ligger lite längre ned**
  - QGIS meddelanden överst i kartan skymmer den inte längre.

## [0.2.8] – AI-assistenten kan använda nästan hela pluginet utan mus

### Nytt

- **AI-assistenten kan använda nästan hela Rita Detaljplan utan mus**
  - Den läser pluginets fönster, byter flik, fyller i fält, väljer i listor och trycker på knappar. Du ser allt hända. Det gäller
    också Databashanteraren och Tagga planbeskrivning.
  - Den öppnar planer, importerar leveranser, sparar leveransfiler och skapar arkivpaket när du säger var filen ligger eller ska
    sparas. En fil som redan finns skrivs aldrig över.
  - Den skapar plankartan som layout, gör teckenförklaringen och exporterar till PDF.
  - Den byter mellan öppna planer, och läser pluginets meddelanden och vad som pågår i bakgrunden.
  - Du gör fortfarande själv: leverera till Lantmäteriet, ta bort planer ur databasen, bryta lås och skrivskydd, kasta ändringar,
    ändra anslutningen till NGP och skriva lösenord.
  - **Kopplingen behöver installeras om:** klicka på kugghjulet i panelen och välj Claude eller ChatGPT.

### Ändrat

- **AI-assistenten påminner om att AI kan göra fel**
  - En inforuta om ansvar och risk ligger överst varje gång panelen öppnas.
- **Fält och listor har namn för skärmläsare**
  - Det gäller bland annat Databashanteraren, Tilldela bestämmelser, Välj planbestämmelse och Tagga planbeskrivning.

## [0.2.7] – delade gränser ritas inte längre dubbelt

### Rättat

- **Delade gränser ritas inte längre dubbelt**
  - När ytor hade tagits bort ur planen kunde gränsen mellan två ytor ritas av båda, så att den streckprickade linjen såg
    heldragen ut. Geometrin var aldrig fel.
  - Det gällde användningsgränser, egenskapsgränser och sekundära egenskapsgränser.
  - Planer som redan är sparade ritas om när de öppnas. Du behöver inte göra något själv.

## [0.2.6] – AI-assistenten har fått resten av verktygen

### Nytt

- **AI-assistenten har verktyg för det mesta i Rita Detaljplan**
  - AI:n kan nu utöka och minska ytor, också planområdet, och slå ihop, dela, flytta, vrida, utvidga och ta bort dem.
  - Texterna på kartan går att flytta och vrida, till exempel längs en gata.
  - Bestämmelser går att kopiera, ta bort och höjdsätta. AI:n kan rita hjälplinjer och göra dem till en del av planen.
  - AI:n kan läsa andra lager i QGIS, tända och släcka lager, markera, ångra, fylla i planens uppgifter, spara och öppna
    fönstren i verktygsfältet. Leveransen gör du själv.
  - Claude ombeds ta över datorn bara när inget verktyg klarar uppgiften.
  - Kopplingen måste installeras om: klicka på **Installera** (kugghjulet) i panelen.

## [0.2.5] – be Claude eller ChatGPT rita i planen

### Nytt

- **AI-assistent: be Claude eller ChatGPT rita i planen**
  - Du skriver i appen på datorn, med ditt vanliga konto, och ytorna och bestämmelserna läggs i planen i QGIS.
  - Panelen **AI-assistent** på kartan öppnar kopplingen och visar vad som görs och vilken bestämmelse det gäller. Markera en
    ändring i listan för att ångra eller göra om den och dem som hör ihop med den.
  - En grön punkt i panelen visar vilken app som är ansluten. Panelen går att minimera utan att kopplingen stängs.
  - **Installera** lägger till Rita Detaljplan i Claude eller ChatGPT, en gång. Sedan ansluter appen själv.
  - Samma regler gäller som när du ritar själv. AI:n kan inte spara, leverera eller ta bort det du ritat.
  - Planens innehåll skickas till Anthropic eller OpenAI när AI:n läser planen, och bara medan panelen är öppen.

## [0.2.4] – kontrollen lämnar inte kvar röda ytor i kartan

### Rättat

- **Kontrollen lämnar inte kvar röda ytor i kartan**
  - *Visa nästa* och *Visa i kartan* ritade en röd yta över den del som felet gällde. Den låg kvar tills nästa fel visades,
    också när felet var rättat eller panelen stängd.
  - Nu visas delen med en röd kontur, utan fyllning, och konturen försvinner av sig själv efter ett par sekunder.
  - Topologikontrollens röda och gröna ringar försvinner när planen ändras.

## [0.2.3] – ångra hela åtgärden, en panel för kontrollerna

### Nytt

- **Ångra och Gör om för hela åtgärden**
  - En tilldelning ändrar flera lager, men QGIS ångrar ett lager i taget. Bestämmelsen kunde därför ligga kvar på ytan
    efter Ctrl+Z.
  - De nya knapparna **Ångra** och **Gör om** i verktygsfältet tar tillbaka allt som hörde till åtgärden, i alla lager. De
    går att använda flera gånger.
  - Ctrl+Z och Ctrl+Skift+Z gör samma sak när ett av planens lager är valt.
  - Det som är sparat går inte att ångra.
- **En knapp och en panel för kontrollerna**
  - *Kontrollera planen* och *Topologikontroll* är nu samma knapp. Den öppnar en panel i nederkant med två rutor,
    **NGP-kontroll** och **Topologikontroll**.
  - Panelen kan vara öppen medan du redigerar. Kontrollen mot NGP låste tidigare kartan, så att den måste stängas för varje
    fel man ville rätta.
  - **Visa nästa** går till nästa fel i kartan.
  - **Kontrollera igen** kör båda kontrollerna och säger till när planen har ändrats.
  - Rättar du något i Topologikontroll kontrolleras NGP-rutan om direkt.
  - Rutorna ligger bredvid varandra i nederkant och under varandra när panelen flyttas till sidan.
- **Skölden på knappen visar den senaste kontrollen**
  - **Röd** med kryss: planen har fel. **Gul** med utropstecken: bara varningar. **Grön** med bock: inga anmärkningar.
    **Grå** med frågetecken: inte kontrollerad, eller ändrad sedan kontrollen.
  - Håll muspekaren över skölden för att se antalet fel och varningar.
  - Planen kontrolleras när du öppnar panelen, klickar på *Kontrollera igen*, sparar eller öppnar *Leverans och export*,
    aldrig medan du ritar.

### Ändrat

- **Topologikontroll har inte längre en egen knapp.** Har du gett den en egen genväg ställer du in genvägen på
  *Rita Detaljplan: Kontrollera planen* i stället.
- Planen kontrolleras en gång när du sparar, också när panelen är öppen.

### Rättat

- **Läsbart i mörkt tema**
  - Fel, varningar och grå hjälptexter hade fasta färger som knappt syntes i QGIS mörka tema *Night Mapping*. Färgerna
    följer nu temat i alla dialoger.
  - Den grå hjälptexten är tydligare också i ljust tema.

### För utvecklare

- Nya filer: `core/undo.py`, `gui/undo_actions.py`, `gui/theme.py`, `gui/dock.py`, `gui/check_panel.py` och
  `gui/check_shield.py` (gemensamma för båda pluginen) och `gui/plan_check_panel.py`. `gui/validation_dialog.py` heter nu
  `gui/validation_panel.py`.
- CodeQL-arbetsflödet använder version 4.39.7.

## [0.2.2] – provet med alla planer i NGP

### Rättat

- **Delar som är mindre än en millimeter läses inte in.** NGP har planer med utfartsförbud som bara är några tusendels
  millimeter långa, och ytor som är smala som en spricka. Det är rester efter en digitalisering. De blev ingenting när
  leveransen avrundade till millimeter, och en bestämmelse utan geometri gick inte igenom NGP:s schema. Nu hoppas sådana
  delar över när planen läses in. Har en bestämmelse inga andra delar hoppas den över, och importrapporten säger varför.
- **En plan där beslutshandlingen inte ligger i en lista** kraschade importen. Nu läses den.
- **En plan utan beslut går igenom NGP:s schema.** NGP kräver minst en beslutsinformation, också i samråd och
  granskning när inget beslut finns än. Exporten skrev en tom lista; nu skickas ett beslut utan datum, med
  beslutshandlingarna och bestämmelserna, som planerna i NGP har. Vid laga kraft säger kontrollen fortfarande till.

### Ändrat

- **Äldre planer får varningar i stället för fel** för det som ofta saknas när en plan har digitaliserats i efterhand:
  genomförandetid (fanns inte före 1987), diarienummer och när genomförandetiden startar. En plan räknas som äldre när
  den påbörjades före 2022, eller, om datum påbörjat saknas som i de flesta äldre planer i NGP, när den antogs eller
  vann laga kraft före 2022. Då krävs inte heller motiv. I ett slumpat urval av 1 000 planer ur NGP ökade planerna
  utan fel i kontrollen från 482 till 874.
- Ändrade filer: `rita_detaljplan/core/import_ngp.py`, `rita_detaljplan/core/export_ngp.py`,
  `rita_detaljplan/core/validation.py`, testerna för import, export och kontroll.

## [0.2.1] – användningar på olika höjd, byt till rätt variant

### Nytt

- **Byt till rätt variant i *Kontrollera planen*.** Ligger en bestämmelse för allmän plats på kvartersmark (eller
  tvärtom), och finns exakt samma formulering i katalogen för rätt användningsform, går den att byta med en knapp, en i
  taget eller alla på en gång. Texten, värdena, motivet och höjden ändras inte.

### Ändrat

- **Vertikal avgränsning på linjer och punkter tas bort vid import**, med en rad i importrapporten. Den får bara finnas
  på ytor (DP-0015). I planer som redan är inlästa är den en varning i stället för ett fel, eftersom leveransen
  utelämnar den.
- **Allmän plats och kvartersmark får ligga ovanpå varandra** när de gäller på olika höjd, till exempel gata från +10 m
  och parkering upp till +10 m. Förut sade pluginet nej så fort formerna var olika, utan att titta på höjden. Det gäller
  när du ritar och tilldelar bestämmelser, vid import och i *Kontrollera planen*, och både när användningarna delar yta
  och när de är egna ytor. Utan höjd, eller med höjder som överlappar, är det fel som förut, och meddelandet säger att
  höjderna ska anges.
- **Egenskaper på sådana ytor** ska stämma med en av användningarna och, om egenskapen har en höjd, med den som gäller
  där. Gäller ingen användning på egenskapens höjd visar kontrollen det som ett fel.
- **I leveransen kopplas egenskapen till användningen av sin egen form** när användningar ligger ovanpå varandra: en
  bestämmelse för kvartersmark till garaget, inte till gatan (`reglerarAnvandningsbestammelse`).
- **Ett mellanrum i höjdled räknas inte som överlapp**: en användning på 5–10 m får plats mellan 0–5 m och 10–15 m.
- Ändrade filer: `rita_detaljplan/controller.py`, `rita_detaljplan/core/assignments.py`, `core/export_ngp.py`,
  `core/rules.py`, `core/validation.py`, `core/vertical.py`, `core/variants.py` (ny), `core/import_ngp.py`,
  `gui/validation_dialog.py`, `gui/plan_toolbar.py`, tester, handboken och Kända begränsningar.

## [0.1.99] – inlästa lutningar och markhöjder syns

### Rättat

- **Inlästa lutningar och markhöjder syns på plankartan.** En bestämmelse som läses in och behålls som den står i filen
  (en lutning som levererats som punkt, eller en bestämmelse ur en äldre katalog) fick ingen beteckning, så punkten
  syntes inte. Nu visas värdet som när du ritar själv: lutningsförhållandet (*1:2,5*) och markhöjden (*+31,8*). En
  lutning ur katalogerna 2015–2020 visas som den angavs där: *1:5*, *5 %* eller *5°*. Provat mot de 8 planer i provet
  som har lutning som punkt: alla 34 lutningar har nu sin beteckning. En markhöjd ur katalogen 2015–2018 som levererats
  utan värde har fortfarande ingen beteckning, eftersom det inte finns något att visa.
- Ändrade filer: `rita_detaljplan/core/rows.py`, `tests/test_successor.py`.

## [0.1.98] – lutning som punkt, prov med 2000 planer

Provat med 2000 publicerade detaljplaner ur NGP (ungefär var tionde av de 19 293 som fanns där i december 2026), från
alla 266 kommuner, med planer som vann laga kraft från 1930-talet till 2020-talet och alla statusar. Ingen plan
kraschade importen. Av drygt 120 000 bestämmelser hoppades 40 över; nu hoppas 5 över, alla dubbletter på samma mark
med olika motiv.

### Ändrat

- **En lutning som levererats som punkt behålls** i stället för att hoppas över. Många planer i NGP har *Minsta
  lutning* och *Största lutning* som punkter, fast katalogen anger en annan geometri. Bestämmelsen behålls som den står i
  filen, importrapporten visar den som *Behölls som den är* och *Kontrollera planen* visar att den ligger på en annan
  typ av geometri. En användningsbestämmelse kan fortfarande inte hamna bland egenskaperna eller tvärtom.
- Ändrade filer: `rita_detaljplan/controller.py`, `rita_detaljplan/core/assignments.py`, `tests/test_import_ngp.py`,
  Kända begränsningar.

## [0.1.97] – import av planer gjorda i andra verktyg

Provat med 300 publicerade detaljplaner hämtade ur NGP, minst en från var och en av de 266 kommuner som har planer
där (december 2026). Alla 300 lästes in redan innan, men 158 bestämmelser i 45 planer hoppades över. Nu hoppas 5 över
(i 3 planer). Planerna kommer från olika verktyg, men NGP säger inte vilket.

### Ändrat

- **En JSON-fil med BOM (en osynlig markering först i filen) går att importera.** Två av planerna började med en BOM,
  och *Importera leverans (JSON)* svarade då att filen inte gick att läsa. Gäller även import till databasen.
- **En egenskapsyta som går över gränsen mellan kvartersmark och allmän plats läses in.** Vid import räcker det att
  någon av användningarna under har bestämmelsens form (som kontrollen kräver). När du ritar själv gäller samma regel som
  förut: egenskapsytan ska ligga på användning av bestämmelsens form.
- **En bestämmelse som inte följer pluginets regler behålls som den står i filen** i stället för att hoppas över, till
  exempel en bestämmelse för allmän plats på kvartersmark eller en bestämmelse där ett värde saknas. Importrapporten
  visar den som *Behölls som den är* med skälet, och *Kontrollera planen* visar felet så att det kan rättas. Bara en
  dubblett och en bestämmelse på en sorts geometri som katalogen inte tillåter för den (till exempel en lutning som
  punkt) hoppas fortfarande över.
- **Samma bestämmelse två gånger på samma mark läses in en gång,** med en varning, i stället för att den andra
  räknades som överhoppad.
- **Ett tomt beslut i filen hoppas över.** Några planer har ett tomt beslutsobjekt (`{}`) först i `beslutsinformation`;
  då importerades det tomma och det riktiga beslutet försvann, så att exporten inte klarade schemat.
- Ändrade filer: `rita_detaljplan/controller.py`, `rita_detaljplan/core/import_ngp.py`,
  `rita_detaljplan/core/assignments.py`, `rita_detaljplan/core/rules.py`, `rita_detaljplan/json_transfer.py`,
  `rita_detaljplan/plugin.py`, `rita_detaljplan/gui/import_report_dialog.py`, `tests/test_import_ngp.py`, handboken
  (Leverera planen) och Kända begränsningar.

## [0.1.96] – egenskapens text under användningens, kontrollsumma på releasen

### Ändrat

- **En ny egenskapsbestämmelses text hamnar söder om användningens text, inte ovanpå den.** När en egenskapsyta har
  (nästan) samma form som användningsytan, t.ex. när den fylls ut med ett klick eller läggs på hela
  användningsområdet, stod båda texterna mitt i ytan och egenskapens beteckning försvann under användningens. Nu flyttas
  egenskapens text till platsen strax under användningens (och under andra egenskaper som redan står där), om den
  platsen ligger i egenskapsytan. Läget sparas som en flyttad text och kan flyttas eller återställas med textverktyget.
  Befintliga planer ändras inte.
- Ändrade filer: `rita_detaljplan/controller.py`, `tests/test_controller.py`.

### Säkerhet

- **Kontrollsumma och materiallista läggs automatiskt på varje release.** Det nya arbetsflödet `release-assets.yml`
  kontrollerar att zip-filen på releasen har samma innehåll som taggen och lägger sedan dit `.zip.sha256` och
  `.sbom.cdx.json`. Releasen 0.1.95 saknade dem (säkerhetsbeskrivningens fynd 13). Nytt skript: `tools/release_assets.py`.
- Materiallistans kontrollsummor för datafilerna räknas på innehållet som det ligger i zip-filen, så att de stämmer även
  när releasen byggs på Windows.
- Säkerhetsbeskrivningen omfattar nu version 0.1.95.
- Ändrade filer: `tools/build_sbom.py`, `tools/release_assets.py` (ny), `.github/workflows/release-assets.yml` (ny),
  `tests/test_sbom.py`, säkerhetsbeskrivningen, Utveckling.

## [0.1.95] – kontroll mot Lantmäteriets JSON-schema

- **Kontroll mot Lantmäteriets JSON-schema.** *Kontrollera planen* (och kontrollen när du sparar och i NGP-dialogen)
  kontrollerar nu också att leveransfilen följer schemat `detaljplan-4.1.json`: obligatoriska uppgifter, kodlistornas
  värden, datum, UUID:er och geometriernas form. Varje fel visar var i filen det sitter. Kontrollen görs när inga
  andra fel finns, så att samma fel inte visas två gånger. Den är skriven i ren Python, så inget nytt paket behövs, och
  samma kontroll finns i Rita Översiktsplan.
- Ändrade filer: `core/schemakontroll.py` (ny), `core/validation.py`, `controller.py`, `tests/test_schemakontroll.py`
  (ny), `tests/data/leverans_schemaprov.json` (ny), `tests/test_export.py`, Kontrollera planen, Regler från
  Lantmäteriets vägledning, Kända begränsningar.

## [0.1.94] – planer gjorda med äldre planbestämmelsekataloger

Föranlett av önskemålet från isak-rh om stöd för äldre planbestämmelsekataloger.

- **Hela katalogen följer med pluginet.** Förut fanns bara de 908 pågående bestämmelserna med, så en leverans som
  använder en bestämmelse som upphört hoppades över. Nu följer alla 3 707 med (omkring 2 MB), också de som upphört, så att
  en äldre plan kan läsas in utan att hämta något.
- **Katalogversion i *Ny detaljplan* och *Planens uppgifter*.** Katalogen är kumulativ, så en och samma katalog räcker:
  versionen (2020-10-01, 2021-10-14, 2022-11-01, 2024-05-02, 2025-12-01 eller *Senaste*) väljer bara vilka bestämmelser som
  gällde det datumet, och bara de visas när du tilldelar bestämmelser. Valet sparas i projektet, som digitaliseringsläget.
- **Planer gjorda med en äldre katalog kan importeras.** Bestämmelser som inte längre finns att välja, också de från före
  2020-10-01 som saknar geometrityp, behålls som de är: den gamla katalogreferensen och filens egen text och värden. Lagret
  avgörs av ytan och typen i filen. Pluginet gissar ingen översättning till dagens katalog.
- **En gammal bestämmelse byts mot sin efterträdare när katalogen pekar ut exakt en** (`ersatts_av`, hänvisningarna följs
  genom poster som själva har upphört). Den visas då som en vanlig bestämmelse med beteckning på kartan och i
  teckenförklaringen, och levereras med en referens som finns i dagens katalog. Filens text ändras inte: en fritextpost
  får texten som värde, en post för äldre bestämmelser får texten och orsaken *eftersom planen är gjord med en äldre
  planbestämmelsekatalog*, och tal följer med efter namn. Våningsantal skrivs som romerska siffror. Har den gamla
  bestämmelsen flera efterträdare, eller ingen, behålls den som den är (se ovan) och får en beteckning av sitt tal, eller
  en numrerad reservbeteckning (ö1, ö2 …). Förut fick till exempel alla våningsbestämmelser ingen beteckning alls, och
  ytorna ritades utan text. Användningarna importeras före egenskaperna, så att en egenskap alltid hittar sin användning.
  Äldre grafiska bestämmelser som behålls ritas med dagens symbol när det är samma teckning: prickmark, korsmark, ringmark
  och utfartsförbud (`rows.DRAWN_AS`). Referensen och texten ändras inte. Blandade teckningar (punkt- och ringprickning)
  ritas inte om.
  Provat på Isaks fil: 92 av 111 bestämmelser fick en efterträdare, 16 behölls och 3 administrativa behölls (genomförandetiden gick upp i planens uppgifter). Fil för fil:
  `core/successor.py` (ny), `core/rows.py`, `controller.py`, `plugin.py`.
- **Administrativa bestämmelser följer med.** Förut hoppades de över utan ett ord. De läggs nu på en egen egenskapsyta med
  text, värde, motiv och gammal referens, och levereras tillbaka som administrativa bestämmelser. Typen läses ur katalogen
  via referensen, så planens databas ändras inte. Vilka användningar de reglerar räknas ut ur geometrin på nytt, och en
  bestämmelse om planen själv pekar på den nya planen. Den äldre administrativa genomförandetiden (”Genomförandetiden är
  5 år”) läggs inte som egen bestämmelse: den står redan i planens uppgifter, och teckenförklaringen visade den två
  gånger. Saknar planens uppgifter genomförandetid förs värdet dit (år räknas om till månader), och skiljer de sig åt
  gäller planens uppgift och rapporten varnar. Importrapporten visar den som *ingår i planens uppgifter*.
- **Rapporten efter importen** säger hur många bestämmelser som behölls utan översättning och vilka de var, och att objekt
  av en typ pluginet inte läser hoppades över. Valideringen ger en varning per text, inte ett fel.
- **Importen väljer rätt koordinatsystem.** Dialogen förväljer det koordinatsystem filen anger (`koordinatsystemPlan`)
  i stället för alltid SWEREF 99 TM, och väljer du ett annat räknas planen om till det, så att den hamnar rätt på
  marken. Förut lades koordinaterna in som de var, och en plan ritad i till exempel EPSG:3007 hamnade 170 km fel. Rapporten
  efter importen säger när en omräkning gjorts. Föranlett av ett önskemål från isak-rh. Fil för fil: `core/import_ngp.py`
  (`epsg_of`, `parse(..., target)`), `controller.py`, `gui/new_plan_dialog.py` (`set_epsg`), `plugin.py`.
- **Importrapport.** Efter en import öppnas en dialog som visar hur översättningen gjordes, bestämmelse för bestämmelse:
  vad som stod i filen (kod och text), vad den blev (katalogkod och beteckning), yta, antal, hur det gjordes (ifyllda
  värden) och, för det som behölls eller hoppades över, varför. Den visar också koordinatsystem och omräkning samt
  varningar, går att filtrera på utfall, och kan kopieras som text eller sparas som CSV. Fil för fil:
  `gui/import_report_dialog.py` (ny), `controller.py` (`ReportLine`), `plugin.py`.
- **Teckenförklaringen: inget oväntat mellanrum efter en lång rad.** Höjden räknas för de rader pluginet själv bryter texten
  i (med en liten marginal), men etiketten bröt om texten själv och kunde få färre rader än höjden räknats för, så raden fick
  ett tomt mellanrum efter sig (syntes på de långa våningsbestämmelserna). Etiketterna ritas nu med pluginets egna
  radbrytningar. Fil för fil: `core/legend_layout.py`.
- Fyra färgnamn som bara finns i äldre kataloger (Cerise, Blågrön, Mörkgrön och Ljusblå) har fått färg i paletten, så att
  en äldre plans användningsytor inte blir färglösa. *Ofärgad* och *Omålad* ritas med reservfärgen.
- En bestämmelse som behållits går inte att ändra med bestämmelseväljaren, bara att ta bort.
- Provat med en riktig leverans från ArcGIS Pro, gjord med en äldre katalog: alla 112 bestämmelser (108 äldre och 4
  administrativa) kom med, och exporten följer specifikationen och har samma katalogreferenser som filen. Provat i QGIS
  4.2.2.
- Fil för fil: `core/catalog.py` (`VERSIONS`, `at`, `valid_on`, `carried`, `fits_layer`), `core/rows.py`
  (`build_carried_row`), `core/assignments.py` (`add_carried`), `core/import_ngp.py`, `core/export_ngp.py`
  (`is_administrative`), `core/validation.py`, `core/project.py` (`catalog_version`), `controller.py`,
  `gui/new_plan_dialog.py`, `gui/plan_info_dialog.py`, `gui/assign_dialog.py`, `tools/update_bundled_catalog.py`.

## [0.1.93] – pluginet startar i QGIS 4.4

- **Pluginet startar i QGIS 4.4.** Det stoppade direkt med `AttributeError: … has no attribute 'ICON_FULL_BOX'`: QGIS 4.4
  har bytt namn på ikonen för textverktygets handtag, och dess reservnamn för det gamla är felskrivet. Pluginet väljer nu
  det namn som finns, så 4.0 och 4.2 fungerar som förut. Provat i QGIS 4.4. Tack till bjmtbf och isak-rh, som
  rapporterade felet. Fil för fil: `gui/label_tool.py`.

## [0.1.92] – flera användare i samma databas, text på varje del av en yta och säkerhetsrättningar

### Databas

- **Flera användare kan dela ett schema.** Förut försökte pluginet skapa index och sätta kommentarer varje gång en plan
  lades till, vilket bara ägaren av tabellerna får göra: andra användare kunde inte skapa, importera eller kopiera planer
  i schemat. Nu skapas bara det som saknas, så i ett schema som har tabellerna räcker det att läsa och skriva. Rätt att
  skapa tabeller behövs inte.
- **En uppgradering av schemat går helt eller inte alls.** Försökte någon annan än ägaren kunde en halv uppgradering göra
  att inte heller ägaren kunde uppgradera. Pluginet säger nu vem som behöver göra det.
- Handboken beskriver vilka rättigheter som krävs och hur databasansvarig sätter upp ett schema åt användare som inte får
  skapa något. Provat mot PostgreSQL 18 med en ägare och en användare med läs- och skrivrätt.
- Fil för fil: `core/storage.py` (`existing_relations`, `ensure_schema`, `run_upgrade`, `may_write`).

### Texter på kartan

- **Beteckningen skrivs på varje del av en yta i flera delar.** Förut fick bara en av delarna texten, till exempel efter
  import av en leverans med en naturyta i två delar. Lutningspilen ritas under varje text och ledlinjen går in i den del som
  ligger närmast. Flyttar du en text för hand gäller flytten den närmaste delen; textrutans bredd och vinkel gäller alla
  delar. Linjer i flera delar får också text på varje del. Sparade projekt ritas om när de öppnas. Fil för fil:
  `core/symbology.py`, `core/project.py`, `gui/label_tool.py`.
- **Kortare väntan vid omritning.** QGIS tolkar symbolernas uttryck på nytt vid varje omritning, och tiden för det
  fördubblas för varje nivå som `with_variable` nästlas. Ledlinjens och lutningspilens uttryck har nu färre nivåer.

### Säkerhet

- **Namn ur databasen kan inte längre styra var filer hamnar.** Ett plan-id eller schemanamn med till exempel `..\`
  kunde få en export, en säkerhetskopia eller en utcheckad kopia att skrivas utanför den valda mappen. Kräver att någon
  redan kan skriva i databasen. Fil för fil: `core/storage.py` (`file_name`), `core/transfer.py`, `core/checkout.py`.
- **Text ur databasen och filer visas som den är.** Skälet till ett skrivskydd, användarnamn, syften och varningar kunde
  tolkas som formaterad text, så att en bildfil som texten pekade på lästes in. Fil för fil: `gui/richtext.py`
  (`plain`, `as_text`), `gui/messages.py` och dialogerna, `planbeskrivning/pbapp/`.
- **Tecknen `$dp$` i ett skäl till skrivskydd** får inte längre skrivskyddet att misslyckas (`storage.do_block`).

### Dokumentation

- Säkerhetsbeskrivningen är uppdaterad till den här versionen: sökningen mot NGP, databashanteraren och det rättade
  lösenordsfelet från 0.1.86 (spara om äldre projektfiler och byt lösenord).
- Rättat i texterna: 3D stöds, NGP tar inte emot multigeometrier i en detaljplan trots att det allmänna geometrischemat
  tillåter dem, och README tar upp databashanteraren, planmosaiken, importen, topologikontrollen och Exportera PDF.

## [0.1.91] – import av flerdelade ytor och varning för olika värden på samma mark

- **Import av leverans: ytor, linjer och punkter i flera delar går att läsa.** En *multiyta*, *multilinje* eller
  *multipunkt* (förekommer i filer från till exempel ArcMap, men tas inte emot av NGP i en detaljplan) hoppades över, så till exempel en naturyta i två
  delar saknades. Varningen för en geometri som inte går att läsa säger nu vilken bestämmelse det gäller och vilken typ den
  har.
- **Import av leverans varnar för olika värden på samma mark.** Två bestämmelser av samma slag (samma katalogpost och samma
  textvärden) med olika tal, till exempel byggnadsarea 25 % och 30 %, på överlappande ytor ger en varning med
  formuleringarna, objektens identiteter och den överlappande ytan. Oftast är en yta fel i källan. Fil för fil:
  `core/import_ngp.py`.

## [0.1.90] – lutningspil för största och minsta lutning

- **Största och minsta lutning ritas som en pil med lutningsförhållandet ovanför.** Bestämmelserna hade ingen symbol på
  kartan, så ingenting syntes. Nu ritas pilen som i Boverkets allmänna råd (BFS 2020:6, 7.2 och 7.13): en pil under ytans
  text, lika lång som texten, med lutningen som text ovanför (*1:20*, *1:2,5*). Riktningen väljs med textverktyget: vrid
  texten, så pekar pilen åt det håll texten vrids mot (vågrätt åt höger som standard), och texten står alltid rättvänd.
  Pilen följer med när texten flyttas. Det är fortfarande en yta i planen (katalogen och NGP anger yta, inte linje), och
  riktningen sparas som textens vinkel. **Teckenförklaringen** visar bestämmelsen som en pil med lutningsförhållandet
  ovanför. Lutningen ritas utan nedsänkta siffror (*1:20*, inte *₁:₂₀*, som gav konstigt placerade punkter): bara
  beteckningar som *e1* har nedsänkta siffror. Äldre projekt ritas om automatiskt när de öppnas. Bestämmelser som lagts på
  före denna version saknar texten ovanför pilen tills bestämmelsen läggs på igen. Fil för fil: `core/rows.py`
  (`slope_label`), `core/symbology.py` (`_slope_arrow_layer`, `has_slope_arrow`, `_SUBSCRIPT_EXPRESSION`), `core/legend.py`
  och `core/legend_layout.py` (`ARROW`), `core/project.py`.
- **Enheten visas i teckenförklaringen och i listorna när katalogens text inte har någon.** Lutningens formulering
  (*Största lutning är 4:5.*) säger inte om talen är meter eller något annat, trots att enheten väljs och levereras. Nu
  står den med: *Största lutning är 4:5 (meter). (Pilen pekar uppåt)*, i teckenförklaringen, i bestämmelselistorna och i
  listan med motiv. Ett förhållande med samma enhet på båda talen får enheten en gång. Den levererade formuleringen är
  oförändrad (den måste vara katalogens exakta text), och pilen på kartan visar bara förhållandet. Bestämmelser som
  redan har enheten i texten (*12 meter*) ändras inte. Fil för fil: `core/rows.py` (`display_text_with_units`),
  `core/legend.py`, `controller.py`.

## [0.1.89] – databashanteraren visar om planerna finns i NGP, ny inställningsdialog

- **Databashanteraren visar med ett moln om en plan finns hos Nationella geodataplattformen.** Ny kolumn **NGP**.
  När databashanteraren öppnas frågar pluginet i bakgrunden Lantmäteriets Sök-API för detaljplaner, så ingen knapp
  behövs. **Mörkgrönt** moln = finns med samma id, **ljusgrönt** = finns troligen under ett annat id, **rött** = finns inte,
  **grått** = kan inte sägas (saknar id, sökningen inte inställd, NGP svarade inte). Förklaringen (namn, status, datum för
  laga kraft, senaste version, skäl till en trolig träff) visas när man håller muspekaren över molnet. Skiljer sig
  statusen i NGP från planens visas det. Kolumnen går att sortera. Ingen informationsruta visas under listan. Svaren
  gäller tills dialogen stängs; *Läs om listan* frågar om allt. Det räcker med en konsumentnyckel för datamängden
  Detaljplan. Provat mot Lantmäteriets produktionsmiljö: sökningen svarar och matchar. Fil för fil: `core/ngp_client.py`
  (`NgpSearchClient`, `PlanHit`), `core/plan_overview.py`, `gui/database_manager_dialog.py`.
- **Kontrollen mot NGP hittar planer som ligger under ett annat id.** Har planen levererats av ett annat program, eller har
  planområdet fått ett nytt id i QGIS, matchar pluginet den mot kommunens planer i NGP på beteckning, datum för laga kraft
  och namn (ungefär). Molnet är ljusgrönt, och förklaringen visar skälen och båda id:n. Är två
  kandidater lika bra gissar pluginet inte. Sökningen ber om GeoJSON (tjänsten gav 406 på vanlig JSON). Ny modul
  `core/ngp_match.py`.
- **Inställning anslutning NGP: tre flikar och en kontroll som visar om anslutningen är aktiv.** Dialogen heter nu
  *Inställning anslutning NGP* och har en flik för **Produktion**, en för **Verifiering** och en för **Sökning**, var och
  en med egna adresser och egen nyckel. Överst väljer man vilken miljö leveransen går till. **Kontrollera anslutningen**
  loggar in och ber tjänsten om hälsan: grön prick = aktiv, röd = fel med förklaring (till exempel att en konsumentnyckel
  inte har behörighet att leverera). Prickarna syns också på flikarna, och **Kontrollera alla** prövar alla flikar som har
  en nyckel. Det ersätter *Testa anslutning*, vars hälsokontroll saknade inloggning och därför gav missvisande fel.
  Sökningen har egen miljö och egen nyckel (annars leveransnyckeln i miljön). Tidigare inställningar gäller fortfarande för
  den miljö som var vald, och en tidigare egen adress flyttas till Verifiering. Fil för fil: `gui/settings_dialog.py`,
  `core/settings.py` (`ngp_environment_config`, `ngp_search_config`), `core/ngp_client.py` (`Health`, `check`).

## [0.1.88] – texterna på ytorna står still när man zoomar och panorerar

- **Texterna på användnings- och egenskapsytorna står still.** Egenskapsytornas texter placerades i den del av ytan som
  syntes i fönstret, så de hoppade när man panorerade eller zoomade. Och en text som flyttats för hand hoppade till ytans
  automatiska plats så fort dess läge hamnade utanför kartutsnittet (till exempel när man zoomade in på en stor yta). Nu
  ligger varje text på en fast punkt, oavsett vilken del av kartan som visas: det läge man flyttat den till, annars ytans
  textpunkt (tyngdpunkten, eller en punkt inne i ytan för smala eller L-formade ytor). Vill man ha en text någon
  annanstans flyttar man den som förut. En egenskapstext tar inte längre hänsyn till användningens text: ligger de nära
  varandra kan de hamna ovanpå varandra, och då flyttar man den ena. Planer som sparats med äldre version ritas om när
  de öppnas. Ledlinjen från en utflyttad text in till ytan ritas nu som ett eget tunt linjeskikt i ytans symbol (QGIS ritar
  ingen callout för en text med egen punkt) och slutar strax före textrutan.
  Fil för fil: `core/symbology.py` (`_place_at_point`, `_leader_geometry`, `has_fixed_label_position`),
  `core/project.py` (`upgrade_symbology`).

## [0.1.87] – en yta kan ha flera grafiska bestämmelser, till exempel korsmark och indelning i fastigheter

- **En yta kan ha flera grafiska bestämmelser samtidigt, till exempel korsmark och indelning i fastigheter.** Förut sparade
  ytan bara den första bestämmelsens symbol, så lades korsmark till på en yta som redan hade indelning i fastigheter
  (eller tvärtom) ritades bara den första. Nu sparar ytan alla symboler (fältet `symbol`, åtskilda av `|`) och ritas med
  korsmarkens mönster och fastighetsindelningens kantlinje tillsammans. Fastighetsindelningens linje ersätter fortfarande
  den vanliga egenskapsgränsen. Planer som sparats med äldre version ritas om när de öppnas, men en yta som redan har båda
  bestämmelserna får sin symbol uppdaterad först när någon av dess bestämmelser ändras (lägg till eller ta bort en).
  Fil för fil: `core/rows.py` (`summarize`), `core/symbology.py`, `core/project.py` (`upgrade_symbology`).

## [0.1.86] – säkrare databaslösenord, roterbar text, och topologikontrollen: tystare, tydligare och med täckning och överlapp

- **Säkerhet: databaslösenordet sparas inte längre i projektfilen.** Lagrens adress innehöll användarnamn och lösenord i
  klartext (`uri.uri(True)`) och sparades i .qgz-filen, så alla som fick filen kunde läsa lösenordet. Nu innehåller adressen
  inget lösenord. En hänvisning till QGIS krypterade inloggning (`authcfg`) står kvar, och ett lösenord som anslutningen
  sparat lämnas bara till QGIS inloggningscache i minnet. Öppnas ett projekt i ett nytt QGIS kan QGIS fråga efter
  lösenordet en gång. **Projektfiler som sparats av äldre versioner har fortfarande lösenordet i klartext:** spara om
  dem med den här versionen och byt lösenord på databaskontot. Fil för fil: `core/storage.py` (`layer_address`).
- **Textrutan på en användningstext går att omforma** (förut bara egenskapstexter): dra i ett hörn. Texten radbryts då efter
  rutans bredd, och bryts inte alls så länge rutan inte omformats. Rotationsmarkören ser nu ut som en vanlig rotationsikon
  (en cirkelbåge med en pilspets) i stället för en klump.
- **Texten (planbestämmelserna) kan roteras med textverktyget.** Håll musen strax utanför ett hörn på en markerad text
  (användning eller egenskapsyta): markören blir en rotationspil, och dra för att vrida texten runt sin mitt. Skift låser
  vinkeln till steg om 15 grader. Själva hörnet omformar fortfarande textrutan, också på en roterad text. En roterad text
  ligger kvar där den är, går att flytta, och Delete gör den vågrät igen. Vinkeln sparas i det nya fältet `label_rot`
  (grader medurs). **Schemaversion 12:** äldre planer uppgraderas när de öppnas (GeoPackage direkt; en plan i ett delat
  PostGIS-schema av den första som öppnar den med den här versionen, och som får ändra tabellerna). En plan som uppgraderats
  går inte att öppna med en äldre version av pluginet. Fil för fil: `core/model.py`, `core/geopackage.py`,
  `core/storage.py`, `core/symbology.py`, `controller.py` (`rotate_label`), `gui/label_tool.py`.
- **Topologikontrollens panel öppnas tajt:** bara cirka 93 bildpunkter hög i stället för 250. Knapparna ligger i ett rutnät om
  tre rader med sin naturliga storlek, listan är låg från början och växer när panelen dras högre, och resultatraden syns
  bara när den har något att säga.

- **Felen förhindras när man ritar** (orsaken till de tomma ytorna): en yta som klickats ut med två punkter och den sista
  två gånger, eller med tre punkter på en rät linje, hade area 0 men accepterades och sparades. Den avvisas nu direkt,
  med ett meddelande (användning, egenskap och planområde). Brus upp till 1 cm (samma gräns som *Rättas automatiskt*)
  i en yta man ritar eller ändrar rättas tyst mot planområdets, användningarnas och egenskapernas brytpunkter och gränser
  (`topology.tidy`; bara den egna ytan ändras). Vid spara tas ytor utan utbredning bort, med ett meddelande.
- **Topologikontrollen är en panel i nederkant i stället för en dialog.** Kartan syns ovanför den, och den kan vara öppen
  medan du ritar och redigerar. Listan ligger till vänster och knapparna i en kolumn till höger. Knappen i verktygsfältet är
  **alltid tillgänglig** när planområdet är ritat (förut grå medan man redigerade), och kontrollen läser också det som
  ännu inte är sparat. Ändrar du planen efter kontrollen står det på *Kontrollera igen*. Texten om beta-version är borttagen.
  Fil för fil: `gui/topology_panel.py` (förut `topology_dialog.py`), `gui/plan_toolbar.py` (`check_topology`,
  `close_topology_panel`), `plugin.py`.
- **Rättat: "Gör valda ändringar" gjorde ingenting efter "Fyll återstoden".** Fyllningen tog med remsor som reglerna räknar
  som täckta (en 3 cm bred gång längs ett glapp, en sliver under en kant). Topologikontrollen föreslog sedan att flytta
  fyllningens brytpunkter, vilket kollapsade remsorna och gav en ogiltig gräns, så ändringen hoppades över. Nu fyller
  *Fyll återstoden* (och fyllverktyget och måttet på saknad användning) bara det som verkligen saknar täckning enligt
  reglerna (`rules.uncovered`), och en ändring som gör en yta ogiltig för att en smal remsa kollapsar repareras i stället
  för att hoppas över, så länge ytan bara ändras obetydligt (högst avståndet gånger omkretsen).
- **Smalare skräp hittas också:** en yta räknas som utan utbredning även om den är en remsa smalare än 1 mm i snitt
  (area över gränsen men ändå en linje), och en saknad del av planområdet som ryms inom reglernas 10 cm tolerans
  (en remsa under 10 cm) får ingen egen rad "0,0 m² saknar användning" bredvid det som verkligen saknas.
- **Listan har tre avsnitt:** *Rättas automatiskt* (högst 1 cm, ikryssat), *Förslag att granska* (större, inte ikryssat) och
  *Kräver ditt beslut* (täckning och överlapp, görs inte automatiskt).
- **Förhandsvisning i kartan:** markerar du en rad ritas dess ändringar direkt: en röd ring där brytpunkten ligger nu, en
  grön där den hamnar och en linje mellan dem. Ringarna har fast storlek i bildpunkter, så att millimeter syns (`gui/topology_preview.py`).
- **Ny analys:** brytpunkter hos planområdet eller en yta som ritades tidigare som ligger vid en annan ytas gräns men
  saknas där (T-skarvar) läggs till (förut bara planområdets i användningsytor), egenskapsytor anpassas också till
  tidigare egenskapsytor, och dubblerade brytpunkter (inom 1 cm från varandra) tas bort.
- **Förvald tolerans är nu 10 cm** (var 50 cm), som reglerna räknar med. Större avstånd lämnas orörda; glapp mellan
  användningsområden som är större än så ser du under *Täckning och överlapp*.
- **Avstånd skrivs så att de går att läsa:** *under 1 mm*, *3,4 mm*, *7 cm*. Förut stod *0 cm* för allt under en halv
  centimeter, och brus på tusendels millimeter gav en rad per brytpunkt.
- **En rad per yta** i stället för en per brytpunkt, med ytans användningsform, storlek och objektnummer, till exempel
  *Egenskapsområde (Kvartersmark, 3 803 m², nr 35): Justera 18 brytpunkter (som mest under 1 mm) mot planområdets gräns*.
- **Ytor utan utbredning (area 0)**, till exempel spetsar längs en gräns som en ritning lämnat efter sig, hittas nu som
  ett eget fel (också i *Kontrollera planen*) och kan tas bort med **Ta bort tomma ytor**. De räknas inte längre med
  bland förslagen om att flytta brytpunkter, och inte som "saknar bestämmelse". En självkorsande yta räknas inte som tom.
- **Täckning och överlapp** visas med samma kontroller som *Kontrollera planen* (`validation.check_geometry`): användning
  som saknas, ligger utanför planområdet eller överlappar, glapp, egenskap utanför användningen och ogiltiga gränser.
- **"Saknar bestämmelse" och "kvartersmark saknar egenskapsområde" visas inte längre i topologikontrollen.** De hör till
  *Kontrollera planen*, där de redan finns.
- Fil för fil: `core/topology.py` (nya `tidy`), `core/validation.py`, `controller.py` (`_tidy`, avvisning, städning vid spara), `gui/topology_dialog.py`, `gui/topology_preview.py`
  (ny), `gui/plan_toolbar.py`.
  Prov i `tests/test_topology.py` och `tests/test_validation.py`.

## [0.1.85] – plan i ett eget PostGIS-schema utan rätt att skapa scheman

- **Rättat:** en ny plan gick inte att lägga i ett schema som redan fanns om man inte fick skapa scheman i databasen,
  till exempel när kommunen ger varje användare ett eget schema. Pluginet skickade alltid `CREATE SCHEMA IF NOT
  EXISTS`, och PostgreSQL kräver rätten att skapa scheman även när schemat redan finns. Nu skapas schemat bara när det
  saknas (samma fel som [ritaplan/rita-oversiktsplan#4](https://github.com/ritaplan/rita-oversiktsplan/issues/4)).
- **Rättat:** misslyckades skapandet av tabellerna i ett schema som fanns men saknade pluginets tabeller (till exempel
  ett eget, tomt schema) togs hela schemat bort. Nu tas bara ett schema som pluginet själv skapade bort.
- Innan något skapas frågar pluginet databasen om rättigheterna och säger vad som saknas: rätt att skapa tabeller i
  schemat, eller rätt att skapa nya scheman när schemat inte finns. Gäller också när en plan kopieras eller importeras
  till databasen i databashanteraren.
- Fil för fil: `core/storage.py` (`schema_exists`, `may_create`, `ensure_schema(create_schema=…)`).

## [0.1.84] – skrivskydd för planer som inte får ändras

- **Rättat:** en ny plan i en mapp som angetts relativt (till exempel `0183 Test1`) fick lager med relativ adress. När
  QGIS arbetsmapp byttes efter att projektet sparats gick lagren inte att öppna för redigering, och pennan gav
  "Kan inte återöppna datakälla i uppdateringsläge" för alla lager. Planens och projektfilens sökvägar görs nu alltid
  absoluta (`core/storage.py`, `core/project.py`).
- **Skrivskydda…** i databashanteraren markerar planer som inte får ändras, till exempel detaljplaner som har vunnit laga
  kraft. Du kan skriva ett skäl. En skrivskyddad plan kan öppnas, exporteras och kopieras (kopian är en ny plan utan
  skydd), men **inte checkas ut och inte tas bort**, varken i databashanteraren eller med *Checka ut* i verktygsfältet.
  Kontrollen görs i databasen medan planens metadata är låst, så att ingen hinner checka ut planen mitt i.
- **Bryt skrivskydd…** tar bort skyddet, efter en bekräftelse som visar vem som skyddade planen, när och varför.
- Listan har en ny kolumn **Skrivskydd** (en sköld, med vem, när och varför som verktygstips) och ett nytt filter
  (*Bara skrivskyddade* / *Bara redigerbara*). Tips: filtrera på laga kraft, markera alla och skrivskydda.
- En utcheckad plan kan inte skrivskyddas (checka in den eller bryt låset först). Öppnar du en skyddad plan och ber om
  utcheckning öppnas den skrivskyddad, och du får veta vem som skyddade den och varför.
- Skyddet gäller i pluginet och är ingen behörighet i databasen. Fil för fil: `core/protection.py` (nytt),
  `core/checkout.py`, `core/transfer.py`, `core/plan_overview.py`, `gui/database_manager_dialog.py`, `plugin.py`.

## [0.1.83] – databashanteraren: importera, exportera, kopiera och ta bort planer

- **Dialogen för planer i en databas är nu en databashanterare**, med knapparna *Importera plan…* och *Exportera valda*.
  Den öppnas fortfarande med *Öppna → PostGIS-databas…*, och nu också med en egen knapp i verktygsfältet och med
  **Rita Detaljplan → Databashanteraren…**.
- **Importera plan…** lägger en plan ur en GeoPackage-fil eller en leverans i JSON-format (Lantmäteriets format) i ett
  schema i databasen som en ny plan: du väljer fil, databas,
  schema (ett nytt skapas) och plan-id. Alla lager och planens uppgifter följer med, allt skrivs i en transaktion, och antalet
  rader i varje tabell kontrolleras efteråt. Går något fel tas planen bort igen. Filen rörs inte, och en plan som redan finns
  skrivs aldrig över. Äldre planfiler går att importera (tabeller som kom senare blir tomma). För en leverans anger du också
  kommun och koordinatsystem (de följer inte med filen), planen byggs som vid *Importera leverans (JSON)*, och det som
  hoppades över visas efteråt.
- **Exportera valda** sparar de markerade planerna som GeoPackage-filer eller som leveranser (JSON) i en mapp, en fil per
  plan, utan att checka ut eller låsa dem. Filen visar planen som den ligger i databasen, och det öppna projektet rörs
  inte. En fil som redan finns skrivs aldrig över.
- **Kopiera plan…** gör nya planer av de valda, i samma eller en annan databas eller ett annat schema (ett nytt skapas om det
  behövs). En vald plan kan få ett nytt plan-id, flera behåller sina och måste kopieras till en annan plats. Samma regler som
  vid import: en plan som redan finns skrivs aldrig över, och går något fel tas kopian bort igen.
- **Ta bort plan…** tar bort de valda planerna ur databasen i en transaktion, efter en bekräftelse. Som standard sparas först
  en säkerhetskopia (GeoPackage) i en mapp du väljer, och en plan vars säkerhetskopia misslyckas tas inte bort. En utcheckad
  plan kan inte tas bort (databasen kontrollerar det också medan borttagningen pågår, så att ingen hinner checka ut den).
- **Bryt lås…** tar bort utcheckningen av valda planer, efter en bekräftelse som visar vem som har dem.
- Knapparna för att hantera planerna ligger på en egen rad under listan, och valet av databas och schema delas av
  dialogerna för import och kopiering (`gui/database_target.py`, `gui/copy_plan_dialog.py`).
- **Dialogen Leverans och export har fått ett modernare utseende.** Varje val (leverera till NGP, spara som JSON-fil, skapa
  arkivpaket) är ett kort med ikon, rubrik och förklaring. Det valda kortet har en färgad ram, ett klick var som helst på ett
  kort väljer det, och ett val som inte går (leverans utan inställningar) är grått. Kontrollen överst visar resultatet med en
  tydlig markering (✔ inga avvikelser, ▲ varningar, ✘ fel), och knapparna har ikoner. Innehållet och reglerna är oförändrade.
- Fil för fil: `core/transfer.py` (GeoPackage, kopiera, ta bort), `json_transfer.py` (leveranser), `gui/database_manager_dialog.py` (förut `postgis_plan_dialog.py`),
  `gui/import_plan_dialog.py`. Prov i `tests/test_transfer.py`. Provet för utcheckning hade inte följt med när lagren fick ett
  eget urval i 0.1.80 och är rättat.

## [0.1.82] – kommunens palett, och planmosaiken bara från dialogen för databasplaner

- **Ny färgpalett.** Kulörerna är nu kommunens egen palett (kolumnen *Kulör* i tabellen över användningar): Gul #ffe485, Brun #b3a994,
  Beige #dccfa6, Orange #ebb57f, Röd #db9a8e, Lila #c3b1d6, Blå #a9cfea, Blågrå #9aacb8, Grön #8fcb8a, Ljusgrön #a9e09b,
  Grå #bbbfbd och Ljusgrå #dce0dd. Rosa (Y, annan kvartersmark) saknas i tabellen och är oförändrad. Färgnamnen och vilka
  användningar som har dem följer fortfarande BFS 2020:6. Alla färger är ljusa och dämpade (ljushet 0,73 till 0,92 och
  mättnad högst 0,12 i OKLCH, inget par närmare än 5). Parkering på kvartersmark (P) är Grå enligt BFS 2020:6 och får
  därför gråns färg, inte den ljusare grå som tabellen anger för P. Sparade projekt får de nya färgerna när de öppnas.

- **Menyraden *Öppna planmosaik…* i menyn Rita Detaljplan är borttagen.** Planmosaiken nås bara med knappen *Planmosaik…* i
  dialogen för att öppna en plan ur databasen, där databas och schema du valt följer med.

## [0.1.81] – färger enligt kommunens mall, och planmosaikens detaljer

- **Ny färgplatta för användningsområdena.** Färgnamnen och vilka användningar som har dem följer BFS 2020:6, och kulörerna
  utgår från akvarellfärgerna i Boverkets *Boken om detaljplan* (2002), men är utjämnade så att ingen färg tar över kartan: alla
  ligger i ett smalt band av ljushet och med begränsad mättnad (OKLCH), och inget par ligger närmare än 5 (förut 2,8, där
  Beige och Ljusgrön nästan var samma färg). Gul #faee91, Brun #c59760, **Beige #d7d79e (Z verksamheter, förut orange)**,
  Orange #f4b67c (O och R), Röd #f09e86, Rosa #f9b4bf (en dämpad rosenlack, passar akvarellskalan), Lila #c3adca, Blå #bfe6fe,
  Blågrå #a7c7e2, Grön #9bcda5, Ljusgrön #c7edb9, Grå #d8d7d7 och Ljusgrå #efeeea. Färgerna gäller kartan, teckenförklaringen
  och layouter. Prov kontrollerar att katalogens färgnamn stämmer med BFS 2020:6 för varje användning, att ingen färg är för
  mörk eller intensiv och att färgerna går att skilja åt. Ett sparat QGIS-projekt med de gamla färgerna ritas om med de nya när
  det öppnas.
- **Planmosaiken ritas snabbare.** Egenskapsytor och egenskapslinjer ritas först från skalan 1:2 000 och närmare (förut
  1:200 000), eftersom de är många och tunga; användningsytorna ritas som förut från 1:200 000 och planområdena alltid.
  Användningsytorna ritas av två lager med olika skalgränser: inzoomat med den vanliga streckade kanten (med gränshierarkin,
  som döljer kanter som redan ritas) och utzoomat, förbi 1:2 000, med en heldragen kant som är smalare än planområdesgränsen,
  ritad som en vanlig linje i fyllningen utan den dyra kantberäkningen. En första version styrde kanten med ett uttryck på
  skalan, vilket mättes göra kantberäkningen cirka 2,7 gånger dyrare per yta. Egenskapspunkter laddas inte längre i mosaiken:
  de ritar bara en etikett, och etiketter visas inte, så lagret frågades i databasen utan att något syntes.

## [0.1.80] – planmosaik: alla planer i ett schema som en karta

- **Planmosaik:** ny knapp med ikon, *Planmosaik…*, i dialogen för att öppna en plan ur databasen (och *Öppna planmosaik (alla planer
  i ett schema)…* i menyn Rita Detaljplan), som visar alla planer i ett PostGIS-schema som en enda skrivskyddad karta i stället för att ladda varje plan
  för sig. Du väljer databas och schema och vilka planstatusar som ska med (förvalt: antagen och laga kraft). Lagren läses
  utan filter på en enskild plan, med planens utseende, och ligger i en egen grupp som pluginets verktyg inte räknar som en
  plan. Användning och egenskaper ritas från skalan 1:200 000, inga etiketter visas, planområdesgränsen är heldragen med planens egen bredd och referensskala (grannplaner delar gräns, och den streckprickade gränsen blev oläslig ovanpå varandra), och det som saknar bestämmelse ritas som övrigt (inte rött eller skrafferat). Ersätter en tidigare
  mosaik för samma schema.
- Valen i menyn som kommer upp vid *Öppna* (lokal fil och PostGIS-databas) har ikoner, som i Rita Översiktsplan.
- Schemats koordinatsystem läses nu ur schemats egna uppgifter (en fråga mindre när en plan öppnas).

## [0.1.79] – städning av koden för att öppna planer ur databasen

Inga nya funktioner. Koden som kom till i de senaste versionerna är städad; beteendet ska vara detsamma.

- **Död kod borttagen** i dialogen för att öppna en plan ur databasen och i planöversikten (bland annat fältet för planens statusdatum, som hämtades men aldrig visades).
- **Tydligare kod:** resultatet av att öppna en plan är nu en liten dataklass med en uppräkning i stället för tupler med
  textsträngar, och "utcheckad av någon annan" är en egenskap på planraden i stället för ett villkor på tre ställen.
- **Verktygsfältets `refresh()` är uppdelad** i namngivna steg (utcheckningsknapp, planknappar, markeringsverktyg, ritknappar, fyllningsknappar och tilldelningsknappar).
- Kortare kommentarer: de säger vad som gäller och varför, inte hur felet hittades.

## [0.1.78] – GeoPackage blir komplett vid kopiering

- **En kopia av bara `.gpkg`-filen blir komplett.** QGIS håller planens GeoPackage i WAL-läge medan den är öppen, och de
  senaste sparade ändringarna kunde då ligga kvar i filen `<namn>.gpkg-wal` bredvid planfilen. Kopierade någon bara
  `.gpkg`-filen saknades de, och planen kunde se tom ut. Pluginet skriver nu in dem i `.gpkg`-filen (SQLites
  `wal_checkpoint`) varje gång ändringar sparats. Planens innehåll påverkas inte. Arkivpaketets GeoPackage var redan hel.
  Hittat av Martin Wiss när han prövade planerna i Dataspatium.
- **Handboken (Lagring):** nytt stycke *Skicka planen som fil* om att spara först och helst stänga projektet innan
  `.gpkg`-filen kopieras.

## [0.1.77] – databasplaner: ny öppna-dialog, utcheckning, snabbare ritning och genvägar

- **Ny dialog för att öppna en plan från databasen:** en översikt över alla planer i databasen i stället för en enkel
  lista. Kolumner för beteckning, namn, syfte, planstatus, plantyp, diarienummer, påbörjad, antagande, laga kraft,
  genomförandetid och utcheckning; fritextfilter och filter för schema (bredvid databasvalet), planstatus, plantyp och
  utcheckning; "Synliga: X av Y · Valda: N". Listan är sorterad på planbeteckning med tal som tal (1, 2, 3, 10, 1002).
  Flera planer kan väljas och öppnas på en gång. Uppgifterna hämtas med några få frågor per schema, inte en per plan.
- **Erbjudande om utcheckning vid öppning:** *Checka ut och öppna* låser planen och öppnar den som en lokal kopia direkt
  (kartan ritas inte först om mot databasen). *Öppna skrivskyddad* öppnar den som förut. Är planen utcheckad av någon
  annan är bara den senare möjlig.
- **Utcheckningsknappen syns alltid** i verktygsfältet och är grå när planen bara ligger i en lokal fil eller ingen plan
  är öppen.
- **Snabbare ritning av kantlinjerna:** användnings- och egenskapsgränserna räknade varje yta mot alla andra ytor i planen
  vid varje ritning (ett `aggregate` med filter på `@parent`, som QGIS inte kan återanvända). För en plan med 135 ytor tog
  en ritning 15–20 sekunder, lika mycket från en lokal fil som från en databas. Nu räknas bara på de grannytor som ligger
  närmare än kantlinjetoleransen (`overlay_nearest` med ett lokalt spatialt index): ungefär fyra gånger snabbare, och bilden
  är densamma (jämförd pixel för pixel mot det gamla uttrycket, se `BoundaryExpressionTests`).
- **Snabbare inläsning från databasen:** att öppna en plan med pluginet tog 29 sekunder och går nu på 11 (mätt mot en
  server över en SSH-tunnel). Verktygsraden räknade om allt mot databasen vid varje inläst lager och vid varje ändring: den
  läste alla ytor och slog ihop deras geometrier ungefär sju gånger per uppdatering. Nu räknas bara planområde och
  användningsytor för knapparna, statustexten för en skrivskyddad databasplan räknas en gång, och uppdateringarna skjuts upp
  tills planen är inläst. Planens koordinatsystem läses en gång i stället för en gång per lager, och lagren skapas utan
  standardstil ur databasen och utan kontroll av att nyckeln är unik (9 i stället för 14–15 databasanrop per lager).
  Första ritningen av en liten plan gick från 7,6 till 3,3 sekunder.

- **Kartan blinkar och rör sig inte längre av sig själv:** när planen ritades så långsamt att QGIS laddningsstapel hann
  visas (en plan som läses från en databas) kunde statusraden växa en pixel medan kartan ritades och krympa när den var
  klar. Det ändrade kartfönstrets höjd med en pixel, vilket ändrade utsnittet och skalan lite och startade en ny ritning,
  och så vidare utan slut: stapeln blinkade och planen rörde sig. Det syns när delar av statusraden är dolda med en
  anpassad QGIS-profil. Pluginet mäter statusradens höjd första gången stapeln visas och låter den inte bli lägre; den
  ändrar bara minimihöjden och återställer den när pluginet laddas ur. Hittat med `tools/felsok_omritning.py`.

- **Tangentbordsgenvägar för verktygen** (ärende 10): alla pluginets verktyg finns nu i QGIS kortkommandodialog
  (Inställningar → Kortkommandon, sök på *Rita Detaljplan*) och kan få valfria genvägar: de sex ritverktygen och
  hjälpverktygen, Markera, Avmarkera alla, Text, Dölj texter, Fyll användning och egenskap, Planbestämmelser, Kopiera
  bestämmelser, Börja och Avsluta redigering, Importera, Checka ut och in, Planens uppgifter, Topologikontroll, Leverans,
  Tagga planbeskrivning, Ny och Öppna. Inga förvalda genvägar. Ett tryck gör samma sak som ett klick, och en avstängd knapp
  gör ingenting. Genvägarna registreras på osynliga ombudsåtgärder med egna namn i stället för på själva knapparna: QGIS
  skriver annars över knapparnas tips med knappens namn när en genväg tilldelas, och kortkommandodialogen visar bara
  vanliga åtgärder (ett test öppnar den riktiga dialogen och kontrollerar att alla verktygen finns i den). Se handboken
  (kom-igang.md). Knapparnas ikoner visas bredvid namnen i dialogen.

## [0.1.76] – Tagga planbeskrivning på webben

- **Tagga planbeskrivning som webbsida:** programmet finns nu också på [ritaplan.xyz/tagga.html](https://ritaplan.xyz/tagga.html),
  utan QGIS och utan installation. Planbeskrivningen och plankartan läses i webbläsaren och lämnar aldrig datorn. Samma kod
  körs i webbläsaren (Pyodide); gränssnittet mot kärnan ligger i `rita_detaljplan/planbeskrivning/pbweb/` och
  `tools/bygg_webbkarna.py` paketerar kärnan för sidan. Python-laddaren (Pyodide) hämtas från ett publikt nätverk och är
  låst med en kontrollsumma (SRI). Förhandsversion.
- **Plankartan som JSON-leverans:** det fristående taggningsprogrammet läser nu också en leverans i Lantmäteriets JSON-format
  (detaljplan 4.1, `.json`) som plankarta, från Rita Detaljplan eller ett annat verktyg. Leveransen har inga beteckningar
  (e1, a1 …), så motiven matchas på bestämmelsens text. Raden *Till Rita Detaljplan* i exportsteget är borttagen i
  fristående läge, eftersom pluginet ännu inte kan läsa in utbytesfilen. En trasig eller avsiktligt felaktig fil (en lista
  högst upp, id som listor, tusentals nivåer nästlade listor) ger ett felmeddelande, inte ett fel i programmet; täckt av
  ett test.
- **Detaljplaner i en webbkarta (Origo)** finns nu som en egen lösning i repot
  [rita-detaljplan-origomap](https://github.com/ritaplan/rita-detaljplan-origomap), för kommuner som vill visa planerna
  ur PostGIS i sin Origo-karta: plankartor, en informationspanel med bestämmelser, motiv och handlingar, och
  karttjänster med GeoServer eller QGIS Server. Ingår inte i pluginet.
- **Installation via pluginkällan** (`plugins.xml`) fungerar nu. QGIS tar plugin-id:t ur `file_name` genom att klippa
  vid första punkten, så `rita_..-0.1.x.zip` blev id:t `rita_..-0` och installationen avbröts med "Could not store
  plugin to the plugin directory". Namnet är nu `<id>.<version>.zip`; nedladdningen är oförändrad. Rättat i
  `tools/build_plugins_xml.py` och täckt av ett test. Ingen ny version behövs: pluginkällan läses från `main`.

## [0.1.75] – säkerhetsgenomgång

- **Säkerhet:** en GeoPackage med en avsiktligt felaktig geometri (ett påstått antal punkter som filen inte rymmer, eller
  samlingar i samlingar tusentals nivåer ner) kunde få taggningsprogrammets karta att frysa eller ta slut på minne.
  Sådan geometri hoppas nu över. Ingen kod kunde köras och inga data läckte.
- **Säkerhetsbeskrivningen** (docs/sakerhet.md) är genomgången på nytt för 0.1.75 och har fått en kort version för
  IT-säkerhetsfunktionen. [SECURITY.md](SECURITY.md) anger hur en sårbarhet rapporteras och vad rapportören kan vänta sig.
- **Kontrollsumma och materiallista** (SBOM, CycloneDX) följer med varje release, skapade av `tools/build_sbom.py`. Skriptet
  stoppar om koden får ett beroende som inte är listat.
- **Automatiska kontroller på GitHub:** statisk kodanalys (CodeQL), kodkontroll (ruff), kontroll att zip-filen blir
  identisk vid två byggen, OpenSSF Scorecard och Dependabot för verktygens versioner. Pluginets funktion är oförändrad.

## [0.1.74] – egenskapspunktens text kan inte flyttas

- **Egenskapspunkter:** texten (till exempel +46) står alltid intill punkten och går inte att flytta med textverktyget.
  Därför ritas varken prick eller ledlinje. Ett läge som sparats av en äldre version används inte längre.
  Punkten går att markera med Markera genom att klicka på texten (eller dra en ruta runt den) och visas då med den gula
  markeringen, så att den kan tas bort.

## [0.1.73] – egenskapspunkten utan prick

- **Egenskapspunkter:** pricken på kartan syns nu bara när texten flyttats bort från punkten (då är den ledlinjens
  startpunkt). Står texten kvar intill punkten visas bara texten, till exempel +46.

## [0.1.72] – Exportera PDF fungerar på riktigt

- **Knappen Exportera PDF** gav fortfarande Pythonfel: filrutan hämtade layoutens namn från ett objekt som saknar namn
  (`AttributeError: 'QgsLayout' object has no attribute 'name'`). Namnet hämtas nu från huvudlayouten, så förslaget
  till filnamn blir layoutens namn. Testet kör nu filfrågan på riktigt i stället för att byta ut den.

## [0.1.71] – höjd och kroppar (3D)

- **Höjd för bestämmelser.** Knappen **Höjd…** i dialogen *Planbestämmelser* ger en bestämmelse en underkant och/eller en
  överkant i meter (RH2000). Ingen höjd: gäller på alla höjder, som förut. En höjd: yta med höjdvärde och vertikal
  avgränsning (bara överkant = uppåt, bara underkant = nedåt). Båda: en **kropp** (lodrätt prisma av ytan) utan vertikal
  avgränsning, som Lantmäteriets vägledning kräver (DP-0015, DP-0016). Varje del av en yta med flera delar blir en egen
  kropp (DP-0004, DP-0018). Höjden hör till bestämmelsen, inte ytan, och står sist i bestämmelsens rad i listan.
- **Användningar ovanpå varandra.** Två användningsytor får överlappa i planen om de gäller på olika höjd (garaget under
  gården). En ny användning som ritas över en som är begränsad i höjdled klipps inte; kontrollen (DP-Krav-0013) räknar bara
  överlapp mellan ytor som delar höjdled, och gränser som bara möts (0 m) är inget överlapp. En egenskap reglerar bara de
  användningar som gäller på dess höjd.
- **Import** läser kroppar och ytor med höjdvärde ur en leverans (förut hoppades de över eller gav fel) och återskapar
  höjderna på bestämmelserna. Vertikal avgränsning utan höjd läses också nu.
- **Kontroll:** underkanten ska ligga under överkanten (fel), höjd på linjer och punkter följer inte med (varning), och en
  sparad vertikal avgränsning som säger emot höjderna ersätts i leveransen (varning).
- **Schema 11:** två nya kolumner i `bestammelse` (`hojdUnderkant`, `hojdOverkant`). Äldre planer i GeoPackage och
  PostGIS uppgraderas automatiskt när de öppnas. Höjderna följer med när en yta delas och när bestämmelser kopieras.
- Ny ren modul `core/vertical.py`. Kropparna är inte provade mot NGP (som inte kan strukturkontrollera dem), och ritas
  inte i QGIS 3D-vy (se [Kända begränsningar](docs/kanda-begransningar.md)).

## [0.1.70] – Exportera PDF fungerar

- **Rättat: knappen Exportera PDF gav ett Pythonfel.** Två fel: rutan med kontrollens fynd använde `QMessageBox.Critical`
  och liknande, som inte finns i Qt 6 (ska vara `QMessageBox.Icon.…`), och kontrollen av blandningslägen frågade rasterlager
  (grundkartan) efter `featureBlendMode`, som bara finns på vektorlager. Båda har fått test som inte ersätter rutan.

## [0.1.69] – motiv under andra rubriker, och en kontroll av de speglade filerna

- **Tagga planbeskrivning: motiv under andra rubriker än motivtemat.** En rubrik utanför motivtemat som har stycken som
  pekar ut en bestämmelse får knappen *Räkna som motiv* (med antalet stycken). Då söks motiv under den (och under
  rubrikerna under den), men de kopplas **inte** av sig själva: du kopplar dem till bestämmelser i steg 3, så att inget
  hamnar fel. Valet sparas till nästa dokument med samma rubrik och kan ångras.
- **`tools/check_mirror.py`** jämför de moduler som finns i både Rita Detaljplan och Rita Översiktsplan och säger till om
  bara den ena ändrats sedan sist (se [Utveckling](docs/utveckling.md)).
- Kända begränsningar: pluginet är också testat på Fedora Linux 45 (Workstation Edition).

## [0.1.68] – en knapp som exporterar plankartan som PDF och kontrollerar den

- **Exportera PDF** i layoutläget (bredvid teckenförklaringsknappen): exporterar layouten som vektor-PDF utan georeferens
  och kontrollerar filen. Kontrollen (`core/pdfcheck.py`, ren Python) säger till om Acrobat inte kan spara sidan som bild
  (strecksatser med fler än 6 tal eller värden nära noll), om kartan blev en bild i stället för vektorgrafik, om filen
  innehåller genomskinlighet eller georeferens som en PDF/A-konvertering måste hantera, och om filen redan är PDF/A.
  Har kartan ett lager med blandningsläge (användningens Multiplicera) påpekas att det saknas i en vektor-PDF.
  Pluginet gör fortfarande inte filen till PDF/A.

## [0.1.67] – exempellayouter i åtta format

- **Exempellayouter i åtta format** (uppföljning av [ärende 2](https://github.com/ritaplan/rita-detaljplan/issues/2)):
  *Skapa exempellayout för plankarta…* frågar efter format, A1–A4 liggande eller stående, och utgår från en plankarta
  ritad i QGIS layoutläge: karta med koordinatkryss, teckenförklaring, norrpil, skala och skalstock, grundkartans
  beteckningar, upplysningar och en titelruta med skede, planens namn och kommun. Mallarna följer med som vanliga
  QGIS-mallar (`.qpt`) i `data/layouts/`. A2 liggande föreslås om planen ryms där, annars A1 liggande.
- Teckenförklaringen får samma storlek på en stående sida som på en liggande sida i samma format (den följde tidigare
  sidans bredd).

## [0.1.66] – egenskapspunkter och exempellayout för plankartan

- **Exempellayout för plankartan** ([ärende 2](https://github.com/ritaplan/rita-detaljplan/issues/2)):
  *Rita Detaljplan → Skapa exempellayout för plankarta…* skapar en layout på A2 med kartan i planens referensskala,
  teckenförklaringen, norrpil, skalstock och en titelruta med planens uppgifter (kommun, namn, skede, skala,
  planbeteckning, diarienummer och datum). Den är en utgångspunkt att anpassa efter kommunens grafiska profil och spara
  som mall, inte en standardmall.

- **Egenskapspunkter** ([ärende 1](https://github.com/ritaplan/rita-detaljplan/issues/1)): egenskapsbestämmelser som
  gäller i en punkt, framför allt markens höjd över eller under nollplanet. Ny knapp *Rita egenskapspunkt* och ett nytt
  lager, *Egenskap (punkt)* (`egenskap_punkt`, schema 10). Punkten ska ligga på en användningsyta och får bestämmelser ur
  katalogen som en egenskapsyta. Höjden visas som beteckning på kartan ("+31,8") och som en rad i teckenförklaringen
  ("+0,0 Markens höjd över nollplanet"). Punkterna levereras som geometri av typen punkt, kontrolleras mot
  användningsytorna och följer med vid import av en leverans. Hjälppunkter kan nu få bestämmelser och blir då
  egenskapspunkter. Äldre planer får det nya lagret när de öppnas med *Öppna detaljplan*. Teckenförklaringen visar
  *Egenskapsgräns* bara när planen har egenskapsytor (inte för enbart egenskapslinjer och -punkter).

## [0.1.65] – arkivpaketet: planen som representation igen, och Lantmäteriets JSON-scheman med

Efter svar från en PREMIS-expert på Badhuset-paketet:

- **Planen är en representation** (`premis:representation`) igen, som Boverkets specifikation anger, med
  `significantProperties` för planens uppgifter och `xsi:type` för kategorin. Det var en intellektuell entitet i
  0.1.63–0.1.64. Experten menar att modelleringen går att diskutera (mellannivån, relationen mellan planen och filerna), och
  att just nu följa Boverkets specifikation innebär en representation.
- **Lantmäteriets JSON-scheman följer med** i paketets `schemas/` när paketet innehåller leveransfilen
  (`detaljplan-4.1.json`, `geometri-2.0.json`, `geometrimetadata-2.0.1.json`, oförändrade kopior), så att leveransfilen kan
  valideras utan internet. De beskrivs inte i `PREMIS.xml`, eftersom bevarandemetadatan bara beskriver de filer som bevaras.
- *Kontrollera arkivpaket* känner igen paket från 0.1.63–0.1.64 (med intellektuell entitet) som förut.

## [0.1.64] – egenskapernas mönster följer med i en PDF med vektorutskrift, och äldre projekt rättas när de öppnas

- **Rättat: prickmark, plusmark, ringmark och snedstreck saknades när plankartan exporterades som PDF med
  *Exportera alltid som vektorer*.** Användningslagret ritades med blandningsläget Multiplicera ovanpå
  egenskapsytorna, och en PDF har inget sådant blandningsläge i vektorutskrift: användningens täckande färg dolde då
  egenskapernas mönster och kantlinjer. Egenskapsytorna ligger nu ovanför användningsytorna i lagerpanelen, så mönstren
  syns i PDF-filen. Användningen multipliceras fortfarande mot grundkartan under planen, så på skärmen och i en PDF med
  vanlig utskrift syns grundkartan genom färgen som förut. I en PDF med vektorutskrift täcker användningens färg
  grundkartan (PDF-vektorutskrift saknar blandningsläge). Hierarkin mellan planområdes-, användnings- och
  egenskapsgränser är oförändrad. Projekt sparade av en äldre version ordnas om när de öppnas.
- **Rättat: 0.1.63:s PDF-rättning nådde inte projekt som redan var sparade.** Symbolerna ligger i projektet och ritades inte
  om, så en plankarta ur ett äldre projekt (till exempel Badhuset) fick fortfarande de långa strecksatserna med en lucka
  på 0,0001 som Acrobat inte godtar. Ett projekt som sparats med de gamla streckmönstren ritas nu om när det öppnas.
- **Rättat: teckenförklaringens streckade linjer** (planområdesgräns, användningsgräns och egenskapsgräns) ritades ur
  stilbiblioteket med de gamla streckmönstren, så en plankarta med teckenförklaring fick fortfarande de långa
  strecksatserna med en lucka på 0,0001 i PDF:en. De har nu samma rensade mönster som kartan.
- **Orsaken till Acrobat-felet är bekräftad på en riktig plankarta:** tar man bort de fem långa strecksatserna (upp till 18
  tal) ur PDF:en går den att spara som bild i Acrobat, medan den med bara luckorna borttagna inte gör det. Satser med upp
  till 6 tal, också med förskjutning, godtas. Testerna kräver därför att ingen strecksats i kartan eller
  teckenförklaringen har fler än 6 tal.

## [0.1.63] – arkivpaketet: intellektuell entitet och schemas-mapp, och rättad PDF-export

Arkivpaketet efter en granskning av en PREMIS-expert (som bekräftade att metadatan nu validerar mot rätt schema), och en rättning av plankartans PDF:

- **Planen är en intellektuell entitet** (`premis:intellectualEntity`) i stället för en representation, och filerna är filer
  som den har som delar (`has Part`/`is Part Of`, som förut). Allt pluginet skriver på planen (planens uppgifter,
  originalnamn, relationer och händelselänkar) är tillåtet på en entitet, så metadatan är fortfarande giltig mot
  PREMIS-schemat. Boverkets exempel använder *representation*; hur det ska modelleras är en öppen fråga.
- **En `schemas`-mapp i paketet** med PREMIS 3.0-schemat (oförändrad kopia) och ett **nytt schema för planens uppgifter**
  (`detaljplan-1.xsd`, som beskriver de element pluginet skriver i `significantProperties`: beteckning, namn, status,
  datum för statusförändring, typ, datum laga kraft, användbarhet, kommun och kommunkod). Paketet kan då valideras utan
  internet. `PREMIS.xml` pekar på det egna schemat med en sökväg i paketet. *Kontrollera arkivpaket* hoppar över mappen.
- **Rättat:** ett ifyllt *datum för statusförändring* skrevs som `PyQt6.QtCore.QDate(2026, 9, 1)` i planens uppgifter; det
  skrivs nu som `2026-09-01`. Planens element skrivs också alltid i den ordning schemat kräver.
- Paket från 0.1.60–0.1.62 (utan `schemas/`, med representation) kontrolleras som förut.
- **Rättat: plankartans PDF gick inte att spara som bild i Acrobat** ("Streckargument är ogiltiga"). Med *Exportera alltid
  som vektorer* skrev QGIS in planområdesgränsen, användningsgränsen och egenskapsgränsen som en lång strecksats per linje
  (tiotals tal och en sista lucka på 0,0001). Streckmönstren justeras nu inte efter linjens längd och hörn, och
  luckor på noll längd i stilbiblioteket (planområdesgränsen) slås ihop, så att satsen blir kort och likadan för alla
  linjer (4 till 6 tal, inga värden nära noll). Linjerna ser likadana ut, men mönstret börjar och slutar nu där det
  råkar hamna i stället för att passas in mot linjens ändar. Orsaken är avläst ur PDF-filerna och inte provad i Acrobat.

## [0.1.62] – ny kontaktadress och nya bilder

- **Kontaktadressen** i pluginets metadata (visas i QGIS under Tillägg) är nu `hej@ritaplan.xyz`, samma som på webbsidan
  [ritaplan.xyz](https://ritaplan.xyz). Förut var det ett personligt konto.
- **Bannern och socialbilden** (`docs/images/banner-mork.svg`, `social-preview.png`) visar den nya GitHub-adressen
  `github.com/ritaplan/rita-detaljplan`. Övriga bilder och märket är oförändrade.

## [0.1.61] – projektet har flyttat till organisationen Rita Plan

- **Ny adress på GitHub.** Rita Detaljplan ligger nu hos organisationen *ritaplan*: `github.com/ritaplan/rita-detaljplan` (förut under
  ett personligt konto). Adresserna i pluginets metadata, i README och dokumentationen, i ärendemallen och i
  tilläggskällan är bytta. **De gamla adresserna fungerar fortfarande**: GitHub vidarebefordrar dem, så den som redan har
  lagt till den gamla tilläggskällan får uppdateringar som förut. Ny adress till tilläggskällan:
  `https://raw.githubusercontent.com/ritaplan/rita-detaljplan/main/plugins.xml`.
- **Arkivpaketets program-id är låst.** Id:t för pluginet som aktör räknades ut ur projektets adress. Det räknas fortfarande
  ut ur den gamla adressen, så att paket skapade före och efter flytten pekar på samma aktör.


## [0.1.60] – arkivpaketets PREMIS följer PREMIS schema

En revision av arkivpaketet (se `docs/arkivpaket-revision.md`) visade att `detaljplan.xml` och `metadata/PREMIS.xml` inte
var giltiga mot Library of Congress schema för PREMIS 3.0. Orsaken var att Boverkets exempelfiler, som pluginet följde,
inte är det. Värdena (händelsetyper, relationer, kontrollsummealgoritm m.m.) var redan de rätta; det som ändras är strukturen.

- **Giltig PREMIS.** Varje objekt har `xsi:type` (`premis:file`, `premis:representation`) i stället för ett
  `objectCategory`-element, som schemat inte har. Elementen står i schemats ordning, objekten länkar inte agenter direkt
  (agenterna länkas via händelserna) och händelserna har agenterna före objekten. Schemaadressen pekar på slutversionen
  (`premis-v3-0.xsd`) och inte på utkastet.
- **En enda fil.** Planen (representationen) beskrivs nu i `metadata/PREMIS.xml` tillsammans med filerna, händelserna och
  aktörerna, så att filen hänger ihop av sig själv. Den separata `detaljplan.xml` i paketets rot försvinner.
- **Planens uppgifter** (beteckning, namn, status, typ, kommun m.fl.) ligger i `significantProperties` på planen, i ett eget
  namnrymd (`https://ritaplan.xyz/ns/detaljplan/1`). Boverkets katalog vill ha dem i `objectCharacteristics`, vilket PREMIS
  inte tillåter på en representation.
- **Länkar åt båda håll.** Filerna har `is Part Of` mot planen och agenterna länkar tillbaka till händelserna, som Boverkets
  manual kräver. Programmets version står i `agentVersion` och händelserna har `eventOutcome` (success).
- **Kontrollera arkivpaket** kontrollerar också att länkarna hänger ihop och säger till om ett paket är skapat med en äldre
  version (0.1.55–0.1.59). Äldre paket kontrolleras som förut.
- **Test:** paketet valideras mot LoC:s schema (`tests/data/premis-v3-0.xsd`, kräver lxml) och länkarna kontrolleras.
- Kvar att göra: formatregister (PRONOM) för filformaten, en kontrollsumma för själva metadatafilen och en
  eventuell export som E-ARK SIP (METS). Se revisionen.

## [0.1.59] – hjälplager och import av rena geometrier

- **Tre hjälplager i en grupp.** Hjälplinjerna ligger nu i gruppen *Hjälplager* (överst i planens grupp) tillsammans med de
  nya lagren *Hjälpytor* och *Hjälppunkter*. De levereras aldrig till NGP och påverkas inte av planens regler. Knappen för
  hjälplinje har en rullgardin (pilen bredvid) med hjälpyta och hjälppunkt; hjälplinje är alltid det första valet i listan. Knappen byter ikon och ritar sedan med det du valde senast (yta eller punkt). Äldre
  planer får de nya tabellerna (schema 9) när de öppnas med *Öppna detaljplan (GeoPackage)…*.
- **Nytt: Importera geometrier** (knapp efter hjälplinjeknappen, och i menyn). Hämtar ytor, linjer och punkter från ett
  annat lager i QGIS eller en datakälla som läggs till med QGIS datakällshanterare (DWG/DXF, Shape, GeoPackage, WFS …), utan
  attribut, till hjälplagren. Geometrin omvandlas till planens koordinatsystem, kurvor görs raka, höjdvärden tas bort och
  multipunkter delas upp. Valfritt bara markerade objekt. Det importerade ligger i redigeringsbufferten (Spara eller
  Ångra). Samma funktion finns i Rita Översiktsplan.
- **Bestämmelser på hjälpobjekt.** Med *Planbestämmelser* kan en hjälpyta eller hjälplinje få en bestämmelse: objektet
  flyttas då till rätt planlager (användningsyta, egenskapsyta eller egenskapslinje) och försvinner ur hjälplagret, med samma
  regler som när man ritar (klippning mot planområdet och användningarna). Går det inte ligger hjälpobjektet kvar orört och
  förklaringen visas. Hjälppunkter kan inte få bestämmelser. *Planbestämmelser* är nu tillgänglig även när det bara finns
  hjälpytor, så att den första användningen kan göras av en importerad yta.

## [0.1.58] – motivrubriken känns igen oavsett hur den skrivs

- **Tagga planbeskrivning: motiven hittades inte när motivrubriken skrivits om.** Motiv söks bara under en rubrik med
  temat *Motiv till detaljplanens regleringar*, och rubriken kändes bara igen om den låg mycket nära bilagans text: ändrade
  man den till *Motiv*, *Motiveringar* eller *Motiv till planens bestämmelser* blev temat okänt och inga motiv hittades,
  utan att programmet sa varför. Nu känns de vanliga sätten att skriva motivrubriken igen (och markeras som *nära*, så att
  du ser att det är en gissning), och när inga motiv hittas säger kontrollen vilken rubrik som inte känns igen och att man
  ska välja temat för den i listan.

## [0.1.57] – webbsidan ritaplan.xyz

- **Webbsidan [ritaplan.xyz](https://ritaplan.xyz)** är pluginets hemsida i QGIS pluginhanterare, och Om Rita
  Detaljplan har en knapp *Webbsida*. Handledningen och felrapporter ligger kvar på GitHub.

## [0.1.56] – märket D och dialogen Leverans och export

- **Nytt märke: D.** R:et står nu för hela Rita-sviten (Rita Detaljplan och syskonpluginet Rita Översiktsplan), och
  varje plugin får en egen bokstav i samma stil. Rita Detaljplans D är en linje med brytpunkter och ett streckat
  gummiband som sluter ytan, med hårkorset där startpunkten är. Pluginikonen, bannrarna i README och bilden för social
  preview är bytta (`tools/build_branding.py`).
- **Skapa arkivpaket även i dialogen Leverera till NGP**, som ett tredje alternativ i en egen ruta (radioknapp och
  förklaring, som *Leverera till NGP* och *Spara som JSON-fil*). Väljer du det blir knappen *Skapa arkivpaket…* och den
  öppnar samma dialog som menyvalet. Det levererar ingenting till NGP och blandas inte ihop med *Kontrollera planen…*.
- **Dialogen heter nu *Leverans och export*** (förut *Leverera till NGP*), eftersom den numera gör mer än att leverera. Knappen i
  verktygsfältet har samma namn. **Kontrollen längst upp har fått en egen blå ruta**, eftersom den inte är ett av
  alternativen. **Ny ikon:** en bricka med en uppåtpil i stället för molnet, som bara passade leveransen över nätet och inte
  filexporten och arkivpaketet.

## [0.1.55] – arkivpaket för långtidsbevarande

- **Nytt: Skapa arkivpaket** (*Insticksprogram → Rita Detaljplan*). Samlar planen (en kopia av GeoPackage-filen och
  leveransfilen), plankartan och planbeskrivningen och andra handlingar i en ny mapp som följer Boverkets illustration av
  ett arkivpaket: `detaljplan.xml` i roten (generell metadata om detaljplanen, med planens uppgifter ur Detaljplan 4.1),
  `metadata/PREMIS.xml` (metadata om filerna) och `content/` (själva filerna). Metadatan följer Boverkets dataelementkatalog
  för långtidsbevarande av detaljplaner (maj 2026): unikt id, kontrollsumma (SHA-256), storlek, format, skapande program och
  datum för varje fil, planen som en representation med alla filer som delar, händelser och aktörer kopplade åt båda hållen.
  Pluginet känner igen om en PDF säger sig vara PDF/A och om ett Word-dokument inte är ett arkivformat och säger till.
  Programmet som skapade en handling läses ur filen när det går. Originalen ändras aldrig och en befintlig paketmapp skrivs
  aldrig över.
- **PDF/A är användarens ansvar.** Pluginet gör inga filer till PDF/A och kontrollerar inte att de uppfyller standarden;
  dialogen påminner om att plankartan och planbeskrivningen ska vara PDF/A och kontrollerade med en PDF/A-validerare
  (dokumentationen nämner det gratis programmet veraPDF som exempel).
  Pluginet exporterar ingen layout som PDF åt användaren, eftersom en vanlig PDF inte är arkivbeständig: plankartan
  läggs med som en färdig PDF/A-fil.
- **Nytt: Kontrollera arkivpaket.** Räknar om kontrollsummorna och visar om någon fil ändrats, saknas eller lagts till
  sedan paketet skapades.
- **GeoPackage kopieras som en ögonblicksbild** (SQLites backup), även medan QGIS har filen öppen.

## [0.1.54] – kopiera bestämmelser

- **Nytt verktyg: Kopiera bestämmelser** (bredvid *Planbestämmelser* i verktygsfältet). Klicka på en egenskapsyta (eller
  egenskapslinje) och sedan på ytan som ska få samma bestämmelser: alla bestämmelser kopieras på en gång. Verktyget
  ligger kvar så att du kan kopiera till flera ytor i rad; högerklick eller Esc väljer en ny källa. Målytans egna
  bestämmelser ligger kvar, det den redan har kopieras inte igen, och bestämmelser som inte passar målytan (fel
  användningsform på användningen under) hoppas över med en förklaring. Kopiorna får samma beteckning och motiv som
  originalen.

## [0.1.53] – märke och identitet

- **Nytt märke:** Rita Detaljplan har fått en egen logotyp, ett R ritat som en polylinje med brytpunkter och ett streckat
  ben som slutar i ett hårkors. Märket är pluginikonen (menyn Insticksprogram och listan över insticksprogram, en mörk
  platta som syns i både ljust och mörkt QGIS-tema). Verktygsfältet och Tagga planbeskrivning behåller sina egna
  ikoner.
- **Ny ruta Om Rita Detaljplan:** menyvalet *Insticksprogram → Rita Detaljplan → Om Rita Detaljplan…* visar version,
  utvecklare och licens, med en knapp till dokumentationen. "Ny detaljplan…" i menyn får verktygsfältets ikon för ny
  plan i stället för pluginikonen.
- **README med banner** som följer GitHub-läsarens ljusa eller mörka tema, och en bild (1280×640) att ladda upp som
  *social preview* för repot. Bilderna ligger i `docs/images/` som SVG med texten omvandlad till konturer, och byggs
  med `tools/build_branding.py`.

## [0.1.52] – texterna skalas som linjerna när man zoomar

- **Rättat: textetiketterna i kartan ändrade storlek för snabbt när man zoomade.** Texten angavs i kartenheter och
  skalades dessutom med referensskalan, alltså två gånger: zoomade man in ett steg blev texten fyra gånger så stor
  medan kartan och linjerna bara blev dubbelt så stora (och tvärtom när man zoomade ut). Nu anges texten i millimeter
  och följer referensskalan på samma sätt som linjerna, så text och linjer behåller samma storleksförhållande i alla
  zoomnivåer. I referensskalan (1:1000 som standard) är texten lika stor som förut. Planer som sparats av en äldre
  version ritas om med den nya symbologin när de öppnas.

## [0.1.51] – hela stycket syns i Tagga planbeskrivning

- **Tagga planbeskrivning, fliken Taggning: hela stycket syns och texten radbryts efter rutan.** Förut klipptes
  varje stycke efter 700 tecken, och texten ritades bredare än mittenpanelen så att det kom en vågrät rullist. Nu
  radbryts texten efter panelens bredd (också taggen "tema › grupp › undergrupp"), så rullisten är borta på en
  normalstor skärm. Ett långt stycke visas först med de åtta första raderna och har ett handtag under sig: dra i det för
  att se mer eller mindre av stycket, eller dubbelklicka för att visa hela stycket (och dubbelklicka igen för att korta
  av). Korta stycken visas helt utan handtag. Korten är också bredare: pappret i mitten växer med fönstret (förut behöll det en smal
  fast bredd, 392 px vid ett normalstort fönster, nu ungefär 730 px vid 1380 px bredd), marginalerna är smalare, och
  filterknapparna i vänsterpanelen ligger två och två så att panelen blir smalare.
## [0.1.50] – topologikontrollen märkt som beta

- **Topologikontrollen är märkt som beta.** Dialogen har en inforuta högst upp som säger att funktionen är en
  utvecklingsversion utan full funktionalitet (den kan missa avvikelser och alla förslag går inte alltid att genomföra),
  och knappens verktygstips säger samma sak.

## [0.1.49] – lägre dialog för Planens uppgifter

- **Planens uppgifter är lägre så att Spara-knappen syns.** Checklistan *Före leverans till NGP* står nu i två
  kolumner med något mindre text, valet om digitaliseringsläge är en enda rad, och fliken *Plan* rullar om skärmen är för
  låg. Dialogen öppnas så hög som innehållet kräver men aldrig högre än 90 % av skärmen.

## [0.1.48] – planer på nätverkssökvägar

- **Rättat: det gick inte att skapa eller öppna en plan i en mapp på en nätverksenhet** (en sökväg som börjar med
  två snedstreck och ett servernamn, till exempel en omdirigerad skrivbordsmapp). Felet var "invalid uri authority: servernamnet": filen
  öppnades med en adress som SQLite inte godtar för nätverkssökvägar. Det gäller både pluginet och programmet *Tagga
  planbeskrivning* (när det läser en plan ur en GeoPackage). Sökvägar med mellanslag, `#` och `?` fungerar nu också.
- **Tolkningsbestämmelser (för äldre planer) är lätta att nå i *Tilldela bestämmelser*.** Det finns nu en kryssruta
  *Visa tolkningsbestämmelser (för äldre planer)* direkt under sökrutan, och bestämmelserna visas i rullistan med
  texten "tolkning" i parentesen. Förut gick de bara att nå genom att välja en bestämmelse, klicka *Anpassa
  formulering…* och kryssa i dem där. Valet kommer ihåg till nästa gång du öppnar rutan, så den som digitaliserar en
  äldre plan slipper kryssa varje gång.
- **Knappen *Anpassa formulering…* är alltid aktiv** i *Tilldela bestämmelser*. Förut var den grå tills man valt en
  bestämmelse i rullistan. Nu öppnar den den fullständiga dialogen även utan vald bestämmelse, så att man kan bläddra
  bland alla bestämmelser (tolkningsbestämmelserna är ibockade om du valt att visa dem). Har du valt en bestämmelse
  öppnas den förvald, som förut. Gäller inte *Tekniska anläggningar*, som har en fast formulering.
- **Ge flera markerade ytor samma bestämmelser på en gång.** Markera ytorna med *Markera* (Ctrl-klick eller en
  rektangel), klicka på en av dem med *Planbestämmelser* och lägg till bestämmelsen: i rutan finns valet *Lägg även på
  de andra markerade ytorna*, som är ibockat. Bestämmelsen läggs då på alla markerade ytor av samma typ, med samma
  beteckning. Fungerar för bestämmelser du väljer i rullistan, via *Anpassa formulering…* och för redan använda
  bestämmelser. En yta där bestämmelsen inte passar (till exempel där den redan finns eller har fel användningsform)
  hoppas över och förklaras, och de andra får den ändå. Valet visas bara när den klickade ytan själv är markerad.
- **Knapp för att dölja texterna på kartan.** Den nya knappen *Dölj texter* (i båda verktygsfälten, intill *Text*)
  stänger tillfälligt av beteckningarna på kartan så att de inte ligger i vägen när du ritar. Klicka igen för att visa
  dem. Texterna förblir dolda även om symbologin ritas om.
- **Rättat: att flytta en gränspunkt som delas av två ytor kunde ge fel resultat.** Flyttar man en brytpunkt som
  tillhör flera användningsytor (eller en användning och en egenskap) ändrar QGIS ytorna en i taget. Pluginets regler
  kontrollerade då den första ytan direkt och klippte den mot grannens gamla form, så ytan hoppade tillbaka eller
  blev fel, och resultatet berodde på vilken yta som råkade komma först (ett glapp kunde också uppstå). Kontrollen
  görs nu när alla ytor i samma ändring är färdigflyttade, användningarna först och sedan egenskaperna. En verklig
  överlappning klipps fortfarande bort, men efter ändringen.
- **Digitaliseringsläge för äldre planer.** I dialogen *Ny detaljplan* finns valet *Jag digitaliserar en äldre plan*,
  och samma val finns under *Planens uppgifter* (rutan *Digitaliseringsläge*). I det läget krävs inget motiv till
  planbestämmelserna: raden om motiv tas bort ur kravlistan, kontrollen ger inget fel för saknade motiv (bara en
  påminnelse om att läget är på), och tolkningsbestämmelserna för äldre planer visas direkt i *Tilldela
  bestämmelser*. Läget gäller den aktiva planen och sparas i projektet. NGP kräver motiv för planer påbörjade efter 2021,
  så slå av läget innan en ny plan levereras.
- **Egenskaper som gäller hela användningsområdet kan väljas direkt på användningsytan.** Åtta egenskapsbestämmelser
  i Boverkets katalog säger uttryckligen "… inom användningsområdet" (största och minsta byggnads- och bruttoarea i m²
  eller procent av fastighetsarean). När du väljer en användningsyta i *Tilldela bestämmelser* finns de under rubriken
  *Egenskap för hela användningsområdet*. Bestämmelsen läggs på en egenskapsyta som pluginet skapar med
  användningsytans form (finns redan en sådan används den, så att beteckningarna hamnar tillsammans i en text bland
  de andra egenskapstexterna). Ändrar du användningsytans form efteråt varnar pluginet att egenskapsytan inte längre har
  samma form, och *Kontrollera planen* tar upp det som en varning. De passar bara användningar med rätt
  användningsform, och fungerar också när flera användningsytor är markerade.
- **Kryssrutan *Upphörda bestämmelser* är borttagen** ur bestämmelsedialogen. Den var alltid utgråad eftersom den
  medföljande katalogen bara har pågående bestämmelser, och Boverkets upphörda bestämmelser är nästan alla äldre
  formuleringar utan kod och geometrityp som inte går att lägga på en yta. För äldre planer finns i stället
  tolkningsbestämmelserna (kryssrutan *Tolkningsbestämmelser (äldre planer)*). En bestämmelse som redan lagts på en
  yta och som sedan upphört visas fortfarande när du ändrar den.

## [0.1.47] – tagga planbeskrivning

- **Ny knapp i verktygsfältet: Tagga planbeskrivning.** Öppnar programmet *Tagga planbeskrivning* i ett eget fönster
  med den aktiva planen förvald (även ändringar som inte sparats än). Programmet taggar planbeskrivningen (Word,
  `.docx`) enligt Boverkets föreskrifter BFS 2020:8 och Lantmäteriets Planbeskrivning 2.0 och kopplar motiven till
  planens bestämmelser. Taggningen ligger som bokmärken i dokumentet plus en liten XML-del, så texten ser likadan ut
  för läsaren. Du behöver inte ha Word installerat, och originalet ändras aldrig: allt skrivs till nya kopior.
  - *Filer:* välj planbeskrivningen och planen.
  - *Taggning:* rubrikerna (Rubrik 1–3) läses som tema, grupp och undergrupp och programmet föreslår en tagg för varje
    avsnitt. Du godkänner, ändrar eller hoppar över, och anger vad avsnittet gäller (hela planområdet, en
    bestämmelse eller ett objekt). Dina val sparas för dokumentet.
  - *Motiv:* motiven (tabellrader) kopplas till planens bestämmelser, med en karta över var bestämmelsen gäller, och
    du ser vilka bestämmelser som saknar motiv.
  - *Kontroll och export:* kontrollen visar vad som blir otaggat, vilka bestämmelser som saknar motiv och om det
    obligatoriska innehållet hittas (syfte, omfattning och lokalisering, genomförandetid, planeringsunderlag,
    ärendeinformation, genomförandefrågor och ekonomisk bedömning, 2 kap. BFS 2020:8). Den bedömer inte om innehållet
    är bra, och villkorliga krav kontrolleras inte.
  - *Det du får ut:* en *leveranskopia* (bokmärken och XML-del), en *granskningskopia* (taggarna som kommentarer i
    Word, att inte lämna in), en översikt (`.csv`) och *Importera till planen*, som lägger syftet och motiven på planen
    och dess bestämmelser i redigeringsbufferten (du sparar planen själv efteråt).
  - Ett motiv kopplas till en bestämmelse. Programmet kan också köras fristående, utan QGIS
    (`python -m rita_detaljplan.planbeskrivning`, kräver PySide6), men då stöds planer i GeoPackage och QGIS-projekt,
    inte PostGIS eller Lantmäteriets JSON som plankarta. Koden ligger i `rita_detaljplan/planbeskrivning/`. Se
    användarhandledningen, punkt 12, och [utveckling](docs/utveckling.md).
- **Tilldela bestämmelser: rutan *Ytans bestämmelser* fyller ut sin ruta.** Listan har ingen fast högsta höjd längre
  utan växer när du gör dialogrutan större.
- **Tilldela bestämmelser: ny rullista *Använd en bestämmelse som redan finns i planen*.** Den visar bestämmelser som
  redan används på andra ytor av samma typ i planen (och som passar ytans användningsform). Välj en och klicka
  *Lägg till* så läggs den på ytan med samma text, värden och beteckning, utan att du skriver den igen.
- **Beteckningarna (t.ex. f1) hör till exakt en bestämmelse i hela planen.** Numreringen räknade redan över hela planen
  när du lägger till eller ändrar bestämmelser. Nu kontrollerar *Kontrollera planen* också att ingen beteckning delas
  av två olika bestämmelser (som kan finnas kvar i äldre planer), och *Indexera om* rättar det genom att ge den
  bestämmelse som lades till senare nästa lediga siffra. Dessutom kan en ny eller ändrad bestämmelse aldrig få samma
  beteckning som en annan bestämmelse (den får då nästa lediga siffra), och en dubblett som ändå finns rättas när du
  sparar.
- **Du kan nu välja egen beteckning för bestämmelser där katalogens beteckning är en mall.** Det gäller bland annat
  *DP_AP_Eg_UtformAP_Dagv_Annan* och de andra "Annan"- och "Äldre"-bestämmelserna för utformning av allmän plats
  (36 bestämmelser, t.ex. `[beteckning:text]#`). Tidigare gick bara texten att fylla i, och plankartan visade
  mallen ("beteckning:text1") som beteckning. Nu finns fältet *Beteckning på plankartan* i tilldelningsrutan och i
  rutan för att anpassa bestämmelsen; siffran läggs på automatiskt (Dv blir Dv1, Dv2 …) och en annan beteckning
  numreras för sig. Skriv bara bokstäverna: siffror du skriver sist tas bort (dagvatten1 blir dagvatten, och
  bestämmelserna får dagvatten1, dagvatten2 …), så att två olika bestämmelser aldrig får samma beteckning.
  Beteckningen krävs. Du ändrar den med *Ändra*, och en bestämmelse som sparats med mallen som
  beteckning får ett tomt fält som du fyller i.
- **Rättat: användningsgränsen mellan två användningar kunde bli hälften så bred.** Gränsen mellan två användningar
  ritas bara av den ena grannen, och om den andra grannens fyllning ritades efter täckte den hälften av linjen, så den
  blev lika smal som en egenskapsgräns. Det drabbade bara vissa ytor, och först efter sparande eftersom ordningen på
  ytorna då ändras. Nu ritas alla fyllningar först och alla kantlinjer efteråt, så gränsen blir lika bred överallt.
  Ett projekt som sparats av en äldre version ritas om med den nya symbologin (planens referensskala behålls) när
  det öppnas.
- **Rättat: en egenskapsyta som ritats över gränsen till en annan användningsform klipps nu mot användningsgränsen.**
  Tidigare vägrades bestämmelsen med "Bestämmelsen gäller allmän plats men användningsytan är kvartersmark". Nu klipps
  ytan till den del som ligger på användningar med rätt användningsform (med ett meddelande), för allmän plats,
  kvartersmark och vattenområde. Samma sak händer om man flyttar i ytans hörn efteråt. Ligger inget alls på rätt
  form vägras bestämmelsen som förut, och ytan lämnas orörd. En egenskapsyta som ännu saknar bestämmelse och ligger
  över användningar med olika former klipps direkt till den form där största delen av ytan ligger.
- **Programmet heter nu Tagga planbeskrivning överallt** (fönstrets titel och rubrik, tidigare *Planbeskrivning
  Taggning*), och fönstret har samma ikon som knappen i verktygsfältet. Sparade val i programmet följer med.
- **Checklistan "Före leverans till NGP" har en rad om motiv**: "Alla planbestämmelser har ett motiv (krävs vid laga kraft)",
  med antalet som saknar motiv. Den följer motivfliken medan dialogen är öppen, så den blir grön direkt när motiven
  skrivits. Fasta motiv (tekniska anläggningar) räknas inte.

## [0.1.46] – hjälplinjen som heldragen cyan

- **Hjälplinjerna ritas nu som en heldragen, svagt genomskinlig cyan linje** i stället för en streckad blå. Ikonen på
  hjälplinjeknappen är uppdaterad på motsvarande sätt. Gäller även planer som skapats tidigare.

## [0.1.45] – id på varje objekt i leveransen

- **Leveransen (JSON) har nu ett `id` på varje objekt** (planen och varje bestämmelse), lika med objektets
  `objektidentitet`. Schemat i Nationell informationsspecifikation Detaljplan 4.1 kräver inte `id` på GeoJSON-objekten,
  men verktyg som tolkar leveransen som vanlig GeoJSON, till exempel Focus Detaljplan, vägrade importera planen utan
  det. Övrigt innehåll är oförändrat.

## [0.1.44] – säkerhetsbeskrivning och kodad text i dialogrutor

- **Ny [säkerhetsbeskrivning](docs/sakerhet.md)** för den som ska bedöma pluginet i en organisation: vad det gör, vilka
  data som rör sig vart, hemligheter, databas, beroenden, kända fynd och rekommendationer.
- **Säkerhet: text i dialogrutor kodas nu innan den visas som rik text.** Text från Boverkets katalog, planens namn och
  API-adressen (bestämmelseväljaren, leveransbekräftelsen, leveransdialogen och kontrollistan i planens uppgifter) kunde
  tidigare innehålla HTML som ändrade hur dialogrutan såg ut. Qts rika text kör inga skript, så ingen kod kunde köras.

## [0.1.43] – meddelanden som stängs av sig själva, pluginkälla

- **Meddelanden i överkanten av kartfönstret stängs nu av sig själva:** information och "klart" efter 5 sekunder,
  varningar och fel efter 10 sekunder.
- **Repot kan användas som pluginkälla i QGIS.** Ny `plugins.xml` (genereras av `tools/build_plugins_xml.py`) som
  QGIS pluginhanterare kan läsa, så att pluginet går att installera och uppdatera direkt i QGIS utan att ladda ner
  zip-filen för hand. Se README för URL:en.

## [0.1.42] – redigering fungerar igen efter omstart

- **Fix: pennan gjorde ingenting när ett sparat projekt öppnades igen.** Felet kom in med stödet för flera planer
  (0.1.39): när QGIS läser in ett sparat projekt är lagerträdet ännu inte återställt när lagren läggs till, så
  pluginet hittade inga planlager och kopplade aldrig på dem. Nu kopplas planen på när projektet är färdigläst.

## [0.1.41] – reglerar annan detaljplan

- **Ny knapp "Reglerar annan plan…" i tilldelningsdialogen, för egenskapsbestämmelser.** Anger att bestämmelsen
  reglerar (hör ihop med) en annan detaljplan (`reglerarDetaljplan`, Nationell informationsspecifikation
  Detaljplan 4.1), t.ex. vid samordning mellan grannplaner. Fältet fanns i modellen och exporterades aldrig till
  NGP eftersom det inte gick att fylla i. Välj bland andra laddade planer, eller skriv in identiteten (UUID)
  direkt om planen inte är laddad här.

## [0.1.40] – snappning mot korsningar slås på automatiskt

- **Snappning mot korsningar ("Tillåt snappning mot korsande linjer") slås nu på automatiskt när redigeringen
  startar**, precis som den vanliga snappningen – annars missar man lätt att två ritade linjer (t.ex. en
  egenskapsgräns över en användningsgräns) ska mötas exakt där de korsar utan att dela en nod.

## [0.1.39] – flera planer samtidigt, kvalitetsbeskrivning och ett tomt projekt sparas som sin egen fil

- **Flera planer kan nu vara laddade i samma projekt samtidigt.** Tidigare hamnade båda planernas lager osorterat i
  projektet om man öppnade en andra plan medan en första redan var laddad, och pluginets verktyg kunde då tyst agera
  på fel plans lager (de letade bara efter "ett lager för tabellen X", oavsett vilken plan det hörde till). Nu är
  alltid en av de laddade planerna **aktiv** – det är bara den pluginets verktyg (rita, tilldela, kontrollera,
  leverera) jobbar mot – och Ny detaljplan/Öppna/Importera lägger till planen bredvid eventuella redan laddade
  planer i stället för att ersätta dem, och gör den nya aktiv.
- **Ny meny: Stäng aktiv plan.** Tar bort den aktiva planens lager ur projektet (rör inte filen/databasen den kom
  från). En av de andra laddade planerna, om någon, blir aktiv i stället.
- **Pennan frågar vilken plan som ska redigeras om fler än en är laddad.** Annars (det vanliga) startar
  redigeringen direkt som förut.
- **Ny meny: Byt aktiv plan…** Byter aktiv plan utan att starta en redigeringssession – t.ex. för att kontrollera
  eller leverera en annan laddad plan än den man senast redigerade.
- Checka ut/in håller nu reda på varje laddad databasplans egen utcheckningsstatus när man växlar aktiv plan, så
  att flera utcheckade databasplaner kan vara laddade samtidigt utan att blanda ihop varandras lås. Att checka ut
  och checka in flera planer samtidigt är bara testat mot låtsasdatabaser, inte mot en riktig (se
  [Kända begränsningar](docs/kanda-begransningar.md)).
- **Syns nu vilken plan som är aktiv när flera är laddade**: QGIS egen fönstertitel (och projektets namn) följer
  den aktiva planen och statusraden visar "Plan: <namn>" längst fram. Syns bara när det faktiskt finns fler än en
  laddad plan att blanda ihop.
- **Planens uppgifter, Topologikontroll, Kontrollera planen och Leverera till NGP har en egen rad för att se och
  byta aktiv plan**, direkt i dialogen (en lista högst upp, bara synlig när fler än en plan är laddad).
  Topologikontroll, Kontrollera planen och Leverera till NGP läser om sina resultat för den nya planen; Planens
  uppgifter (som har mycket mer tillstånd över flera flikar) stänger och öppnar sig på nytt för den.
- **Ny flik "Kvalitet" i Planens uppgifter**, och en ny knapp "Kvalitet…" i tilldelningsdialogen (per bestämmelse):
  digitaliseringsnivå, beskrivning av nivå, korrigerade gränser, kontrollerat planeringsunderlag, användbarhet
  och beskrivning av användbarhet (Nationell informationsspecifikation Detaljplan 4.1). Fälten fanns redan i
  modellen och exporterades till NGP, men gick inte att fylla i någonstans i pluginet och skickades alltid tomma.
  Digitaliseringsnivå och användbarhet förifylls med *komplett* respektive *god* (det vanliga: ritas direkt i
  rätt lägesnoggrannhet) – ändra bara om det inte stämmer.
- **Kontrollerar nu kvalitetsbeskrivning vid laga kraft** (digitaliseringsnivå och användbarhet, för planen och
  för varje bestämmelse): syns i checklistan i Planens uppgifter och som fel i Kontrollera planen om de saknas.
  Detta krav fanns redan dokumenterat (se [ngp-regler.md](docs/ngp-regler.md)) men kontrollerades inte förut.
- **Rättat: började man i ett tomt, osparat QGIS-projekt (t.ex. med en grundkarta tillagd) och skapade en ny
  detaljplan, hamnade planens egna projektfil på disk med bara planens lager – den öppna kartan (med grundkartan)
  förblev osparad.** Nu sparas det öppna projektet som den nya planens projektfil i det fallet, så att allt hänger
  ihop i en och samma fil. Är kartan redan sparad som något annat rörs den filen inte (planens egen projektfil
  skapas då bredvid, som tidigare) – det är bara ett tomt/aldrig sparat projekt som adopterar den nya filen.
  Gäller både Ny detaljplan och Importera leverans.

## [0.1.36] – bortstädning av döda ritkommandon från den gamla kommandoraden

- **Tagit bort oanvändbar kod**: PL/Cirkel/Rektangel/Flytta/Kopiera/Längd/Vinkel (de gamla ritkommandona från den
  textbaserade kommandoraden) gick inte längre att nå sedan kommandoraden själv togs bort, men knapparna/koden
  bakom dem låg kvar oanvänd. Upptäcktes vid en dokumentationsgenomgång: användarhandledningen beskrev dem
  fortfarande som en fungerande del av verktygsfältet. Koden (och motsvarande tester) är nu helt borttagen, och
  användarhandledningen uppdaterad för att matcha det verkliga verktygsfältet.

## [0.1.35] – CAD-aktiveringen fäster nu även efter en full omstart

- **Rättat: Avancerad digitalisering slog ibland inte på med pennan längre efter en omstart av både QGIS och
  datorn.** Ett första försök (köra aktiveringen om varje gång verktygsfälten uppdateras, inte bara vid
  redigeringsstart och verktygsbyte – samma idé som löste ikonstorleken, 0.1.28) räckte inte heller: loggning
  visade att `enable_action.trigger()` kördes men inte fastnade (knappens ikryssade läge ändrades inte) när den
  anropades direkt synkront från verktygsbytet – QGIS hann inte bli klar med sin egen aktivering av det just
  valda ritverktyget än, samma sorts race som `dock.hide()` hade (0.1.31). Själva triggningen skjuts nu upp till
  nästa varv av händelseloopen (`QTimer.singleShot(0, ...)`), så QGIS hinner bli klar först.

## [0.1.32] – Topologikontroll varnar nu även för obestämda ytor

- **Topologikontroll visar nu även "Saknar bestämmelse" som fel**, för ytor som är ritade (och alltså täcker sin
  del av planen geometriskt) men inte fått någon bestämmelse – syntes annars bara som ett rött snedstreck i
  kartan tills man körde hela valideringen (Kontrollera planen). Samma kontroll som redan fanns där
  (`validation.check_hierarchy`), nu bruten ut till en egen funktion (`validation.unassigned_areas`) som
  återanvänds av topologikontrollen.

## [0.1.31] – panelen döljs inte längre när Avancerad digitalisering slås på

- **Rättat: Avancerad digitalisering slog ibland inte på med pennan längre.** Det uppskjutna `dock.hide()` som
  döljer sidopanelen efter aktivering (så den inte dyker upp av sig själv) visade sig ibland hindra att
  aktiveringen fäster på riktigt. Panelen döljs inte längre alls – bättre att den syns än att funktionen inte
  går igång. Gäller både Avancerad digitalisering och Floater.

## [0.1.30] – fyll-knapparna tillbaka i det övre verktygsfältet

- **Fyll användning och Fyll egenskap sitter nu i både det övre verktygsfältet och i den nedre raden** – samma
  knappar på båda ställena (som Markera/Avmarkera alla/Text sedan tidigare).

## [0.1.29] – indexera om bestämmelser, redigera efter tillägg, finare linjesymboler

- **Ny knapp "Indexera om" i tilldelningsdialogen.** Indexsiffran i en beteckning (t.ex. F1/F2) sätts när
  bestämmelsen läggs till och följer INTE med om man flyttar om ordningen i listan med ▲/▼ efteråt (▲/▼ styr bara
  teckenordningen i beteckningen, t.ex. BC/CB) – det kunde bli "F2 F1" i stället för "F1 F2". Knappen numrerar om
  siffrorna efter listans nuvarande ordning. Samma bestämmelse ska ha samma beteckning överallt i planen, så
  omindexeringen räknas om på alla ytor som delar den, men bara inom det talområde ytans egna bestämmelser redan
  använder (F1/F2 byter bara plats med varandra – andra ytors bestämmelser med samma bokstav men andra tal rörs
  inte).
- **Formuleringen på en redan tillagd bestämmelse kan redigeras.** Detta gick redan att göra via knappen
  "Ändra…" i tilldelningsdialogen (samma dialog som vid tillägg, med samma kryssruta "Anpassa formuleringen") –
  inget nytt behövde byggas.
- **Egenskapslinjens teckenförklaring (utfartsförbud, stängsel) visar nu också gränslinjen punkterna ligger på**
  (normalt en användningsgräns), inte bara lösryckta punkter som tidigare – stilbibliotekets symbol har bara
  punkter, ingen egen linje. Punkternas diameter är också något mindre (8→6 punkter).
- **Rättat: symbolerna på fastighetsindelningslinjen kunde hamna tätt intill varandra.** Där kantlinjen delas upp
  i flera bitar (gemensamma kanter mot planområdet/användningen klipps bort, se
  `symbology.hierarchical_boundary`) tvingade symbolen fram en extra markör i varje bits båda ändar utöver de
  jämnt fördelade – vilket gav två tvärställda fyrkanter tätt intill varandra där bitarna möttes. Bara jämnt
  fördelade markörer nu, och något mindre (6→5 punkter).
- **Användningsrutorna i teckenförklaringen (t.ex. G₁) är lite bredare som standard** (15→18 mm vid A1).
- **Rättat: stor lucka mellan bestämmelse och formulering för koder utan egen symbol (t.ex. F1/F2) när planen
  också hade utfartsförbud eller stängsel.** Gränslinjen med punkter (se ovan) behöver en bredare bit för att
  punkterna ska synas, men den bredden drog tidigare med sig textstarten för HELA teckenförklaringens kolumn –
  även rader som inte alls ritar en linje. Koder och färg-/mönsterrutor håller nu sitt eget textstartläge,
  oberoende av hur breda gränslinjerna behöver vara.

## [0.1.28] – ikonstorleken höll inte efter en omstart av QGIS

- **Rättat: 0.1.27:s ikonstorleksfix höll bara tills QGIS startades om.** `iface.iconSize()` gav ett för litet
  värde när verktygsfältet byggs i `initGui()` direkt efter en omstart av QGIS (innan huvudfönstret hunnit
  tillämpa den sparade inställningen på riktigt) – ett engångsvärde vid start räckte alltså inte. Läses nu om
  varje gång verktygsfälten uppdateras (`refresh()`, som körs vid varje ändring, bl.a. när en plan öppnas), inte
  bara en gång vid start.

## [0.1.27] – rätt ikonstorlek i den nedre verktygsraden

- **Rättat: den nedre verktygsraden kunde bli mycket mindre än resten av QGIS** om man ställt in en annan
  ikonstorlek än standard (Inställningar → Alternativ → Allmänt). Både den och verktygsfältet högst upp använde
  ett fast värde (28×28) i stället för QGIS egen, aktuella ikonstorlek (`iface.iconSize()`) – verktygsfältet
  högst upp fick ändå rätt storlek eftersom QGIS självt justerar sina egna, dockade verktygsfält, men den
  flytande nedre raden (inte dockad i QGIS) gjorde det inte. Båda hämtar nu `iface.iconSize()` i stället.

## [0.1.26] – delat PostGIS-schema, kartan ersätts inte längre

- **Rättat: avaktiverar man en aktiv ritknapp (Planområde/Användning/Egenskapsyta m.fl.) fortsatte QGIS eget
  ritverktyg ändå fånga klick i kartan**, trots att knappen visade "av" – man kunde fortsätta rita samma objekt.
  Gäller både när man klickar knappen igen för att stänga av den, och när den blir otillgänglig medan den är
  aktiv (t.ex. om hierarkin ändras mitt i en pågående ritning). Byter nu till panorera-verktyget på riktigt i
  båda fallen, vilket avslutar den pågående digitaliseringen precis som att byta ritverktyg alltid gör.
- **Nytt andra verktygsfält, flytande ovanpå kartvyn längst ned.** Ett urval knappar i stället för ett textfält
  med kommandonamn (den tidigare kommandoraden, där man skrev ett kommando och tryckte Enter, är borttagen – det
  visade sig svårt att göra pålitligt). Byggd som ett riktigt verktygsfält (samma sorts `QToolBar` och
  ikonstorlek, 28×28, som verktygsfältet högst upp), men flytande som en listlös, halvgenomskinlig panel
  centrerad längst ned i kartvyn – inte dockad i QGIS huvudfönster (ett dockat försök gjordes och byttes tillbaka;
  gick inte att dra runt, det behövdes inte). **Osynlig som standard, visas hela tiden under en pågående
  redigeringssession** (och bara då) – annars är den bara i vägen. Innehåller hittills **Markera**,
  **Avmarkera alla**, **Text** (samma knappar som i verktygsfältet högst upp, se nästa punkt), **Fyll
  användning**, **Fyll egenskap**, **Dela objekt**, **Lägg till hål**, **Slå ihop valda objekt**,
  **Brytpunkter** (för det aktiva lagret), **Trimma/Förläng objekt**, samt **Spårning**, **Parallell** och
  **Vinkelrätt**; fler knappar läggs till efter hand.
- **Markera, Avmarkera alla och Text sitter i både verktygsfältet högst upp och i den nedre raden** – samma
  knappar på båda ställena (en `QAction` kan sitta i flera verktygsfält samtidigt).
- **Parallell/Vinkelrätt/Spårning är exakt samma knappar som QGIS egna** – Parallell/Vinkelrätt är desamma som i
  panelen Avancerad digitalisering (`mParallelAction`/`mPerpendicularAction`), Spårning densamma som i
  snappningsverktygsfältet (`EnableTracingAction`) – inte egna ombyggnader av dem. Tidigare försök att själv klicka
  fram en kant och räkna ut/låsa vinkeln för Parallell/Vinkelrätt gav bl.a. en oändligt lång, "fastnaglad" linje som
  läckte in i en helt annan, senare ritning, och visade inte rätt ikryssat/aktivt läge i verktygsraden. Eftersom det
  nu är bokstavligen samma knappar visar de alltid samma (korrekta) läge, oavsett var man klickar dem – och all
  logik sköts av QGIS själv, precis som när man använder panelerna direkt.
- **Längd/Vinkel visas nu som flytande, redigerbara rutor vid muspekaren under ritning, som i AutoCAD**
  ("Floater" – en funktion som redan fanns i QGIS egen panel Avancerad digitalisering, bara aldrig påslagen som
  standard). Tryck Tab för att växla mellan rutorna, skriv för att ändra värdet. Påslagen automatiskt, ingen egen
  knapp behövs. XY-koordinaterna i den är avstängda (bara längd/vinkel är relevanta för planritning), och själva
  panelen (sidopanelen, inte rutorna på kartan) hålls dold – den behöver inte dyka upp bara för att man börjar
  redigera.
- **Avancerad digitalisering slås på automatiskt när man börjar redigera** (annars är den avstängd som standard
  och Parallell/Vinkelrätt/Floater fungerar inte förrän man råkar öppna panelen själv) – utan att panelen
  (sidopanelen) dyker upp av sig själv. **Rättat:** slog inte på riktigt förrän vi bytte från att bara kalla
  Python-metoden `dock.enable()` till att trigga den riktiga på/av-knappen (`mEnableAction`) – samma mönster som
  löste Floater tidigare – och det räckte inte heller: "fäster" bara på riktigt när ett ritverktyg faktiskt är
  aktivt, så den slås på både vid redigeringsstart och varje gång ett ritverktyg (PL, pennan m.fl.) väljs. Inte
  ens det räckte: att dölja panelen direkt efter aktiveringen avbröt QGIS egen uppdatering av knapparna i den
  (konstruktionsläge, parallell, vinkelrätt m.fl. förblev gråa) – döljandet skjuts nu upp till nästa varv av
  händelseloopen i stället.
- **Snappning slås på automatiskt när man börjar redigera** – Parallell/Vinkelrätt/Spårning kräver det för att
  fungera alls, men det behövs ingen egen knapp för det i verktygsraden.
- **Dela objekt** och **Trimma/Förläng objekt** tillagda i den nedre verktygsraden (QGIS egna verktyg, inte
  ombyggda).
- **PostGIS: delat schema per flera planer.** Tidigare fick varje plan ett eget schema. Nu väljer man ett schema och
  en plan-id: planer i samma schema delar tabeller (en `plan`-kolumn skiljer deras rader åt) och måste därför dela
  koordinatsystem. Nya planer i ett befintligt schema lägger bara till sina rader; inget schema tas bort vid fel om
  det redan fanns sedan tidigare. Öppna-dialogen listar först scheman, sedan planerna i det valda schemat.
  Utcheckning/incheckning låser och skriver bara den egna planens rader i de delade tabellerna.
- **Rättat:** incheckning av en andra plan i samma schema kunde krascha med "duplicate key value violates unique
  constraint" på `fid`. Den lokala kopian har sin egen, från noll räknade `fid`, som INTE längre skrivs in rakt av i
  den delade tabellens gemensamma `fid`-sekvens vid incheckning (databasen tilldelar själv en ny). Ingenting i
  pluginet pekar mellan tabeller via `fid` – all koppling sker via `objektidentitet` (UUID).
- **Ny detaljplan…/Importera leverans (JSON)…** ersätter inte längre hela projektet. De lägger bara till planens
  grupplager i den redan öppna kartan (t.ex. en grundkarta ligger kvar); fanns det redan en plan från pluginet laddad
  ersätts den (för att undvika tvetydighet om vilken plan verktygen jobbar mot), men allt annat rörs inte.
- **Nya ritkommandon i verktygsfältet, som i CAD-program:** PL (rita – väljer typ om flera är möjliga), Cirkel och
  Rektangel (på ett ytlager, med QGIS egna formverktyg), Flytta och Kopiera (på det som är markerat), samt Längd,
  Vinkel, Parallell och Vinkelrätt (öppnar/fokuserar QGIS egen panel Avancerad digitalisering; Parallell/Vinkelrätt
  låter dig klicka på en befintlig linje eller kant i kartan och låser vinkelfältet till den kantens vinkel, eller
  90° mot den). Spåra och offset-under-spårning behövs inte byggas separat: de finns redan i QGIS egen Avancerad
  digitalisering, aktiva så fort man ritar med pennan.

## [0.1.25] – kommandorad

- **Ny kommandorad**, som i CAD-program: dockas längst ned i huvudfönstret. Skriv ett kommandonamn eller en kortform
  (t.ex. `m` för Markera, `eg` för Egenskapsyta) och tryck Enter för att aktivera verktyget – samma knappar som i
  verktygsfältet, med samma villkor för när de får användas. Rutan visar vilket verktyg som är aktivt just nu, eller
  (med röd text) varför ett kommando inte gick. Escape kör kommandot `esc` (avmarkera alla). Döljs/visas via
  **Rita Detaljplan → Kommandorad**.

## [0.1.24] – avmarkera alla är grå utan redigeringssession

- **Avmarkera alla** är grå (liksom Markera och Text) när ingen redigeringssession pågår, i stället för att vara
  tillgänglig så fort en plan är öppen.

## [0.1.23] – importikonen bort ur verktygsfältet, avmarkera alla tillbaka

- **Importera leverans (JSON)** finns bara i menyn Rita Detaljplan igen, inte längre som ikon i verktygsfältet.
- **Avmarkera alla** är tillbaka som knapp i verktygsfältet, bredvid *Markera* (utöver högerklick, som fortfarande
  fungerar).

## [0.1.22] – egenskaper klipps automatiskt vid fel användningsform

- **Rättat:** en egenskapsyta som ritats över två användningsytor innan båda fått sin bestämmelse, där den ena sedan
  fick en annan användningsform (t.ex. allmän plats) än egenskapens bestämmelse (t.ex. kvartersmark), klipps nu
  automatiskt till den del som fortfarande ligger på rätt form. Tidigare visades bara en varning och egenskapen
  låg kvar oförändrad över båda ytorna.
- Ligger egenskapen helt på fel användningsform (inget giltigt kvar att klippa till) lämnas den orörd som förut, och
  syns i *Kontrollera planen*.

## [0.1.21] – rätt yta markeras, längre ledlinje

- **Rättat:** *Visa i kartan* för "planområdet saknar användning" markerade alltid hela (det först ritade)
  planområdet, inte den del som faktiskt saknade användning. Med flera planområden kunde det till och med peka på
  fel planområde. Nu markeras den exakta, felande delen, och rätt planområde när det finns flera.
- Ledlinjen som ritas när en bestämmelses text dragits utanför sin yta slutar nu längre in i ytan (3,5 mm i stället
  för 1,5 mm på papperet i referensskalan).

## [0.1.20] – importknapp i verktygsfältet

- **Importera leverans (JSON)** finns nu också som ikon i verktygsfältet, bredvid *Ny detaljplan* och *Öppna*, inte
  bara i menyn.

## [0.1.19] – importera en leverans (JSON)

- Ny meny-post **Importera leverans (JSON)…**: skapar en ny detaljplan från en leverans i Lantmäteriets JSON-format
  (samma form som pluginet exporterar, Nationell informationsspecifikation Detaljplan 4.1). Filen kan komma från ett
  annat verktyg, t.ex. ArcGIS Pro, så länge den följer specifikationens struktur.
- Planområdet, användnings- och egenskapsytorna (med sina bestämmelser, motiv och eventuella egen formulering),
  beslutsinformationen och handlingarna läses in. Bestämmelser vars katalogreferens inte finns i den laddade
  planbestämmelsekatalogen kan inte tolkas: ytan skapas ändå utan den bestämmelsen, och det listas i meddelandefältet.
- Har leveransen fler än ett beslut importeras bara det första (bara en rad kan redigeras i pluginet ännu).

## [0.1.18] – ledlinjen slutar inne i ytan

- Ledlinjen som ritas när en bestämmelses text dragits utanför sin yta slutar nu en bit inne i ytan (1,5 mm på
  papperet) i stället för på begränsningslinjen. Är ytan smal slutar den högst vid ytans mitt.

## [0.1.17] – enklare sparfråga

- Frågan när man avslutar redigeringen (spara eller kasta) visar inte längre en lista över vad som återstår före
  leverans till NGP eller laga kraft. Det syns redan i *Planens uppgifter* och i kontrollen mot NGP.

## [0.1.16] – handlingar enligt specifikationen

- Kraven på handlingar följer nu Lantmäteriets specifikation (Nationell informationsspecifikation Detaljplan 4.1):
  vid laga kraft krävs en planbeskrivning (DP-0005) och minst en beslutshandling som **innehåller** plankartan
  (DP-0014, DP-0017). Före laga kraft är de valfria men saknas de visas en varning (tidigare fel).
- En beslutshandling kan ha flera innehåll (plankarta, beslutsprotokoll, övrigt), som specifikationen tillåter: ett
  protokoll som också innehåller plankartan räcker vid laga kraft. Äldre planer med ett enda värde läses som förut.
- Felkoderna är rättade: saknad planbeskrivning är DP-0005 och saknad plankarta DP-0014 (tidigare DP-0005 för båda).

## [0.1.15] – delade ytor behåller bestämmelserna, kalender, krav på handlingar

- Delas en yta (t.ex. en användningsyta) behåller nu **båda delarna ytans bestämmelser**; tidigare följde bara
  egenskapsbestämmelserna med. Den nya delen får kopior med egna identiteter.
- **Markera** och **Text** är gråa när ingen redigeringssession pågår (och släpps när redigeringen avslutas).
- Alla **datumrutor** har en kalenderknapp som öppnar en kalender att välja datum i. I rutan för laga kraft läggs det
  valda datumet till efter de som redan står där.
- **Planbeskrivning och beslutshandling** (vanligtvis plankartan) krävs för leverans till NGP: de saknas i
  checklistan och i *Kontrollera planen* (fel). När status är laga kraft får fliken *Handlingar* ett kryss tills
  beslutshandlingen är plankartan.

## [0.1.14] – motiv till planbestämmelser i Planens uppgifter

- Ny flik **Motiv till planbestämmelser** i *Planens uppgifter*: alla använda planbestämmelser listas (en rad per
  bestämmelse) och motivet fylls i på ett ställe. Motivet gäller alla ytor som har bestämmelsen, och en bestämmelse
  som läggs på en ny yta får det motiv som redan finns.
- Motivet krävs först vid laga kraft: då blir tomma motiv gula och fliken får ett kryss. Sparandet blockeras aldrig.
- Motivrutan är borttagen ur *Välj planbestämmelse*, och knappen heter nu *Anpassa formulering…*. Ändrar man värdena
  på en bestämmelse behåller den sitt motiv.

## [0.1.13] – delning följer hierarkin

- Delar man en användningsyta med QGIS delaverktyg delas nu även egenskapsytor och egenskapslinjer som ligger på båda
  sidor om delningen, så att varje del hör till användningen på sin sida. Delar man ett planområde delas användningar,
  egenskapsytor och egenskapslinjer på samma sätt. Delarna av en egenskap behåller sina bestämmelser.
- En del av ett delat planområde är ett eget planområde med egen identitet.

## [0.1.12] – sekundär egenskapsgräns

- Ny knapp för **sekundära egenskapsområden**. De avgränsas med sekundär egenskapsgräns (streck och plustecken enligt
  Boverkets allmänna råd BFS 2020:6), som får korsa en vanlig egenskapsgräns utan att påverka den.
- Sammanfaller en sekundär och en vanlig egenskapsgräns ritas de ovanpå varandra (tidigare dolde en gräns den andra);
  sammanfaller de med en användningsgräns ritas bara användningsgränsen.
- Bestämmelser på sekundära egenskapsområden levereras till NGP med `sekundarEgenskapsgrans`, och *Sekundär
  egenskapsgräns* kommer med bland gränslinjerna i teckenförklaringen när planen har sådana.

## [0.1.11] – egenskapstexter inom sin yta och omformbara textrutor

- Egenskapsbestämmelsernas text placeras i första hand inom den egna egenskapsytan och radbryts efter ytans bredd, men
  lägger sig inte över användningens text (tidigare hamnade den en bit under användningens text, ofta utanför ytan).
- Med textverktyget kan textrutan för en egenskapsbestämmelse omformas: markera texten och dra i ett av hörnen.
  Texten radbryts efter rutans bredd. Bokstävernas storlek ändras aldrig av verktyget, bara i skalningsinställningarna.
- Planer får schemaversion 7 (två nya fält för textens bredd och för sekundär egenskapsgräns). Äldre planer uppgraderas
  automatiskt när de öppnas.

## [0.1.10] – ny topologikontroll, genomförandetid högst 15 år, sparande

- **Topologikontrollen** är grå medan en redigering pågår (den görs på den sparade planen) och dialogen har fått samma
  utseende som *Kontrollera planen*: en lista med fel och varningar, utan förklaringstext överst. Förslagen på
  ändringar av brytpunkter och glapp står i listan (ikryssade); planområde utan användning visas som fel och kvartersmark
  utan egenskapsområden som varning.
- **Genomförandetiden** kan högst vara 15 år (180 månader); högre värden går inte att välja.
- **Rättat:** efter att man sparat startade pluginet om redigeringen av användningsytorna och nollställde texternas
  läge, så man behövde spara flera gånger. Nu räcker en gång och texternas läge finns kvar.

## [0.1.9] – flera planområden

- En plan kan ha flera separata planområden. Ett nytt planområde läggs inte längre in i det första utan är en egen yta
  som hör till samma plan (samma uppgifter) och kan markeras och tas bort för sig. Överlapp med ett befintligt
  planområde klipps bort; en yta helt inom ett befintligt planområde tas bort.
- Tas ett av flera planområden bort försvinner eller beskärs användningarna som låg på det (och därmed deras
  egenskaper och bestämmelser); resten av planen påverkas inte.
- Leveransen är fortfarande en plan, med planområdena som delar av dess geometri.

## [0.1.8] – datum försvinner inte längre, obligatoriska rutor är gula

- **Rättat:** ett sparat datum (t.ex. *Datum påbörjat*) visades efter nästa sparande som en obegriplig kod i rutan och
  hindrade sparande. Datumen läses nu in som ÅÅÅÅ-MM-DD, även för datum på handlingar.
- Obligatoriska rutor i *Planens uppgifter* (kommun, namn, syfte, genomförandetid, datum påbörjat) är gula tills de
  fyllts i och har en röd asterisk vid namnet. Ett felskrivet datum får en svagt röd ruta.
- *Datum påbörjat* finns nu i checklistan inför leverans.

## [0.1.7] – bättre sökning och mindre rutor i Tilldela bestämmelser

- Sökrutan för att välja bestämmelse hittar nu ord var som helst i texten, inte bara det första, och flera ord i
  valfri ordning (t.ex. "byggnad mark" hittar "Marken får inte förses med byggnad"). Rubriker visas aldrig som
  sökträffar.
- Förslagslistan och rullistan är bredare, så långa bestämmelsetexter inte klipps av, och fler rader syns utan att
  behöva rulla.
- Rutan med redan tilldelade bestämmelser är mindre; en rullist syns bara om den behövs.

## [0.1.6] – rektangelmarkering, klickbar fyllning och rörlig text

- **Markera** kan nu även dra en rektangel för att markera flera ytor/linjer på en gång. Ctrl-klick fungerar nu som
  Skift-klick för att lägga till i markeringen, och högerklick avmarkerar allt. Knappen *Avmarkera alla* är borttagen
  (räcker inte längre ett syfte).
- **Fyll resten** för användning är nu ett klickverktyg precis som för egenskapsytor: klicka i den del av planområdet
  som saknar användning. Är det uppdelat i flera skilda bitar fylls bara den du klickar i.
- **Fyll resten** och **Planbestämmelser** stänger nu av sig själva när de använts en gång; man behöver inte längre
  klicka på knappen igen för att sluta.
- **Bestämmelsernas text** kan flyttas utanför sin yta. Gör den det ritas automatiskt en tunn, svart ledlinje till
  ytan.

## [0.1.5] – topologikontrollen är tillbaka

- Knappen för topologikontroll finns i verktygsfältet igen: föreslår att flytta brytpunkter till planområdets eller
  varandras brytpunkter, och stänger små glapp mellan gränser – även mellan en egenskapsyta och den användning den
  ligger på (den vanligaste orsaken till att en gräns ser olika tjock ut på olika ställen i kartan).
- Dialogen visar nu också om hela planområdet har en användning, med en knapp som fyller det som saknas.

## [0.1.4] – borttagning följer hierarkin

- Tar du bort planområdet försvinner alla användningsytor, egenskaper och bestämmelser. Tar du bort en användningsyta försvinner egenskaperna på den och deras bestämmelser; en egenskap som ligger på flera användningar beskärs till det som finns kvar. Meddelandefältet berättar vad som togs bort.

## [0.1.3] – ett namn på verktygsfältet

- Menyposten som visar och döljer verktygsfältet, och verktygsfältets namn i QGIS lista över verktygsfält, heter bara *Rita Detaljplan*.

## [0.1.2] – namn på verktygsfälten

- Verktygsfältet i kartvyn heter nu *Rita Detaljplan* (tidigare *Planbestämmelser*).
- Verktygsfältet i layoutdesignern och dess post i *Visa*-menyn heter *Rita Detaljplan* (tidigare *Verktygsfält för Rita Detaljplan*).

## [0.1.1] – metadata för QGIS pluginförråd

- Beskrivningen i `metadata.txt` är på engelska och e-postadress har lagts till, vilket QGIS pluginförråd kräver.
- Ingen ändring av funktionen.

## [0.1.0] – första publika versionen

Tidig utvecklingsversion (experimentell). Pluginet hette tidigare *Detaljplan NGP*.

### Ritande och bestämmelser
- Ny detaljplan i lokal GeoPackage eller PostGIS-schema (SWEREF 99), med QGIS-projekt och snappning.
- Hierarki planområde → användning → egenskap med regler som beskär och kontrollerar ytor medan man ritar.
- Fyllverktyg, markeringsverktyg (med Avmarkera alla), textverktyg för bestämmelsernas etiketter, referensskala.
- Bestämmelseväljare mot Boverkets planbestämmelsekatalog (medföljande kopia, kan uppdateras), flera bestämmelser per yta,
  automatiska beteckningar.
- Symbologi enligt Boverkets föreskrifter, inklusive fastighetsindelning, prickmark, plusmark och ringprickad mark.
- Planens uppgifter i en dialog: plan, beslut och handlingar. Genomförandetid är obligatorisk.

### Kontroll och leverans
- Validering mot Lantmäteriets regler (fel, varningar, sådant som återstår) med hopp till felet i kartan.
- Export av leveransen enligt detaljplan 4.1 och uppladdning via Uppdatering-API:et (**ej provad mot riktig miljö**).

### Teckenförklaring
- Skapas i QGIS layoutläge från planens bestämmelser, med genomförandetid sist.
- Inställningar för teckensnitt, storlekar, rutor och avstånd. Eget, stängbart verktygsfält i layoutdesignern.

### Databas
- Utcheckning och incheckning av databasplaner med lås och lokal kopia (**ej provad mot riktig databas**).

### Kända brister
Se [docs/kanda-begransningar.md](docs/kanda-begransningar.md).

[0.1.25]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.25
[0.1.24]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.24
[0.1.23]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.23
[0.1.22]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.22
[0.1.21]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.21
[0.1.20]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.20
[0.1.19]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.19
[0.1.18]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.18
[0.1.17]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.17
[0.1.16]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.16
[0.1.15]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.15
[0.1.14]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.14
[0.1.13]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.13
[0.1.12]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.12
[0.1.11]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.11
[0.1.10]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.10
[0.1.9]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.9
[0.1.8]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.8
[0.1.7]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.7
[0.1.6]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.6
[0.1.5]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.5
[0.1.4]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.4
[0.1.3]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.3
[0.1.2]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.2
[0.1.1]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.1
[0.1.0]: https://github.com/ritaplan/rita-detaljplan/releases/tag/v0.1.0
