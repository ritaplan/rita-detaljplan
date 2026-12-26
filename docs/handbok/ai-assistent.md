# AI-assistenten

Med AI-assistenten kan du be Claude eller ChatGPT att rita i planen. Du skriver i appen på datorn, och ytorna dyker upp i QGIS.
Du använder ditt vanliga konto. Kopplingen använder MCP, ett öppet sätt för AI-appar att använda andra program.

Öppna planen i QGIS och klicka på **AI-assistent** (stjärnorna) i verktygsfältet. En panel öppnas på kartan. Där väljer du vilken
app du vill koppla ihop med. Det går att ha båda.

## Installera i Claude

1. Installera Claude-appen från [claude.com/download](https://claude.com/download) och logga in.
2. Klicka på **Installera** (pilen) i panelen och välj Claude. Appen frågar om tillägget Rita Detaljplan ska installeras: svara ja.

Pluginet lägger tillägget, `rita-detaljplan.mcpb`, i Hämtade filer. Kommer ingen fråga installerar du det för hand: öppna
**Inställningar → Tillägg** (*Settings → Extensions*) i Claude-appen och dra dit filen, eller välj **Avancerade inställningar →
Installera tillägg** (*Advanced settings → Install Extension*).

## Installera i ChatGPT

1. Installera den nya ChatGPT-appen från [chatgpt.com/download](https://chatgpt.com/download), logga in och starta den en gång. Den
   äldre appen *ChatGPT Classic* går inte att använda.
2. Klicka på **Installera** (pilen) i panelen och välj ChatGPT. Pluginet skriver in Rita Detaljplan i appens inställningsfil,
   `.codex/config.toml` i din hemmapp. Resten av filen ändras inte, och originalet sparas bredvid.
3. Avsluta ChatGPT-appen helt och klicka på **Koppla upp**.
4. Skriv i en **Codex**-chatt på den egna datorn. Vanliga chattar, webben och mobilen når kanske inte QGIS.

## Koppla upp

När appen är igång och når QGIS blir stjärnorna och punkten i panelen **gröna**, och appens namn står bredvid. Annars är de gråa.
ChatGPT ansluter först när en Codex-chatt öppnas.

Nästa gång räcker det att öppna panelen. Är appen inte igång klickar du på **Koppla upp** (kontakten), som startar den. Säger
panelen att appen inte svarade: avsluta den helt och klicka på Koppla upp igen. Hjälper inte det klickar du på Installera.

Ibland behöver kopplingen uppdateras, till exempel när QGIS har uppdaterats. Då säger panelen till, och du klickar på
**Installera** igen.

## Rita

1. Klicka på **pennan** (Börja rita planbestämmelser) och ha panelen AI-assistent öppen.
2. Skriv i appen vad du vill ha, till exempel *"Läs planen i QGIS. Lägg en gata på 8 meter längs norra gränsen och bostäder på
   resten."* Appen kan fråga om lov innan ett verktyg används.
3. Panelen visar vad som görs. Det som ändrar planen står i fetstil, med bestämmelse, sorts yta och storlek. Det du själv ändrar
   står också i listan. Läsning, sökning och kontroll står i grått.

Panelen måste vara öppen för att appen ska nå planen, men den går att **minimera** med strecket uppe till höger. Då syns bara
stjärnorna, som är gröna när en app är ansluten. Klicka på dem för att ta fram panelen igen.

## Ångra och göra om

- **Ångra** och **Gör om** i panelen tar en ändring i taget, precis som i verktygsfältet.
- Klicka på en ändring i listan för att ångra den. De ändringar som gjorts efter den markeras också, eftersom de bygger på den.
- Det som är ångrat är överstruket. Klicka på en överstruken ändring för att göra om allt till och med den.
- Det som är sparat går inte att ångra.
- AI:n ser inte att du ångrat. Be den läsa planen igen.

## Bra att veta

Säg "den markerade ytan" om du har markerat en yta med **Markera**. AI:n ser också hjälplagren, till exempel importerade
fastighetsgränser.

## Vad AI:n kan och inte kan

- AI:n kan läsa planen, söka i Boverkets katalog, rita, tilldela bestämmelser och kontrollera planen. Samma regler gäller som
  när du ritar själv.
- AI:n kan inte spara, leverera, fylla i planens uppgifter eller ta bort det du har ritat.
- Kontrollera alltid det som ritats. AI:n kan missförstå eller välja fel bestämmelse.

## Vad som skickas

När AI:n läser planen skickas dess ytor, koordinater och bestämmelser till Anthropic (Claude) eller OpenAI (ChatGPT), även
hjälplagren. Apparna når planen bara medan panelen är öppen. Stäng den när du är klar.
