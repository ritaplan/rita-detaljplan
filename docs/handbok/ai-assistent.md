# AI-assistenten

Med AI-assistenten kan du be Claude eller ChatGPT att rita i planen. Du skriver i appen på datorn, och ytorna dyker upp i QGIS.
Du använder ditt vanliga konto. Kopplingen använder MCP, ett öppet sätt för AI-appar att använda andra program.

Öppna planen i QGIS och klicka på **AI-assistent** (stjärnorna) i verktygsfältet. En panel öppnas på kartan. Där väljer du vilken
app du vill koppla ihop med. Det går att ha båda.

## Installera i Claude

1. Installera Claude-appen från [claude.com/download](https://claude.com/download) och logga in.
2. Klicka på **Installera** (kugghjulet) i panelen och välj Claude. Appen frågar om tillägget Rita Detaljplan ska installeras: svara ja.

Pluginet lägger tillägget, `rita-detaljplan.mcpb`, i Hämtade filer. Kommer ingen fråga installerar du det för hand: öppna
**Inställningar → Tillägg** (*Settings → Extensions*) i Claude-appen och dra dit filen, eller välj **Avancerade inställningar →
Installera tillägg** (*Advanced settings → Install Extension*).

## Installera i ChatGPT

1. Installera den nya ChatGPT-appen från [chatgpt.com/download](https://chatgpt.com/download), logga in och starta den en gång. Den
   äldre appen *ChatGPT Classic* går inte att använda.
2. Klicka på **Installera** (kugghjulet) i panelen och välj ChatGPT. Pluginet skriver in Rita Detaljplan i appens inställningsfil,
   `.codex/config.toml` i din hemmapp. Resten av filen ändras inte, och originalet sparas bredvid.
3. Avsluta ChatGPT-appen helt och starta den igen.
4. Skriv i en **Codex**-chatt på den egna datorn. Vanliga chattar, webben och mobilen når kanske inte QGIS.

## Anslut

När appen är igång och når QGIS blir punkten i panelen **grön**, och appens namn står bredvid. Annars är den grå.
ChatGPT ansluter först när en Codex-chatt öppnas.

Nästa gång räcker det att ha panelen öppen och appen igång: då ansluter den själv, oavsett vilken du öppnar först. Gör den inte
det, avsluta appen helt och starta den igen. Hjälper inte det klickar du på **Installera** igen.

Ibland behöver kopplingen uppdateras, till exempel när QGIS har uppdaterats. Då säger panelen till, och du klickar på
**Installera** igen.

## Rita

1. Klicka på **pennan** (Börja rita planbestämmelser) och ha panelen AI-assistent öppen.
2. Skriv i appen vad du vill ha, till exempel *"Läs planen i QGIS. Lägg en gata på 8 meter längs norra gränsen och bostäder på
   resten."* Appen kan fråga om lov innan ett verktyg används.
3. Panelen visar vad som görs. Det som ändrar planen står i fetstil, med bestämmelse, sorts yta och storlek. Det du själv ändrar
   står också i listan. Läsning, sökning och kontroll står i grått.

Panelen måste vara öppen för att appen ska nå planen, men den går att **minimera** med strecket uppe till höger. Då syns bara
stjärnorna. Klicka på dem för att ta fram panelen igen.

## Ångra och göra om

- **Ångra** och **Gör om** i panelen tar en ändring i taget, precis som i verktygsfältet.
- Klicka på en ändring i listan för att ångra den. De ändringar som gjorts efter den markeras också, eftersom de bygger på den.
- Det som är ångrat är överstruket. Klicka på en överstruken ändring för att göra om allt till och med den.
- Det som är sparat går inte att ångra.
- AI:n ser inte att du ångrat. Be den läsa planen igen. Du kan också be AI:n ångra.

## Bra att veta

Säg "den markerade ytan" om du har markerat en yta med **Markera**. AI:n ser också hjälplagren, till exempel importerade
fastighetsgränser.

## Vad AI:n kan och inte kan

AI:n har verktyg för det mesta som finns i Rita Detaljplan. Samma regler gäller som när du ritar själv.

- **Rita och ändra:** rita ytor, linjer, punkter och hjälplinjer. Utöka eller minska en yta, också planområdet. Slå ihop, dela,
  flytta, vrida, utvidga, krympa och ta bort.
- **Bestämmelser:** söka i Boverkets katalog, tilldela, kopiera, ta bort och sätta höjd (3D). Sekundär egenskapsgräns.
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

- leverera till Lantmäteriet
- ta bort planer ur databasen, och bryta lås eller skrivskydd
- kasta ändringar som inte är sparade
- ändra anslutningen till NGP
- skriva lösenord. AI:n kan inte heller läsa dem.
- svara i QGIS egna fönster och i andra tilläggs fönster

Några saker att tänka på:

- **AI kan göra fel.** Den kan missförstå, rita på fel ställe, välja fel bestämmelse eller hitta på uppgifter, även när svaret
  låter säkert. Kontrollen i Rita Detaljplan hittar inte alla sådana fel. Du ansvarar för planen: gå igenom allt AI:n gjort innan
  planen används, beslutas eller levereras. AI-assistenten används på egen risk och lämnas utan garantier. Texten står överst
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
