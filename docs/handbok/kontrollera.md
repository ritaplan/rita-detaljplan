# Kontrollera planen

Knappen <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;**Kontrollera planen** (skölden) öppnar en **panel i nederkant** av QGIS med två rutor:

- **NGP-kontroll** granskar hela planen mot Lantmäteriets regler inför leverans.
- **Topologikontroll** hittar små glapp och brytpunkter som nästan, men inte exakt, sammanfaller, och rättar dem.

[![Film: Kontrollera planen och rätta avvikelser (2 min)](https://ritaplan.xyz/film/detaljplan/kontrollera.jpg)](https://ritaplan.xyz/film/detaljplan/kontrollera.mp4)

Kartan syns ovanför panelen, som kan vara öppen **medan du redigerar**. Den läser också det du ritat men ännu inte sparat.
Har planen ändrats sedan kontrollen står det på knappen <img src="../../rita_detaljplan/icons/refresh.svg" width="18" alt="">&nbsp;**Kontrollera igen** i panelens titelrad. Klicka på den för att köra båda kontrollerna
igen. Du kan dra i kanten mellan rutorna. Panelen stängs med korset i hörnet och kan flyttas som andra paneler i QGIS.
Ligger den vid sidan hamnar rutorna under varandra.

Fel i täckning och överlapp visas i båda rutorna. NGP-kontrollen visar allt som stoppar leveransen, och topologikontrollen har
knapparna som rättar.

### Sköldens färg

Skölden på knappen visar den **senaste kontrollen**:

| Sköld | Betyder |
|---|---|
| <img src="../../rita_detaljplan/icons/validate-error.svg" width="18" alt="">&nbsp;**Röd** med kryss | Planen har fel. |
| <img src="../../rita_detaljplan/icons/validate-warning.svg" width="18" alt="">&nbsp;**Gul** med utropstecken | Bara varningar. |
| <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;**Grön** med bock | Inga fel eller varningar. |
| <img src="../../rita_detaljplan/icons/validate-unknown.svg" width="18" alt="">&nbsp;**Grå** med frågetecken | Inte kontrollerad, eller ändrad sedan kontrollen. |

Planen kontrolleras när du öppnar panelen, klickar på <img src="../../rita_detaljplan/icons/refresh.svg" width="18" alt="">&nbsp;**Kontrollera igen**, sparar eller öppnar <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;*Leverans och export*. Den kontrolleras
**inte medan du ritar**, så att pluginet inte blir långsammare.

Skölden följer NGP-kontrollen. Förslagen i topologikontrollen, till exempel att flytta en brytpunkt, påverkar den inte.

## NGP-kontroll

1. Klicka på <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;**Kontrollera planen** i verktygsfältet. Knappen finns också i den blå rutan i <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;*Leverans och export*, som då
   stängs.
2. Gå igenom listan. Avvikelserna är uppdelade i tre slag:
   - **Fel** – stoppar leveransen och måste rättas.
   - **Varningar** – bör ses över, men stoppar inte.
   - **Att fylla i** – uppgifter som saknas.
3. Klicka på **Visa nästa** för att gå till nästa rad som finns i kartan. Ytan markeras och kartan zoomar dit. Gäller
   felet bara en del av en yta visas den delen med en röd kontur i ett par sekunder. Rätta felet och klicka igen.
   Du kan också **dubbelklicka** på en rad.
4. Klicka på <img src="../../rita_detaljplan/icons/refresh.svg" width="18" alt="">&nbsp;**Kontrollera igen** när du har rättat. Du står kvar på samma ställe i listan.

Kontrollen körs också automatiskt när du avslutar redigeringen. Resultatet visas då i meddelandefältet.

<!-- BILD: kontrollera-planen.png | Panelen Kontrollera planen med rutorna NGP-kontroll och Topologikontroll -->

### Dela upp på delarna

En bestämmelse som gäller hela användningsområdet, till exempel största byggnadsarea, ska ligga på varje del av kvarteret där
det går att bygga. Ligger den i stället som en yta under prickmark eller andra egenskapsytor, som i planer från äldre versioner,
visas en varning. **Dela upp på delarna** lägger den på delarna. Se
[Egenskap för hela användningsområdet](bestammelser.md#egenskap-för-hela-användningsområdet).

### Byt till rätt variant

Många bestämmelser finns i Boverkets katalog för flera användningsformer, med exakt samma formulering. *Byggnad får inte
rivas* finns till exempel både för kvartersmark och för allmän plats. Planer från andra verktyg har ofta fel variant, och
kontrollen säger då *Bestämmelsen gäller allmän plats men användningen under är kvartersmark*.

Finns bestämmelsen för rätt form står det på raden:

- **Byt till rätt variant** byter bestämmelserna på den markerade raden.
- **Byt alla…** visar först vilka bestämmelser som byts, och byter dem när du svarar ja.

Texten, värdena, motivet och höjden ändras inte, bara vilken katalogpost bestämmelsen hör till. Beteckningen kan få en ny
bokstav eller siffra. Bytet görs i redigeringsbufferten, så inget sparas förrän du avslutar redigeringen. Ibland är det
i stället **användningen** som är fel: titta i kartan innan du byter. Ligger egenskapen på flera användningsformer, eller
saknas en exakt motsvarighet, föreslås inget byte.

### Vad som kontrolleras

Bland annat:

- att hela planområdet har en användning (DP-0002/0003),
- överlapp, glapp och smala ytor (DP-Krav-0011–0014),
- självkorsande gränser (DP-Krav-0018),
- att egenskaper ligger inom användningen och har rätt användningsform,
- att varje bestämmelse har rätt värden, värdetyp och enhet (DP-0022/0009),
- tekniska anläggningar (DP-0019/0020),
- att osäkert läge inte anges (DP-0010),
- kraven vid laga kraft: beslutsinformation, handlingar och kvalitetsbeskrivning,
- att leveransfilen följer Lantmäteriets JSON-schema (`detaljplan-4.1`). Det görs när inga andra fel finns, så att
  samma fel inte visas två gånger. Ett schemafel visar var i filen det sitter, till exempel
  `features[3].properties.planbestammelsekatalogreferens`; det betyder oftast att pluginet skrivit något fel, så
  rapportera det gärna.

Alla regler finns i [Regler från Lantmäteriets vägledning](../ngp-regler.md).

## Topologikontroll

Två gränser som nästan, men inte exakt, ligger på varandra ritas båda. Då kan en gräns se olika tjock ut på olika
ställen. Topologikontrollen hittar sådant och föreslår rättningar.

1. Klicka på <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;**Kontrollera planen**. Knappen är tillgänglig så snart planområdet är ritat. Topologikontrollen är den
   högra rutan.
2. Välj **tolerans**. Förvalet är 10 cm, som reglerna räknar med. Större avstånd ses som avsiktliga och lämnas orörda.
3. Gå igenom listan. Den har tre avsnitt (se nedan). **Markerar du en rad** ritas dess ändringar direkt i kartan: en
   röd ring där brytpunkten ligger nu, en grön där den hamnar och en linje mellan dem. Ringarna har fast storlek, så att
   en ändring på någon millimeter syns lika tydligt som en på en decimeter. **Visa i kartan** (eller dubbelklick) zoomar
   dessutom till ytan. Ringarna försvinner när du ändrar planen eller stänger panelen.
4. Kryssa i eller ur raderna. Det säkra är ikryssat, det som ska granskas är det inte.
5. Klicka på **Gör valda ändringar**.
6. Spara genom att avsluta redigeringen. Ändringarna görs i redigeringsbufferten (och redigeringen startas om den inte
   pågår), så de går att ångra tills du sparar.

<!-- BILD: topologikontroll.png | Rutan Topologikontroll med förslag och Visa i kartan -->

### De tre avsnitten

- **Rättas automatiskt** (högst 1 cm, säkert): ikryssat från början. Det mesta är avrundning som ingen ser.
- **Förslag att granska** (större än 1 cm, upp till toleransen): inte ikryssat. Markera raden, titta i kartan och kryssa i
  det du vill göra. *Markera alla* tar med allt.
- **Kräver ditt beslut:** täckning och överlapp (nedan). Inget av det rättas automatiskt.

### Förslagen

Förslagen står **en rad per yta och avsnitt**, med ytans användningsform (om den har någon), storlek och objektnummer, till exempel
*Egenskapsområde (Kvartersmark, 3 803 m², nr 35): Justera 18 brytpunkter (som mest under 1 mm) mot planområdets gräns*.
Håller du musen över raden ser du varje ändring. Raden gäller hela ytan: kryssar du ur den görs inga av ytans ändringar.

- **Flytta brytpunkter:** en brytpunkt i en användnings- eller egenskapsyta som ligger nära en annan ytas brytpunkt
  eller gräns flyttas dit.
- **Lägg till gemensamma brytpunkter:** ligger en brytpunkt hos planområdet eller en yta som ritades tidigare vid en annan
  ytas gräns, utan att den ytan har en brytpunkt där (en T-skarv), får ytan en brytpunkt där, så att de delar den.
- **Stäng glapp:** glapp mellan ytor stängs. Den yta som ritades senast anpassas till den tidigare. Egenskapsytor
  anpassas på samma sätt till planområdet, användningsytorna och tidigare egenskapsytor.
- **Ta bort dubbletter:** två brytpunkter i rad som ligger inom en centimeter från varandra är en dubblett, och den
  andra tas bort. En yta behåller alltid minst tre brytpunkter.

Avstånd under 1 mm är avrundning som ingen ser, men som ändå gör att två gränser inte ligger exakt på varandra. De
visas som *under 1 mm* och rättas på samma sätt. Planområdet ändras aldrig. Ändringarna görs i redigeringsbufferten med
ett ångra-steg per lager.

### Täckning och överlapp

Under rubriken *Kräver ditt beslut* visas avvikelserna om täckning och överlapp. De är samma kontroller som i rutan *NGP-kontroll*:

- **Planområdet saknar användning** (fel). Knappen *Fyll återstoden* fyller det som saknas, på
  samma sätt som <img src="../../rita_detaljplan/icons/fill_use.svg" width="18" alt="">&nbsp;*Fyll användning*. *Visa i kartan* zoomar till den del som saknar användning och visar den
  med en röd kontur i ett par sekunder.
- **Användning utanför planområdet** och **användningsområden som överlappar** varandra (fel eller varning, efter storlek).
- **Glapp mellan användningsområden** som är smalare än regeln tillåter, och **egenskap utanför användningen**.
- **Ogiltig gräns:** en yta som korsar sig själv.
- **Ytor utan utbredning** (fel): en yta med area 0 (eller en remsa smalare än 1 mm), till exempel en spets som går ut och tillbaka längs en gräns och som
  en ritning har lämnat efter sig. Den innehåller ingen information. Knappen **Ta bort tomma ytor** tar bort dem (ett
  ångra-steg per lager). Ytorna räknas inte med bland förslagen om att flytta brytpunkter.

Att en yta saknar bestämmelse, eller att kvartersmark saknar egenskapsområden, visas bara i rutan *NGP-kontroll*.

### Det som förhindras redan när du ritar

Topologikontrollen hittar fel i efterhand. Tre saker förhindras dessutom medan du ritar:

- **En yta utan utbredning avvisas.** Klickar du ut en yta med två punkter och den sista två gånger (eller med tre punkter
  på en rät linje) tas ytan bort direkt med ett meddelande. Förut sparades den som en yta med area 0, vilket var vad som
  gav *Ytor utan utbredning* ovan.
- **Brus upp till 1 cm rättas tyst.** Ligger en brytpunkt i en yta du ritar eller ändrar inom en centimeter från en
  annan brytpunkt eller gräns (planområdets, en användningsyta eller en egenskapsyta) flyttas den dit, så att gränserna
  sammanfaller exakt. Bara den yta du ritar ändras, aldrig det som redan finns, och ångra fungerar. Större avstånd lämnas
  åt Topologikontroll.
- **Tomma ytor tas bort när du sparar.** Har det ändå blivit kvar en yta utan utbredning, till exempel i en plan som
  ritats med en äldre version, tas den bort när du avslutar redigeringen, med ett meddelande.

## Nästa steg

Fortsätt med [Leverans och export](leverera.md). Vill du ha hjälp med planen av Claude eller ChatGPT läser du
först [AI-assistenten](ai-assistent.md).
