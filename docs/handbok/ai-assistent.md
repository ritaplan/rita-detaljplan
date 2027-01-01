# AI-assistenten

Med AI-assistenten kan du be Claude eller ChatGPT att rita i planen. Du skriver i appen på datorn, och ytorna dyker upp i QGIS.
Du använder ditt vanliga konto. Kopplingen använder MCP, ett öppet sätt för AI-appar att använda andra program.

Öppna planen i QGIS och klicka på <img src="../../rita_detaljplan/icons/ai.svg" width="18" alt="">&nbsp;**AI-assistent** (stjärnorna) i verktygsfältet. En panel öppnas på kartan. Där väljer du vilken
app du vill koppla ihop med. Det går att ha båda.

[![Film: Rita en plan och digitalisera en gammal pdf med AI-assistenten (4 min)](https://ritaplan.xyz/film/detaljplan/ai-assistenten.jpg)](https://ritaplan.xyz/film/detaljplan/ai-assistenten.mp4)

Chattfönstret i filmen är återskapat och svaren är skrivna i förväg. Det som händer i QGIS görs på riktigt med pluginets verktyg.
Planen från 1964 är påhittad, och väntetiderna är bortklippta.

## Installera i Claude

1. Installera Claude-appen från [claude.com/download](https://claude.com/download) och logga in.
2. Klicka på <img src="../../rita_detaljplan/icons/install.svg" width="18" alt="">&nbsp;**Installera** (kugghjulet) i panelen och välj Claude. Appen frågar om tillägget Rita Detaljplan ska installeras: svara ja.

Pluginet lägger tillägget, `rita-detaljplan.mcpb`, i Hämtade filer. Kommer ingen fråga installerar du det för hand: öppna
**Inställningar → Tillägg** (*Settings → Extensions*) i Claude-appen och dra dit filen, eller välj **Avancerade inställningar →
Installera tillägg** (*Advanced settings → Install Extension*).

## Installera i ChatGPT

1. Installera den nya ChatGPT-appen från [chatgpt.com/download](https://chatgpt.com/download), logga in och starta den en gång. Den
   äldre appen *ChatGPT Classic* går inte att använda.
2. Klicka på <img src="../../rita_detaljplan/icons/install.svg" width="18" alt="">&nbsp;**Installera** (kugghjulet) i panelen och välj ChatGPT. Pluginet skriver in Rita Detaljplan i appens inställningsfil,
   `.codex/config.toml` i din hemmapp. Resten av filen ändras inte, och originalet sparas bredvid.
3. Avsluta ChatGPT-appen helt och starta den igen.
4. Skriv i en **Codex**-chatt på den egna datorn. Vanliga chattar, webben och mobilen når kanske inte QGIS.

## Anslut

När appen är igång och når QGIS blir punkten i panelen **grön**, och appens namn står bredvid. Annars är den grå.
ChatGPT ansluter först när en Codex-chatt öppnas.

Nästa gång räcker det att ha panelen öppen och appen igång: då ansluter den själv, oavsett vilken du öppnar först. Gör den inte
det, avsluta appen helt och starta den igen. Hjälper inte det klickar du på <img src="../../rita_detaljplan/icons/install.svg" width="18" alt="">&nbsp;**Installera** igen.

Ibland behöver kopplingen uppdateras, till exempel när QGIS har uppdaterats. Då säger panelen till, och du klickar på
<img src="../../rita_detaljplan/icons/install.svg" width="18" alt="">&nbsp;**Installera** igen.

## Rita

1. Klicka på <img src="../../rita_detaljplan/icons/start.svg" width="18" alt="">&nbsp;**pennan** (Börja rita planbestämmelser) och ha panelen AI-assistent öppen.
2. Skriv i appen vad du vill ha, till exempel *"Läs planen i QGIS. Lägg en gata på 8 meter längs norra gränsen och bostäder på
   resten."* Appen kan fråga om lov innan ett verktyg används.
3. Panelen visar vad som görs. Det som ändrar planen står i fetstil, med bestämmelse, sorts yta och storlek. Det du själv ändrar
   står också i listan. Läsning, sökning och kontroll står i grått.

Panelen måste vara öppen för att appen ska nå planen, men den går att **minimera** med strecket uppe till höger. Då syns bara
stjärnorna. Klicka på dem för att ta fram panelen igen.

## Importera planbestämmelser från en pdf

AI:n kan läsa planbestämmelserna i en plankarta och översätta dem till Boverkets katalog. Ytorna följer inte med. Dem ritar du
själv, eller ber AI:n rita när kartan är inpassad, se *Passa in en plankarta* nedan.

1. Öppna eller skapa planen, klicka på <img src="../../rita_detaljplan/icons/start.svg" width="18" alt="">&nbsp;**pennan** och ha panelen AI-assistent öppen. Är det en äldre plan slår du på
   digitaliseringsläget i Planens uppgifter.
2. Bifoga pdf:en i chatten och skriv *"Importera planbestämmelserna till QGIS"*.
3. Är plankartan stor eller inskannad öppnas en filruta i QGIS. Välj samma pdf där och säg till i chatten. Kartan kan också vara en tif, png eller jpg. Då kan AI:n förstora
   kartan. Är plankartan och bestämmelserna två filer markerar du båda. Pdf:en i chatten är för förminskad för att små siffror ska gå att läsa. Skriver du hela sökvägen till filen i chatten
   öppnas ingen filruta.
4. Fönstret **Bestämmelser från pdf** öppnas, med en rad per bestämmelse. Markera en rad för att se biten av pdf:en där den
   står, och jämför. Kolumnen **Utfall** säger hur det
   gick:
   - **Fanns i katalogen:** katalogen har en egen bestämmelse för det.
   - **Fritext:** katalogen har ingen färdig formulering, så pdf:ens text läggs under rätt rubrik.
   - **Har inte tolkats:** pdf:ens text behålls ordagrant med en av Boverkets tolkningsbestämmelser, för äldre planer.
   - **Kontrollera:** AI:n är osäker, ett värde saknas eller så har AI:n läst en siffra olika två gånger. Raden är inte ikryssad.
5. Dubbelklicka på en rad för att byta bestämmelse eller ändra värden, formulering och beteckning. Du kan också be AI:n i chatten,
   till exempel *"gör rad 3 till fritext"*. Kryssa i de rader som ska med och klicka på **Importera**. Bara du kan göra det,
   inte AI:n.
6. Rita en yta och öppna <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Tilldela bestämmelser**. Under **Från pdf** finns de importerade bestämmelser som passar ytan. Klicka på
   en för att lägga den på ytan. Du kan också be AI:n, till exempel *"lägg e1 från pdf:en på den markerade ytan"*.

Bra att veta:

- Pdf:ens beteckning behålls när det går, så att e3 förblir e3. Annars står båda, till exempel "h1 (e1 i pdf:en)".
- Bestämmelser som inte är lagda på någon yta syns inte i teckenförklaringen och kommer inte med i leveransen.
- Byter du bestämmelse på en rad och importerar den kommer AI:n ihåg det. Den föreslår samma bestämmelse nästa gång formuleringen
  dyker upp, även i en annan plan. Valen finns bara på din dator. Klicka på **Glöm mina val…** för att ta bort dem.
- **Visa listan…** under Från pdf öppnar listan igen. Ta bort krysset för de rader du inte behöver och klicka på **Spara listan**.
- Listan sparas i QGIS-projektet, inte i planens fil. Spara projektet om du vill ha den kvar till nästa gång.
- I äldre planer står bestämmelserna ofta i en egen handling. Ge AI:n både den och plankartan.
- AI:n kan läsa fel, särskilt i inskannade kartor. Kontrollera siffrorna extra noga.
- Pdf:en skickas till Anthropic eller OpenAI när du bifogar den i chatten.

## Passa in en plankarta

AI:n kan lägga en plankarta ur en pdf, eller en inskannad bild, på rätt plats under planen.

1. Öppna eller skapa planen, klicka på <img src="../../rita_detaljplan/icons/start.svg" width="18" alt="">&nbsp;**pennan** och ha panelen AI-assistent öppen.
2. Lägg in fastighetsgränser i projektet om du kan, till exempel genom att dra in filen i QGIS. Det ger det bästa resultatet.
   Ta med både gränslinjerna och lagret med fastigheternas beteckningar (hos Lantmäteriet *registerenhetsomradesyta*), så att AI:n kan
   hitta rätt hörn.
3. Skriv i chatten, till exempel *"Passa in plankartan i QGIS mot fastighetsgränserna"*, och ange pdf:ens sökväg eller välj den i
   filrutan som öppnas.
4. AI:n läser av punkter som går att känna igen, till exempel hörn på fastigheter eller kryss med koordinater. Pluginet räknar ut
   läget och finjusterar det mot gränserna.
5. Kartan hamnar underst i lagerlistan, med ett namn som slutar på *_inpassad*. Zooma in på några ställen långt ifrån varandra och
   kontrollera att strecken på kartan följer gränserna.
6. Be AI:n rita ytorna efter kartan om du vill ha det, till exempel *"Rita användningsytorna efter kartan"*.

Bra att veta:

- AI:n berättar hur stort felet är. Räkna med några decimeter i bästa fall på en karta i skala 1:1000. Ett streck på en sådan karta är
  ofta en halv meter brett.
- Har en del av gränserna ändrats sedan kartan ritades går pluginet efter dem som finns kvar. Läget är då osäkrare där gränserna är nya.
  Finns för få kvar uteblir finjusteringen. Då säger AI:n det, och kartan ligger efter de avlästa punkterna.
- Den inpassade kartan sparas som en tif-fil i samma mapp som QGIS-projektet. Är projektet inte sparat hamnar den bland datorns
  tillfälliga filer. Spara därför projektet först.
- Läget för fastighetsgränserna är inte alltid exakt. Kontrollera kvaliteten på dem om planen kräver det.

## Ångra och göra om

- <img src="../../rita_detaljplan/icons/undo.svg" width="18" alt="">&nbsp;**Ångra** och <img src="../../rita_detaljplan/icons/redo.svg" width="18" alt="">&nbsp;**Gör om** i panelen tar en ändring i taget, precis som i verktygsfältet.
- Klicka på en ändring i listan för att ångra den. De ändringar som gjorts efter den markeras också, eftersom de bygger på den.
- Det som är ångrat är överstruket. Klicka på en överstruken ändring för att göra om allt till och med den.
- Det som är sparat går inte att ångra.
- AI:n ser inte att du ångrat. Be den läsa planen igen. Du kan också be AI:n ångra.

## Bra att veta

Säg "den markerade ytan" om du har markerat en yta med <img src="../../rita_detaljplan/icons/select.svg" width="18" alt="">&nbsp;**Markera**. AI:n ser också hjälplagren, till exempel importerade
fastighetsgränser.

## Vad AI:n kan och inte kan

AI:n har verktyg för det mesta som finns i Rita Detaljplan. Samma regler gäller som när du ritar själv.

- **Rita och ändra:** rita ytor, linjer, punkter och hjälplinjer. Utöka eller minska en yta, också planområdet. Slå ihop, dela,
  flytta, vrida, utvidga, krympa och ta bort.
- **Bestämmelser:** söka i Boverkets katalog, tilldela, kopiera, ta bort och sätta höjd (3D). Sekundär egenskapsgräns.
- **Pdf:** lämna planbestämmelserna i en pdf som en lista att granska, och passa in plankartan på rätt plats.
- **Text:** flytta och vrida texterna på kartan, till exempel längs en gata.
- **Kartan i QGIS:** markera och zooma, tända och släcka lager, och läsa andra vektorlager vid planen, till exempel
  fastighetsgränser.
- **Planen:** ångra och göra om, rätta gränser, kontrollera, fylla i namn, beteckning, syfte, status och typ, och spara.
- **Fönster:** öppna Rita Detaljplans fönster, läsa dem, byta flik, fylla i fält, välja i listor och trycka på knappar. Du ser
  allt hända på skärmen. Det gäller också Databashanteraren och Tagga planbeskrivning.
- **Filer:** öppna en plan, importera en leverans, spara en leveransfil och skapa ett arkivpaket. Skriv var filen ligger eller ska
  sparas, med hela sökvägen. AI:n skriver aldrig över en fil som redan finns.
- **Plankartan:** skapa exempellayouten och teckenförklaringen, och exportera till PDF.
- **Meddelanden:** läsa pluginets senaste meddelanden och se vad som pågår i bakgrunden.

**Det här gör du alltid själv.** AI:n kommer inte åt de knapparna:

- godkänna listan med bestämmelser från en pdf
- leverera till Lantmäteriet
- ta bort planer ur databasen, och bryta lås eller skrivskydd
- kasta ändringar som inte är sparade
- ändra anslutningen till NGP
- skriva lösenord. AI:n kan inte heller läsa dem.
- svara i QGIS egna fönster och i andra tilläggs fönster

Några saker att tänka på:

- **AI kan göra fel.** Den kan missförstå, rita på fel ställe, välja fel bestämmelse eller hitta på uppgifter, även när svaret
  låter säkert. Kontrollen i Rita Detaljplan hittar inte alla sådana fel. Du ansvarar för planen: gå igenom allt AI:n gjort innan
  planen används, beslutas eller levereras. AI-assistenten används på egen risk. En påminnelse om det syns
  i panelen varje gång du öppnar den.
- AI:n ska bara ta bort och spara när du bett om det. Det mesta går att ångra, men inte det som är sparat.
- Medan ett fönster väntar på svar är planen låst, precis som när du arbetar själv. AI:n får då göra klart fönstret först.
- Claude kan be om att få **ta över datorn**, alltså använda mus och tangentbord. Det ska bara behövas när inget verktyg klarar
  uppgiften. Säg nej om du är osäker, och be AI:n använda verktygen i Rita Detaljplan.

## Vad som skickas

När AI:n läser planen skickas dess ytor, koordinater och bestämmelser till Anthropic (Claude) eller OpenAI (ChatGPT), även
hjälplagren. Ber du AI:n läsa ett annat lager i QGIS skickas lagrets objekt vid planen, med alla uppgifter. AI:n ser också namnen
på projektets lager. När AI:n läser ett fönster skickas det som står i det, till exempel vem som har en plan utcheckad i
databasen. Tänk på det om något av det är personuppgifter. Apparna når planen bara medan panelen är öppen. Stäng den när du är klar.

## Nästa steg

Fortsätt med [Leverans och export](leverera.md).
