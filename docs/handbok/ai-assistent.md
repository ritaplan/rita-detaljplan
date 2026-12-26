# AI-assistenten

Med AI-assistenten kan du be Claude att rita i planen. Du skriver i **Claude-appen** på datorn, och ytorna dyker upp i QGIS.
Du använder ditt vanliga Claude-konto. Kopplingen använder MCP, ett öppet sätt för AI-appar att använda andra program.

## Koppla ihop första gången

1. Installera Claude-appen från [claude.com/download](https://claude.com/download) och logga in.
2. Öppna planen i QGIS och klicka på **AI-assistent** (stjärnorna) i verktygsfältet. En panel öppnas på kartan.
3. Klicka på **Installera** (pilen). Claude-appen frågar om tillägget Rita Detaljplan ska installeras: svara ja.

Pluginet letar upp Claude-appen själv och lägger tillägget, `rita-detaljplan.mcpb`, i Hämtade filer. Kommer ingen fråga
installerar du det för hand: öppna **Inställningar → Tillägg** (*Settings → Extensions*) i Claude-appen och dra dit filen, eller
välj **Avancerade inställningar → Installera tillägg** (*Advanced settings → Install Extension*).

När Claude-appen är igång och tillägget fungerar lyser punkten i panelen och stjärnorna i verktygsfältet
**grönt**: *Claude är ansluten*. Då försvinner knapparna Koppla upp och Installera.

Nästa gång räcker det att öppna panelen. Är Claude-appen inte igång klickar du på **Koppla upp** (kontakten), som startar den. Säger panelen
att Claude inte svarade: avsluta Claude-appen helt och klicka på Koppla upp igen. Hjälper inte det klickar du på Installera.

Ibland behöver tillägget uppdateras. Då säger panelen till och knappen **Installera** visas igen.

## Rita

1. Klicka på **pennan** (Börja rita planbestämmelser) och ha panelen AI-assistent öppen.
2. Skriv i Claude-appen vad du vill ha, till exempel *"Läs planen i QGIS. Lägg en gata på 8 meter längs norra gränsen och bostäder
   på resten."* Claude frågar om lov innan ett verktyg används.
3. Panelen visar vad som görs. Det som ändrar planen står i fetstil, med bestämmelse, sorts yta och storlek. Det du själv ändrar
   står också i listan. Läsning, sökning och kontroll står i grått.

Panelen måste vara öppen för att Claude ska nå planen, men den går att **minimera** med strecket uppe till höger. Då syns bara
stjärnorna och läget. Klicka på rutan eller på stjärnorna i verktygsfältet för att ta fram den igen.

## Ångra och göra om

- **Ångra** och **Gör om** i panelen tar en ändring i taget, precis som i verktygsfältet.
- Klicka på en ändring i listan för att ångra den. De ändringar som gjorts efter den markeras också, eftersom de bygger på den.
- Det som är ångrat är överstruket. Klicka på en överstruken ändring för att göra om allt till och med den.
- Det som är sparat går inte att ångra.
- Claude ser inte att du ångrat. Säg till Claude att läsa planen igen.

## Bra att veta

Säg "den markerade ytan" om du har markerat en yta med **Markera**. Claude ser också hjälplagren, till exempel importerade
fastighetsgränser.

## Vad Claude kan och inte kan

- Claude kan läsa planen, söka i Boverkets katalog, rita, tilldela bestämmelser och kontrollera planen. Samma regler gäller som
  när du ritar själv.
- Claude kan inte spara, leverera, fylla i planens uppgifter eller ta bort det du har ritat.
- Kontrollera alltid det som ritats. Claude kan missförstå eller välja fel bestämmelse.

## Vad som skickas

När Claude läser planen skickas dess ytor, koordinater och bestämmelser till Anthropic, även hjälplagren. Claude når planen bara
medan panelen är öppen. Stäng den när du är klar.
