# Bestämmelser

Varje användnings- och egenskapsyta ska ha minst en planbestämmelse. Bestämmelserna väljs ur Boverkets
planbestämmelsekatalog, och beteckningarna (B, e1, f2 …) sätts automatiskt.

[![Film: Tilldela, ändra och kopiera bestämmelser (3 min)](https://ritaplan.xyz/film/detaljplan/tilldela-bestammelser.jpg)](https://ritaplan.xyz/film/detaljplan/tilldela-bestammelser.mp4)

## Tilldela en bestämmelse

1. Klicka på <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Tilldela bestämmelser** (lappen med muspekare) i verktygsfältet.
2. Klicka på en yta i kartan, så öppnas ett fönster. Ligger flera ytor på varandra, till exempel en egenskap över en användning, väljer du
   med flikarna överst i fönstret. Den valda ytan markeras i kartan.
3. Välj en bestämmelse i den sökbara listan.
4. Fyll i eventuella värden, till exempel `30 %`. Värdetyp och enhet är redan ifyllda.
5. Klicka på **Lägg till**.
6. Lägg till fler bestämmelser på samma yta om det behövs, eller klicka på nästa yta. Fönstret låser inte kartan.

En bestämmelse som redan används i planen lägger du till med ett klick under **Finns redan i planen**. Håll muspekaren över
knappen för att se hela texten. Den får samma beteckning som på de andra ytorna.

Stäng fönstret med **Klar**. Verktyget är fortfarande på, så ett klick på en yta öppnar det igen. Klicka på knappen i
verktygsfältet för att slå av det. Har du använt ett annat verktyg klickar du på
**Välj yta i kartan** för att fortsätta.

<!-- BILD: tilldela-fonster.png | Fönstret för att tilldela bestämmelser, med sökrutan och en vald bestämmelse -->

### Hitta rätt bestämmelse

Listan visar bara bestämmelser som passar ytan, alltså rätt typ och rätt användningsform. De är uppdelade under
rubriker som *Användningsbestämmelser – Kvartersmark*, med en underrubrik per kategori.

- Sökrutan hittar ord var som helst i texten, och flera ord i valfri ordning. Skriv till exempel `byggnad mark` för att
  hitta *Marken får inte förses med byggnad*.
- En egenskapsyta på kvartersmark visar bara kvartersmarkens egenskaper, och en på allmän plats bara allmän plats.
  Det bekräftas på en rad under listan.
- Digitaliserar du en äldre plan kan du kryssa i **Visa tolkningsbestämmelser (för äldre planer)**. Valet sparas till
  nästa gång.
- Listan följer planens **katalogversion** (se [Kom igång](kom-igang.md#katalogversion)): en plan som ritas med en äldre
  version visar de bestämmelser som gällde då, inte dagens.

### Bestämmelser från en äldre plan

En plan som kommer från en leverans gjord med en äldre katalog kan ha bestämmelser som inte längre finns att välja,
eller administrativa bestämmelser (till exempel *Genomförandetiden är 5 år*). De behålls som de är: den gamla
katalogreferensen och filens egen text, utan att pluginet gissar vilken bestämmelse i dagens katalog de motsvarar.
De kan inte ändras med bestämmelseväljaren: tar du bort en och väljer en ny är det en ny bestämmelse. Motivet ändrar du som
vanligt under <img src="../../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;*Planens uppgifter*. Se [Importera en leverans](leverera.md#importera-en-leverans).

Du behöver aldrig skriva UUID eller andra tekniska fält.

### Flera bestämmelser på samma yta

En yta kan ha flera bestämmelser: en användningsyta kan ha flera användningar (`BC`) och ett egenskapsområde flera
egenskaper (`e1 a2`). Beteckningen skrivs inne i ytan.

Pilarna **▲ ▼** ändrar ordningen. Ordningen styr

- i vilken ordning bokstäverna står i beteckningen (`BC` eller `CB`),
- vilken bestämmelses färg och symbol som visas.

Indexsiffran (som i F1 och F2) sätts när bestämmelsen läggs till och följer inte med automatiskt när du byter ordning.
Klicka på **Indexera om** för att numrera om siffrorna efter listans ordning.

### Hur beteckningarna fungerar

- En beteckning, till exempel `f1`, hör till **exakt en** bestämmelse i hela planen.
- Samma bestämmelse får samma beteckning överallt.
- En annan bestämmelse får nästa lediga siffra.

För bestämmelser där katalogens beteckning är en mall (till exempel *Utformning av områden för dagvatten – annan*)
finns fältet **Beteckning på plankartan**. Skriv bara bokstäverna, till exempel `Dv`. Siffran läggs till automatiskt
(`Dv1`).

## Återanvänd en bestämmelse

Har du redan använt en bestämmelse på en annan yta i planen:

1. Välj den i listan **Använd en bestämmelse som redan finns i planen**.
2. Klicka på **Lägg till**.

Den får samma text, värden och beteckning som på den andra ytan.

## Samma bestämmelse på flera ytor

1. Markera flera ytor av samma typ med <img src="../../rita_detaljplan/icons/select.svg" width="18" alt="">&nbsp;**Markera** (Ctrl-klick eller dra en rektangel).
2. Klicka på en av dem med <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Planbestämmelser**.
3. Kryssa i **Lägg även på de andra markerade ytorna**.
4. Välj bestämmelse och klicka på **Lägg till**.

Bestämmelsen läggs på alla ytorna med samma beteckning. En yta där den inte passar hoppas över, och du får veta
varför.

## Kopiera bestämmelser mellan ytor

Verktyget <img src="../../rita_detaljplan/icons/copy.svg" width="18" alt="">&nbsp;**Kopiera bestämmelser** (två överlappande ytor, bredvid <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;*Planbestämmelser*) kopierar **alla**
egenskapsbestämmelser från en yta till en annan.

1. Klicka på verktyget.
2. Klicka på ytan du vill kopiera **från**. Den markeras med grönt.
3. Klicka på ytan som ska få samma bestämmelser. Du kan fortsätta klicka på fler ytor.
4. Högerklicka eller tryck **Esc** för att välja en ny yta att kopiera från.

Bra att veta:

- Målytans egna bestämmelser ligger kvar. De kopierade läggs sist, och det som ytan redan har kopieras inte igen.
- Bestämmelser som inte passar målytan hoppas över, och meddelandet säger vilka och varför.
- En kopia är samma bestämmelse, så den får samma beteckning och samma motiv.
- Fungerar bara för egenskapsbestämmelser, och bara mellan samma sort: yta till yta eller linje till linje.

## Egenskap för hela användningsområdet

Har du valt en **användningsyta** finns rubriken *Egenskap för hela användningsområdet* i listan. Där finns de åtta
egenskapsbestämmelser i katalogen som gäller "inom användningsområdet", det vill säga största och minsta byggnads- och
bruttoarea.

Är användningsområdet inte uppdelat skapar pluginet en egenskapsyta med samma form. Delas det av prickmark eller andra
egenskapsgränser läggs bestämmelsen på **varje del där det går att bygga**, tillsammans med delens egna bestämmelser, till
exempel *e₁ h₁*. En egenskapsgräns gäller nämligen fram till nästa egenskapsgräns (Boverkets allmänna råd BFS 2020:6, 3.4).

- Prickmark och ringmark (bara byggnadsverk under mark) får inte bestämmelsen. Korsmark får den, eftersom komplementbyggnader
  räknas in i byggnadsarean.
- Andelen räknas ändå på hela användningsområdet, även prickmarken: det är vad orden "inom användningsområdet" säger.
- En sekundär egenskapsgräns delar inte kvarteret, och inte heller en remsa som är smalare än en meter.
- Ligger en egenskapsyta på flera användningsområden delas den vid användningsgränsen.
- Ritar du prickmark eller en ny egenskapsyta efteråt delas bestämmelsen upp när ytan får sin bestämmelse. En yta som också har
  egna bestämmelser (*e₁ h₁*) delas inte: klipp den själv.
- Tar du bort prickmark, eller gör användningsområdet större, kan en del bli utan. Då säger <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;*Kontrollera planen* till. Lägg
  bestämmelsen på användningsområdet igen med samma värden, så får bara den delen den.
- En plan från en äldre version kan ha en yta över hela kvarteret. <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;*Kontrollera planen* visar den, och **Dela upp på delarna**
  rättar den.

## Ändra, anpassa och ta bort

I fönstret finns knappar för de bestämmelser som ytan redan har. De som används mer sällan ligger under **Mer**:

| Knapp | Vad den gör |
|---|---|
| **Ändra…** | Öppnar bestämmelsen igen, så att du kan ändra värden eller formulering. |
| **Ta bort** | Tar bort bestämmelsen från ytan. |
| **Anpassa formulering…** | Låter dig bläddra bland alla bestämmelser och ändra ordalydelsen. Du får en varning om att texten då avviker från katalogen. |
| **▲** / **▼** | Flyttar bestämmelsen i beteckningens ordning. |
| **Mer → Kvalitet…** | Bestämmelsens kvalitetsbeskrivning och användbarhet. Krävs vid laga kraft, men är redan ifyllt med vanliga värden. |
| **Mer → Höjd…** | Underkant och överkant i meter (RH2000) för en bestämmelse på en yta. Se [Höjd och kroppar](#höjd-och-kroppar-3d) nedan. |
| **Mer → Reglerar annan plan…** | Bara för egenskapsbestämmelser. Anger att bestämmelsen hör ihop med en annan detaljplan, till exempel vid samordning med en grannplan. Valfritt. |

> **Motiven skrivs inte här.** De skrivs på fliken *Motiv till planbestämmelser* i
> [Planens uppgifter](planens-uppgifter.md#motiv-till-planbestämmelser).

## Höjd och kroppar (3D)

En bestämmelse gäller som standard på alla höjder, som en vanlig yta. Behöver den begränsas i höjdled, till exempel ett
garage under en gård, ger du den en höjd med **Mer → Höjd…**. Höjden hör till **bestämmelsen**, inte till ytan, så en
yta kan ha flera bestämmelser med olika höjd. Höjderna anges i meter i höjdsystemet RH2000.

| Du anger | Det betyder | Så levereras den |
|---|---|---|
| ingen höjd | gäller på alla höjder | yta, som vanligt |
| bara **överkant** | gäller inte ovanför höjden | yta med höjdvärde och vertikal avgränsning *uppåt* |
| bara **underkant** | gäller inte under höjden | yta med höjdvärde och vertikal avgränsning *nedåt* |
| **båda** | gäller bara mellan höjderna | **kropp** (ett lodrätt prisma av ytan), utan vertikal avgränsning |

Pluginet sätter den vertikala avgränsningen åt dig: Lantmäteriet kräver att en kropp inte har någon, och att en
yta med bara en höjd har rätt riktning. Höjd går bara att ange för ytor, inte för linjer och punkter. Har en yta flera
delar blir varje del en egen kropp, eftersom leveransen inte tillåter samlingar av kroppar.

### Användningar ovanpå varandra

Två användningsytor får inte överlappa, **utom** när de gäller på olika höjd. Garaget (underkant −6 m, överkant 0 m)
och gården (underkant 0 m) delar bara en gräns, och får därför ligga över varandra i planen. Så här gör du:

1. Ge den användning som redan finns en höjd, till exempel underkant 0 m, så att pluginet vet att den inte gäller
   under marken.
2. Rita den nya ytan över den. Den klipps inte bort så länge den äldre användningen är begränsad i höjdled.
3. Ge den nya ytan sin bestämmelse och sedan dess höjd (−6 m till 0 m).

Användningarna får ha olika användningsform, till exempel gata (allmän plats) ovanpå parkering (kvartersmark). De kan
också ligga på **samma yta**: ge bestämmelsen som finns en höjd, lägg till den andra bestämmelsen och ge den sin höjd.
Har bestämmelsen som finns ingen höjd säger pluginet nej, eftersom den då gäller på alla höjder.

En **egenskap** på en sådan yta ska stämma med en av användningarna. En bestämmelse för kvartersmark hör då till garaget
och en för allmän plats till gatan, och så kopplas de också i leveransen. Har egenskapen en egen höjd räknas bara
användningar som gäller på den höjden.

Ger du den nya ytan ingen höjd gäller den på alla höjder och överlappar då, och kontrollen av planen säger till
(DP-Krav-0013). Det gör den också om höjderna överlappar varandra.

> **Kontroll i NGP.** Lantmäteriets plattform kan inte kontrollera kroppar strukturellt. Leveransen följer
> specifikationen, men kroppar är inte provade mot NGP:s verifieringsmiljö.

## Planbestämmelsekatalogen

Pluginet har en inbyggd kopia av hela Boverkets katalog, med alla 3 707 bestämmelser som funnits (908 av dem gäller
nu), så det fungerar även utan internet. Vilka som visas när du tilldelar bestämmelser styrs av planens
[katalogversion](kom-igang.md#katalogversion).

Välj **Rita Detaljplan → <img src="../../rita_detaljplan/icons/refresh.svg" width="18" alt="">&nbsp;Uppdatera planbestämmelsekatalogen…** för att hämta den senaste versionen från Boverket.
Hämtningen görs i bakgrunden och går via QGIS egna nätverksinställningar (proxy med mera).

Katalogen kommer från [Boverkets öppna data](https://www.boverket.se/sv/om-boverket/oppna-data/planbestammelser/).

## Nästa steg

Fortsätt med [Planens uppgifter](planens-uppgifter.md).
