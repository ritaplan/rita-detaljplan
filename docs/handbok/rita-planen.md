# Rita planen

Planen ritas i en bestämd ordning: först planområdet, sedan användningsområden och sist egenskapsområden. Pluginet
håller ordning på hierarkin åt dig medan du ritar.

[![Film: Rita planområde, användningsområden och egenskapsområden (3 min)](https://ritaplan.xyz/film/detaljplan/rita-planen.jpg)](https://ritaplan.xyz/film/detaljplan/rita-planen.mp4)

## Börja och avsluta redigeringen

1. Klicka på <img src="../../rita_detaljplan/icons/start.svg" width="18" alt="">&nbsp;**pennan** (*Börja rita planbestämmelser*). Alla planlager öppnas för redigering. Är flera planer
   laddade får du först välja vilken du vill redigera.
2. Rita och tilldela bestämmelser.
3. Klicka på <img src="../../rita_detaljplan/icons/stop.svg" width="18" alt="">&nbsp;**disketten** (*Avsluta redigering*). Du får välja om ändringarna ska sparas eller kastas.

När du avslutar körs en kontroll av planen och checklistan i <img src="../../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;*Planens uppgifter* visas, så att du ser vad som återstår.
Sparandet stoppas aldrig av att något saknas.

## Ångra

<img src="../../rita_detaljplan/icons/undo.svg" width="18" alt="">&nbsp;**Ångra** (bakåtpilen i verktygsfältet) tar tillbaka det senaste du gjorde i planen, i alla lager det ändrade. Ångrar
du en tilldelning försvinner till exempel både bestämmelsen och det som pluginet fyllde i på ytan. <img src="../../rita_detaljplan/icons/redo.svg" width="18" alt="">&nbsp;**Gör om** gör det
du nyss ångrade igen. Båda går att använda flera gånger.

- **Ctrl+Z** och **Ctrl+Skift+Z** gör samma sak när ett av planens lager är valt i lagerpanelen. Är QGIS egen Ångra grå
  händer inget med Ctrl+Z; använd knappen i stället.
- QGIS egna knappar och menyval för Ångra tar bara tillbaka ändringen i det valda lagret. Pluginet försöker då ta med
  de andra lagren också.
- Medan du ritar en yta tar Backsteg bort den senaste punkten. Avsluta eller avbryt ritandet innan du ångrar.
- Det som är sparat går inte att ångra.

## Ordningen: planområde → användning → egenskap

Ritknapparna är gråa tills det som ska ligga under finns. Håll muspekaren över en grå knapp för att se varför.

<!-- BILD: hierarki.png | Planområde, användningsområden och egenskapsområden ovanpå varandra -->

### 1. Planområde

Planområdet är planens yttre gräns. Du ritar det med <img src="../../rita_detaljplan/icons/plan.svg" width="18" alt="">&nbsp;**Rita planområdet**.

- En plan kan ha **flera planområden**, till exempel två skilda ytor. De hör till samma plan och delar uppgifter.
- Planområden får inte överlappa varandra. Det som överlappar klipps bort.
- När du ritat det första planområdet öppnas <img src="../../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;*Planens uppgifter*, där du fyller i namn, syfte, status med mera.

### 2. Användningsområde

- Ritas med <img src="../../rita_detaljplan/icons/use.svg" width="18" alt="">&nbsp;**Rita användningsområden**. Kräver ett planområde.
- Det som hamnar utanför planområdet klipps bort.
- Användningsområden får inte överlappa varandra. Det som överlappar klipps bort.

### 3. Egenskapsområde

- Ritas med <img src="../../rita_detaljplan/icons/property.svg" width="18" alt="">&nbsp;**Rita egenskapsområden**. Kräver ett användningsområde. Det som hamnar utanför användningen klipps bort.
- Egenskapsområden **får** överlappa varandra.
- Ett egenskapsområde slutar vid användningsgränsen. Ritar du det över flera användningsområden delas det där, så att
  varje användningsområde får sitt eget (Boverkets allmänna råd BFS 2020:6, 3.4: en egenskapsgräns gäller fram till
  användningsgränsen).

När ett egenskapsområde delas:

- Delarna markeras i kartan. Klickar du på en av dem med <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Planbestämmelser** läggs bestämmelsen på alla, så länge rutan
  *Lägg även på den andra markerade ytan* är ikryssad.
- Har området redan bestämmelser får alla delar dem.
- Delningen görs först när användningarna har fått sina bestämmelser, eftersom pluginet innan dess inte vet om en del i
  stället ska klippas bort (se nedan).
- Flyttar du användningsgränsen följer delningen med, om områdena på båda sidor har samma bestämmelser.

Pluginet klipper egenskapsområdet så att det hamnar rätt:

- Ritar du en egenskapsyta på allmän plats lite för stor, så att den når in på kvartersmark, klipps den till
  allmän plats.
- Har ytan ännu ingen bestämmelse och ligger över användningar med olika form, klipps den till den form där största
  delen av ytan ligger.
- Får en användning under egenskapen senare en annan form än bestämmelsen kräver, klipps egenskapen till den del som
  fortfarande ligger rätt. Ligger den helt fel lämnas den orörd och visas i <img src="../../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;*Kontrollera planen*.

### Sekundärt egenskapsområde

Ritas med <img src="../../rita_detaljplan/icons/property_secondary.svg" width="18" alt="">&nbsp;**Rita sekundära egenskapsområden**, som ett vanligt egenskapsområde, men avgränsas med **sekundär egenskapsgräns** (streck och plustecken, enligt
Boverkets allmänna råd BFS 2020:6, 3.3). Använd det när ett område ska korsa vanliga egenskapsgränser, till exempel ett
markreservat som skär genom ett område där byggnadshöjden regleras.

- Sammanfaller en sekundär och en vanlig egenskapsgräns ritas båda ovanpå varandra.
- Sammanfaller den med en användningsgräns ritas bara användningsgränsen.
- Gränsen kommer med i teckenförklaringen.

### Egenskapslinje

Bara för **utfartsförbud** och **stängsel**. Ritas med <img src="../../rita_detaljplan/icons/line.svg" width="18" alt="">&nbsp;**Rita egenskapslinjer** på en användningsyta.

### Egenskapspunkt

För bestämmelser som gäller i en punkt, framför allt **markens höjd över (eller under) nollplanet**.

1. Klicka på <img src="../../rita_detaljplan/icons/point.svg" width="18" alt="">&nbsp;**Rita egenskapspunkt** (en punkt med texten +0,0).
2. Klicka i kartan där höjden gäller. Punkten måste ligga på en användningsyta, annars tas den bort.
3. Ge punkten en bestämmelse med <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Planbestämmelser**, till exempel *Markens höjd över nollplanet ska vara … meter*,
   och fyll i höjden.

På kartan visas höjden intill punkten, till exempel **+31,8**, utan någon prick. Texten står alltid kvar intill
punkten och går inte att flytta med textverktyget, så det behövs varken någon prick eller någon ledlinje. Vill du ta
bort en punkt: välj <img src="../../rita_detaljplan/icons/select.svg" width="18" alt="">&nbsp;**Markera** och klicka på dess text (eller dra en ruta runt den). Punkten får då en gul markering,
och du tar bort den som vanligt med Delete. Under nollplanet visas höjden med minustecken. I teckenförklaringen blir alla höjder en enda rad: **+0,0 Markens höjd över nollplanet**.

<!-- BILD: egenskapspunkt.png | En egenskapspunkt med höjden +31,8 på kvartersmark -->

### Största och minsta lutning

Bestämmelserna **Största lutning** och **Minsta lutning** (på kvartersmark och allmän plats) ritas som i Boverkets
allmänna råd (BFS 2020:6): en **pil** med lutningsförhållandet ovanför, till exempel *1:20*. Pilen pekar åt det håll
marken stiger uppåt. Bestämmelsen läggs på en yta som vilken annan egenskap som helst, med lutningen som två tal.

1. Markera ytan och välj bestämmelsen med <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Planbestämmelser**. Fyll i de två talen (1 och 20 ger *1:20*).
2. Pilen ritas under ytans text, vågrätt åt höger.
3. Välj pilens riktning med textverktyget: **vrid texten** (punkt 5 under verktyget <img src="../../rita_detaljplan/icons/text.svg" width="18" alt="">&nbsp;**Text** längre ner). Pilen pekar åt
   det håll texten vrids mot, och texten står alltid rättvänd ovanför pilen, också när pilen pekar åt vänster.
4. Flytta texten dit du vill ha pilen: pilen följer med.

Enheten du väljer för talen (oftast *meter*) levereras till NGP och visas i teckenförklaringen och i listorna
(*Största lutning är 1:20 (meter).*), men inte på kartan, där pilen bara visar förhållandet.

Ytan är fortfarande en yta i planen (så som katalogen och NGP anger bestämmelsen), pilen är bara hur den visas på
plankartan. Pilens riktning sparas som textens vinkel och följer därför inte med till NGP.

### Hur gränserna ritas

Där linjer sammanfaller ritas bara den högsta i hierarkin: planområdesgräns före användningsgräns före
egenskapsgräns. Då blir det inga dubbla linjer.

- Ytor som saknar bestämmelse ritas med **rött snedstreck**.
- Statusraden längst ned visar planområdets storlek, hur stor del som har en användning och hur många ytor som saknar
  bestämmelse.

## Fyll resten

Med <img src="../../rita_detaljplan/icons/fill_use.svg" width="18" alt="">&nbsp;**Fyll användning** och <img src="../../rita_detaljplan/icons/fill_property.svg" width="18" alt="">&nbsp;**Fyll egenskap** fyller du det som saknas med ett klick, i stället för att rita det.

1. Klicka på <img src="../../rita_detaljplan/icons/fill_use.svg" width="18" alt="">&nbsp;**Fyll användning**.
2. Klicka i en del av planområdet som saknar användning. Den sammanhängande delen fylls med ett nytt
   användningsområde.
3. Verktyget stänger av sig självt efter klicket.

<img src="../../rita_detaljplan/icons/fill_property.svg" width="18" alt="">&nbsp;**Fyll egenskap** fungerar på samma sätt för den del av ett användningsområde som saknar egenskapsyta.

Ligger det som saknas i flera skilda bitar fyller du en bit per klick. Ge sedan ytorna bestämmelser som vanligt.

## Ta bort något

Det som ligger under i hierarkin försvinner när du tar bort det som ligger över:

| Du tar bort | Det här försvinner också |
|---|---|
| Ett planområde | Användningsytor, egenskaper och bestämmelser på det. |
| Ett användningsområde | Egenskaperna på det och deras bestämmelser. En egenskap som ligger på flera användningar behåller delen som ligger på dem som finns kvar. |
| Ett egenskapsområde | Bara egenskapen och dess bestämmelser. |

Hjälplagren påverkas aldrig. Meddelandefältet berättar vad som togs bort. Med <img src="../../rita_detaljplan/icons/undo.svg" width="18" alt="">&nbsp;**Ångra** kommer allt tillbaka.

## Dela en yta

Delar du en yta med QGIS delaverktyg (**Dela objekt**) behåller båda delarna ytans bestämmelser. Det som ligger under i
hierarkin delas på samma ställe:

- Delar du ett användningsområde delas egenskapsområden och egenskapslinjer som korsar delningen.
- Delar du planområdet delas användningar, egenskapsområden och egenskapslinjer.

Meddelandefältet berättar vad som delades.

## Hjälplager

Överst i planens grupp finns tre hjälplager: <img src="../../rita_detaljplan/icons/helper_point.svg" width="18" alt="">&nbsp;**Hjälppunkter**, <img src="../../rita_detaljplan/icons/helper.svg" width="18" alt="">&nbsp;**Hjälplinjer** och <img src="../../rita_detaljplan/icons/helper_area.svg" width="18" alt="">&nbsp;**Hjälpytor**. Använd dem för
konstruktionslinjer och referenser.

- De ritas fritt och klipps aldrig.
- De påverkas inte av hierarkin.
- De följer **aldrig** med i leveransen till NGP.

Knappen för hjälplinje har en pil. Klicka på pilen för att välja <img src="../../rita_detaljplan/icons/helper_area.svg" width="18" alt="">&nbsp;**hjälpyta** eller <img src="../../rita_detaljplan/icons/helper_point.svg" width="18" alt="">&nbsp;**hjälppunkt**. Knappen byter då
ikon och ritar med det du valde senast.

### Gör ett hjälpobjekt till ett planobjekt

1. Klicka på en hjälpyta, hjälplinje eller hjälppunkt med verktyget <img src="../../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Planbestämmelser**.
2. Välj en bestämmelse.
3. Objektet **flyttas** till rätt planlager: en hjälpyta blir en användnings- eller egenskapsyta, en hjälplinje blir
   en egenskapslinje och en hjälppunkt en egenskapspunkt.

Har du höjder i en inmätning eller ritning kan du alltså importera dem som hjälppunkter (se nedan) och sedan ge dem
höjdbestämmelsen en i taget.

Samma regler gäller som när du ritar, så ytan kan klippas. Går det inte, till exempel för att ytan ligger utanför
planområdet, får du en förklaring och hjälpobjektet ligger kvar. Markerar du flera hjälpobjekt kan de få samma
bestämmelse på en gång.

## Importera geometrier

Har du underlag i ett annat format, till exempel en DXF från en konsult, kan du hämta in geometrierna till
hjälplagren.

1. Klicka på <img src="../../rita_detaljplan/icons/import_geometry.svg" width="18" alt="">&nbsp;**Importera geometrier** (lådan med pil nedåt) eller välj **Rita Detaljplan → Importera geometrier…**.
2. Välj ett lager som redan finns i QGIS, eller lägg till en datakälla i dialogen: GeoPackage, Shape, DXF,
   databaser, WFS med flera.
3. Kryssa i **Bara markerade objekt** om du bara vill ta med det du markerat i källan.
4. Starta importen.

<!-- BILD: importera-geometrier.png | Dialogen Importera geometrier med en DXF-fil vald -->

Det här händer:

- Bara **geometrin** följer med, inga attribut.
- Ytor hamnar i *Hjälpytor*, linjer i *Hjälplinjer* och punkter i *Hjälppunkter*.
- Geometrin omvandlas till planens koordinatsystem, kurvor görs raka och höjdvärden tas bort.
- Källan ändras inte.

### Ritningar från CAD

- **Be helst om DXF.** En DWG går bara att lägga till i dialogen om den är sparad i formatet AutoCAD 2000.
- **Har du bara en DWG** kan du prova QGIS egen import, *Projekt → Importera/exportera → Importera lager från DWG/DXF*, och sedan
  välja lagren därifrån i dialogen. Den läser format till och med AutoCAD 2013, men inte AutoCAD 2018. Be annars avsändaren att spara
  om filen.
- **Gör ytor av slutna gränser.** I en ritning är en yta ofta bara ritad som sin gräns. Med rutan ikryssad blir en sluten linje, eller
  linjer som möts, en yta i *Hjälpytor*. Rutan är ikryssad från början när lagret är en DXF eller DWG, och går att kryssa i för andra
  linjelager. Linjer som inte sluter någon yta hamnar i *Hjälplinjer* som vanligt.
- **Glapp lämnas.** Linjer som inte möts på en millimeter när blir ingen yta. Rita då ytan med snappning mot linjerna.
- **Ta bara med det du behöver.** Alla linjer i lagret räknas, så hus och ramar blir också ytor. Markera gränserna i ritningen först och
  kryssa i **Bara markerade objekt**.
- **Planområdet** får du inte ur importen. Rita det med snappning mot hjälpytan eller hjälplinjen.
- **Kontrollera läget.** En DXF anger inget koordinatsystem. Välj rätt system för lagret i QGIS innan du importerar, annars antas
  filen ligga i planens.

Spara med <img src="../../rita_detaljplan/icons/stop.svg" width="18" alt="">&nbsp;**Avsluta redigering**, eller ta bort dem igen med [**Ångra**](#ångra).

## Rita exakt

När du börjar rita slås snappning på automatiskt, även mot korsningar där två linjer korsar varandra utan gemensam
punkt. QGIS *Avancerad digitalisering* är också på medan du redigerar, utan att panelen syns.

- **Mått vid muspekaren:** när du har satt första punkten visas en ruta med längd och vinkel. Skriv bara siffrorna, till
  exempel `12,5`, så låses längden medan du skriver. **Tab** går till vinkeln och **Enter** sätter punkten.
    - Vinkeln räknas motsols från öster: 0 är åt höger, 90 uppåt och -90 nedåt.
      Linjen går åt det håll du skriver, var muspekaren än är.
    - Cirkeln har **Radie**, och rektangeln frågar efter **Längd** och **Vinkel** och sedan **Bredd**. Flytta, Kopiera och
      Brytpunkter har **Avstånd** och **Vinkel**.
    - **Backsteg** raderar det du har skrivit, och **Esc** släpper låsen. **D** och **A** går direkt till längden och vinkeln.
    - Vill du hellre ha QGIS egen ruta slår du på den i panelen Avancerad digitalisering. Då visas den i stället.
- **Panelen:** vill du se hela panelen väljer du **Visa → Paneler → Avancerad digitalisering** i QGIS. Den döljs igen nästa
  gång du börjar redigera.
- **Parallell / Vinkelrätt:** slå på läget och snappa mot en befintlig linje medan du ritar. QGIS låser då vinkeln mot
  den linjen.
- **Spårning:** ritar automatiskt längs kanter som redan finns, fram till nästa snappade punkt.

## Markera och flytta texter

<img src="../../rita_detaljplan/icons/select.svg" width="18" alt="">&nbsp;**Markera** (pilen) markerar ytor och linjer, oavsett vilket lager som är valt i lagerpanelen.

- Klicka för att markera en yta, eller dra en rektangel för att markera allt den rör vid.
- Ligger flera ytor på varandra får du välja vilken du menar.
- **Ctrl-klick** eller **Skift-klick** lägger till i markeringen.
- **Högerklick** eller <img src="../../rita_detaljplan/icons/deselect.svg" width="18" alt="">&nbsp;**Avmarkera alla** tar bort markeringen.

Det markerade lagret blir aktivt, så att du direkt kan flytta, redigera brytpunkter eller radera.

<img src="../../rita_detaljplan/icons/text.svg" width="18" alt="">&nbsp;**Text** (bokstaven A med en ram) markerar och flyttar bestämmelsernas texter:

1. Klicka på en text, eller dra en rektangel.
2. Dra den markerade texten dit du vill ha den. Alla markerade texter flyttas lika långt.
3. Flyttar du en text utanför sin yta ritas en tunn ledlinje in i ytan.
4. Dra i ett hörn på en text (användning eller egenskap) för att ändra textrutans form. Texten radbryts efter den nya bredden.
5. **Rotera texten** (användning och egenskapsytor): håll musen strax utanför ett hörn på en markerad text. Markören
   blir en rotationspil. Dra för att vrida texten runt sin mitt. Håll ned **Skift** för att låsa vinkeln till steg om 15
   grader. Själva hörnet ändrar fortfarande textrutans form, också på en roterad text. En text som roterats ligger kvar
   där den är och går att flytta som vanligt.

Tryck **Delete** för att återställa automatisk placering, form och vågrät vinkel, och **Esc** för att avmarkera. Textstorleken ändras inte här,
utan styrs av referensskalan (se [Planens uppgifter](planens-uppgifter.md#referensskala)).

En yta i flera delar (en bestämmelse som gäller flera skilda ytor, till exempel efter en import) har en text på **varje
del**:

- Ytan har bara ett sparat textläge. Flyttar du en av texterna gäller flytten den del som ligger närmast det nya läget.
  Flyttar du sedan texten på en annan del går den första tillbaka till sin automatiska plats.
- Textrutans bredd och vinkeln gäller texterna på alla delar.
- En linje i flera delar har också en text på varje del, men flyttar du den samlas texten på det nya läget.

<img src="../../rita_detaljplan/icons/labels.svg" width="18" alt="">&nbsp;**Dölj texter** (A med ett rött streck) stänger tillfälligt av beteckningarna på kartan när de är i vägen.
Klicka igen för att visa dem.

## Nästa steg

Fortsätt med [Bestämmelser](bestammelser.md).
