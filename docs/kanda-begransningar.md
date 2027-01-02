# Kända begränsningar – Rita Detaljplan

Pluginet är under utveckling. Här står vad som inte är provat mot riktiga system och vad som saknas.
Rapportera gärna vad du upptäcker under [Issues](https://github.com/ritaplan/rita-detaljplan/issues).

## Inte provat mot riktiga system

Pluginet har automatiska tester (se [Utveckling](utveckling.md)), men flera delar har bara körts mot låtsassystem:

- **Leverans till NGP.** Uppladdningen via Lantmäteriets Uppdatering-API är byggd efter specifikationen
  (`spec/uppdatering-api-1.1.yaml`) och testad mot en låtsasserver, men **aldrig mot Lantmäteriets riktiga
  verifieringsmiljö**. Mediatypen `application/vnd.lm.detaljplan.v4+json` är ett antagande, och tokentjänstens adress har
  bara fungerat för sökningen (se nedan), inte provats för leverans. Kräver dessutom producentbehörighet. Att spara
  leveransen som JSON-fil och skicka den för granskning fungerar oberoende av detta. Att en plan som
  levereras igen ersätter den förra, och att versionsnumret höjs så som pluginet gör, är inte heller provat mot NGP.
  Specifikationen säger inte när versionen ska höjas. En plan som levererats med ett annat program, eller med en äldre version av
  pluginet, räknas som levererad först när den levererade filen har importerats som *Samma plan*.
- **Kontrollen mot JSON-schemat.** *Kontrollera planen* kontrollerar leveransfilen mot Lantmäteriets JSON-schema, men
  först när inga andra fel finns. Kontrollen är pluginets egen (inget extra paket behövs) och klarar de delar av JSON
  Schema som Lantmäteriets scheman använder. Lantmäteriets `geojson-1.1.json` följer inte med; GeoJSON-delarna
  kontrolleras mot pluginets egen motsvarighet efter GeoJSON-standarden, som kan vara mindre sträng på någon punkt.
- **Kontrollen mot NGP** (molnen i kolumnen NGP i databashanteraren, som görs automatiskt när den öppnas) frågar Lantmäteriets Sök-API för detaljplaner
  (`detaljplan-api-2.2`) med planens objektidentitet och, för planer som inte hittas på id, med kommunens planer
  (matchning på beteckning, datum för laga kraft och namn). Den är provad mot produktionsmiljön med en konsumentnyckel,
  men inte mot Verifieringsmiljön, och hur NGP anger status är inte bekräftat (specifikationen ger ingen lista). En träff
  under annat id är *trolig*, inte säker. Planer som saknar objektidentitet kan inte frågas på id, och ett svar är bara
  ett ögonblick: det sparas inte i planen.
- **PostGIS.** Att skapa och öppna planer i en databas och att **checka ut och checka in** är testat mot en
  låtsasdatabas och prövat mot en riktig PostGIS-databas, men inte i alla tänkbara miljöer och upplägg. Prova
  först på en testplan och gör säkerhetskopia av schemat innan du checkar in en viktig plan. Behörigheterna för delade
  scheman är provade mot PostgreSQL 18 med roller utan egen inloggning (`SET ROLE`) och mot PostgreSQL 16 med egna konton
  för ägare, redaktör och läsare.
- **Layoutdesignern.** Knapparna för teckenförklaring i layoutläget har testats med en låtsasdesigner, inte i alla
  QGIS-versioner. Rapportera om verktygsfältet eller menyposten saknas hos dig.
- **AI-assistenten.** Kopplingen till Claude är provad med Claude-appen på Windows 11. Kopplingen till ChatGPT är provad med
  OpenAI:s Codex-program på Linux, men inte med ChatGPT-appen eller på Windows. Ingen av dem är provad på macOS. AI:n styr bara
  Rita Detaljplans egna fönster, inte QGIS egna eller andra tilläggs.
- **Bestämmelser från en pdf.** AI:n kan läsa fel, särskilt i inskannade äldre planer. Att förstora en pdf är inte provat med
  Claude-appen eller ChatGPT-appen, och det är osäkert om ChatGPT visar bilder från pluginet för AI:n. Bestämmelser som inte
  är lagda på en yta sparas i QGIS-projektet, inte i planens fil eller i databasen. De följer alltså inte med till en annan dator
  utan projektet.
- **Passa in en plankarta med AI.** Finjusteringen är provad mot riktiga fastighetsgränser på 17 äldre plankartor i en kommun, med
  passpunkter som lästs av ungefär en halv till en millimeter fel. 13 kartor finjusterades och hamnade 0,04 till 0,5 meter från kommunens
  digitala plan. För fyra avstod pluginet, och då ligger kartan efter passpunkterna. Med gränser från fel plan avstod pluginet varje gång.
  Passpunkterna var simulerade utom på en karta, där AI:n läste av dem själv.
  Verktyget är provat i QGIS på Windows, men inte med ChatGPT. Kartor som är skeva på olika sätt i olika delar går inte att räta ut.
- **DXF-exporten.** Filen är provad i DWG TrueView och LibreCAD 2.2.0 och kontrollerad med programbiblioteken ezdxf och GDAL, men inte
  provad i AutoCAD eller QCAD. LibreCAD ritar gränserna med sina egna streck i stället för filens. Öppnas filen i QGIS visas å, ä och ö
  fel i lagernamnen, eftersom GDAL läser dem med fel teckenkodning. Det gäller också lagret *DETALJPLANEGRÄNS*.
- **Planområdesgränsen till Lantmäteriet.** Filerna följer leveransinstruktionen från juni 2026, men är inte provade hos Lantmäteriet.
- **QGIS-version och system.** Testat med QGIS 4.2.2 och 4.4 på Windows 11 och på Fedora Linux 45 (Workstation Edition).
  Andra versioner och macOS är inte provade.
- **Arkivpaket.** Bevarandemetadatan (`metadata/PREMIS.xml`) är giltig mot Library of Congress schema för PREMIS 3.0 och följer
  Boverkets dataelementkatalog (maj 2026), dess värdelistor och obligatoriska element, men är inte provad mot något e-arkiv.
  Boverkets två exempelfiler är inte giltiga mot schemat (de har bland annat ett `objectCategory`-element som schemat inte
  har) och pluginet följer dem därför inte; se [arkivpaket-revision.md](arkivpaket-revision.md). Katalogen vill lägga planens
  uppgifter i `objectCharacteristics` på planen, men PREMIS tillåter inte det på en representation: pluginet lägger dem i
  `significantProperties` (i ett eget namnrymd med ett eget schema i paketets `schemas/`). Planen är en **representation**,
  som Boverkets specifikation anger, och filerna är filer; en PREMIS-expert menar att modelleringen går att diskutera (till
  exempel mellannivån och relationen mellan planen och filerna, som här är `has Part`/`is Part Of`) och att den kan variera
  med hur ett bevarandesystem är uppbyggt. PREMIS kräver inga bestämda objekttyper. Paketet är **inget E-ARK-/FGS-paket** (ingen `METS.xml`), så en kommun med
  e-arkiv får lägga PREMIS-filen i sitt eget paketeringsflöde, som Boverkets manual beskriver. Formaten saknar
  registernyckel (PRONOM) och metadatafilen har ingen egen kontrollsumma. **Pluginet gör inga filer till PDF/A och kontrollerar
  inte att de är det.** Plankartan och planbeskrivningen ska läggas med som färdiga PDF/A-filer, kontrollerade av användaren
  (till exempel med veraPDF).
- **Teckensnitt.** Teckenförklaringen använder teckensnittet Arial som standard; finns det inte på datorn tar QGIS ett
  annat. Byt teckensnitt under *Inställningar för teckenförklaring*.

## Funktioner som saknas

- **Ändring av en detaljplan.** En plan som redan har ändrats kan importeras med alla sina beslut, och du kan lägga till en ny
  ändring. Ytor som klipps eller delas automatiskt för att du ritar intill räknas inte som ändrade. Listan *Borttaget och ändrat* visar bara det
  som gjorts i pluginet sedan ändringen lades till. Det finns ingen jämförelse i kartan med planen före ändringen, och ingen plankarta där ändringen ritas ovanpå den ursprungliga kartan. Ett beslut tappar kopplingen till bestämmelser som inte finns med i filen, till exempel sådana som har upphävts.
- Import från andra system än Lantmäteriets JSON (Geosecma och Sokigo Focus levererar det formatet).
- **Import från andra verktyg** är provad med 2000 publicerade planer ur NGP (december 2026), men inte med filer direkt
  från Sokigo Focus Detaljplan, Sokigo Gaida eller Aveki myCarta Plan: NGP säger inte vilket verktyg en plan gjordes i.
  Kopplingen mellan egenskap och användning räknas om ur geometrin, så den kan bli en annan än filens
  `reglerarAnvandningsbestammelse` när en egenskapsyta går över flera användningar. Allmän plats ovanpå kvartersmark (t.ex. gata över garage) godtas när bestämmelserna har höjder som
  inte överlappar. I många planer i NGP står höjden bara i formuleringens text, eller så anges bara riktningen (uppåt
  eller nedåt) utan höjd. Pluginet tolkar inte text och gissar ingen höjd: bestämmelserna behålls som de står, och
  kontrollen visar ytan som fel tills höjderna är angivna.
- **3D-vy i QGIS**: bestämmelsernas höjd (kropp och yta med höjdvärde) sparas, kontrolleras och levereras, men ritas
  inte i QGIS 3D-vy. Plankartan är fortfarande en 2D-karta.
- Plankartan som helhet: pluginet skapar teckenförklaringen och exempellayouter (A1–A4, liggande och stående, med karta,
  norrpil, skalstock och titelruta) att utgå från. Kommunens egen plankartemall, med grafisk profil och grundkarta, gör
  du själv i layoutläget.

## Funktionella begränsningar

- **Höjd och kroppar** (schema 11) följer Lantmäteriets vägledning (avsnitt 3.2.2) men är inte provade i NGP:s
  verifieringsmiljö, som inte kan strukturkontrollera kroppar. Höjden gäller bestämmelsen och anges i meter RH2000;
  en kropp är alltid ett lodrätt prisma av ytan (snedställda kroppar från en import förenklas till ett prisma, med en
  anmärkning). En ny användning som ritas över en användning som bara är begränsad i höjdled klipps inte; ger man den
  ingen höjd efteråt säger kontrollen till om överlappet.
- **Egenskapspunkter** (schema 10) är nya och inte provade i NGP:s verifieringsmiljö. Exporten följer schemat
  (`bestammelsegeometri` av typen `punkt`). Markens höjd visas med höjden som beteckning ("+31,8") och som en enda rad
  i teckenförklaringen ("+0,0 Markens höjd över nollplanet"); det är pluginets tolkning av hur höjder brukar visas på
  plankartor. Programmet *Tagga planbeskrivning* listar punktbestämmelserna men ritar inte punkterna i sin karta.
- **De nya lagren i äldre planer.** Hjälpytor och hjälppunkter (schema 9) och egenskapspunkter (schema 10) läggs till när
  en äldre plan öppnas med *Öppna detaljplan (GeoPackage)…*. Öppnar du ett äldre projekt (.qgz) direkt saknar det de nya
  lagren tills planen öppnats på det sättet; knappen för att rita egenskapspunkter är då grå och säger det.
  Uppgraderingen av ett PostGIS-schema är provad mot en riktig databas (PostgreSQL 16 med PostGIS 3.4) med påhittade planer och
  flera användarkonton, men inte mot en kommuns databas: gör en säkerhetskopia av schemat innan en viktig databas uppgraderas.

- **Tagga planbeskrivning söker av sig själv bara motiv under rubriker med temat *Motiv till detaljplanens regleringar*.**
  Motiv som står utspridda under andra teman (till exempel under varje användning i beskrivningen av planen) hittas inte
  automatiskt, för att undvika felkopplingar: en rubrik med stycken som pekar ut en bestämmelse får i stället knappen
  *Räkna som motiv*, och motiven under den kopplas bara av dig, i steg 3. Motiven får då egna bokmärken inuti rubrikens
  eget; det är inte provat mot Lantmäteriets validering att bokmärkena ligger inuti varandra. En motivrubrik som skrivits
  på ett annat sätt känns igen om den liknar de vanliga (*Motiv*, *Motiveringar*, *Skäl till bestämmelserna* …);
  annars väljer du temat för rubriken i listan. Specifikationen kräver inte den avgränsningen.
- **Tagga planbeskrivning utan QGIS** (webbsidan [ritaplan.xyz/tagga.html](https://ritaplan.xyz/tagga.html) och det
  fristående programmet). Plankartan kan vara en GeoPackage eller en JSON-leverans (detaljplan 4.1), också från ett annat
  verktyg. En JSON-leverans saknar planens beteckningar (e1, a1 …), så motiven matchas mot bestämmelserna på deras text,
  vilket ger färre automatiska träffar; resten kopplar du själv. Ett QGIS-projekt (`.qgz`) går inte att öppna på
  webbsidan, eftersom webbläsaren inte kommer åt filerna det pekar på, och en plan som ligger i PostGIS kan inte läsas
  utan QGIS: exportera den till en GeoPackage eller en JSON-leverans. Webbsidan är en **förhandsversion**: den är provad i
  Edge (Chromium) mot en riktig planbeskrivning och ett exempel, **att de taggade kopiorna öppnas i Word är inte provat**,
  och sidan hämtar Pythons motor (Pyodide) från ett publikt nätverk (laddarfilen är låst med en kontrollsumma). Raden för
  att föra över motiven till Rita Detaljplan finns inte utanför QGIS, eftersom pluginet ännu inte kan läsa den
  utbytesfil programmet kan skriva.

- Du kan inte välja administrativa bestämmelser eller bestämmelser från före 2020-10-01 i listorna (inga pågående
  bestämmelser är administrativa, och de äldre saknar geometrityp). En importerad plan byter en gammal
  bestämmelse mot sin efterträdare i dagens katalog när Boverkets hänvisning pekar ut exakt en. Har den flera, eller ingen,
  behåller planen den som den är, med den gamla katalogreferensen och filens egen text, utan översättning. De går inte att
  ändra med bestämmelseväljaren, bara att ta bort. En administrativ bestämmelse ritas som en egenskapsyta utan beteckning.
  Övergångsbestämmelser kan inte levereras och läses inte in.
- Pluginet vet inte om Lantmäteriet tar emot en leverans med en bestämmelse från en äldre katalog eller en administrativ
  bestämmelse: valideringen varnar, men leveransen stoppas inte av pluginet.
- Katalogversionen i en plan sparas i projektet (som digitaliseringsläget), inte i planens data. Öppnas en plan i ett
  annat projekt gäller den senaste versionen tills du väljer om den under *Planens uppgifter*.
- Lägesbestämningsmetodens varianter ligger i en gemensam lista: pluginet kontrollerar inte att varianten hör till den
  valda metoden.
- Bestämmelsevärden lagras som JSON-text i fältet `bestammelsevarde`; ändra dem via bestämmelseväljaren.
- En yta, linje eller punkt i flera delar går att ha i planen, men NGP tar inte emot multigeometrier i en detaljplan
  (reglerna DP-0004 och DP-0018). Exporten skriver därför en geometri per del i samma detaljplan eller bestämmelse. Se
  [ngp-regler.md](ngp-regler.md) för reglerna som kontrollen och exporten följer.
- Objekt som läggs till på annat sätt än med ritverktygen (t.ex. inklistrade) kontrolleras mot hierarkin på samma sätt.
- Flyttar man en egenskap efter att den ritats varnas man om att den inte längre ligger på en användning, men den
  tas inte bort automatiskt (däremot tas egenskaper bort när användningen de ligger på tas bort). Flyttas en användning eller ett planområde beskärs användningen respektive varnas man. Den fullständiga kontrollen görs när du kontrollerar planen.
- **Flera planer kan vara laddade samtidigt, men bara en är aktiv åt gången.** Ny detaljplan/Öppna/Importera lägger
  till planen bredvid en ev. redan laddad plan och gör den nya aktiv; pluginets verktyg (rita, tilldela, kontrollera,
  leverera) jobbar bara mot den aktiva. Är fler än en laddad frågar pennan vilken som ska redigeras (byter aktiv
  plan). *Stäng aktiv plan* tar bort den aktiva planens lager ur projektet (rör inte filen/databasen). Att checka ut
  och checka in flera databasplaner samtidigt är testat både mot låtsasdatabaser och mot en riktig PostGIS-databas.
  Lägger man i stället till PostGIS-lager för en annan plan via QGIS **egen** lagerdialog (inte pluginets
  Öppna-knapp) går detta inte att skydda mot: lagret saknar då pluginets plan-filter och visar alla planers rader i
  samma tabell blandade, och pluginets verktyg ignorerar det helt eftersom det inte känns igen som ett planlager.
