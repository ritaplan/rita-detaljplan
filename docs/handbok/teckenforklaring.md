# Teckenförklaring och plankarta

Pluginet skapar planens **teckenförklaring** i QGIS layoutläge. Vill du ha en färdig utgångspunkt för hela plankartan
finns också **exempellayouter** i A1–A4, liggande och stående, med karta, teckenförklaring, norrpil, skalstock och
titelruta.

[![Film: Gör plankartan med teckenförklaring och exportera den som PDF (2 min)](https://ritaplan.xyz/film/detaljplan/teckenforklaring.jpg)](https://ritaplan.xyz/film/detaljplan/teckenforklaring.mp4)

## Exempellayout för plankartan

1. Välj **Rita Detaljplan → <img src="../../rita_detaljplan/icons/layout.svg" width="18" alt="">&nbsp;Skapa exempellayout för plankarta…**.
2. Välj **pappersformat**: A1, A2, A3 eller A4, liggande eller stående. A2 liggande är förvalt om planen ryms där i
   referensskalan, annars A1 liggande.
3. En ny layout skapas och öppnas med
   - **kartan** i planens referensskala och med planområdet i mitten, med koordinatkryss i planens
     koordinatsystem,
   - **teckenförklaringen** till höger om kartan (liggande) eller under den (stående),
   - **norrpil**, **skala** (till exempel *1:1 000 (A2)*) och **skalstock**,
   - **grundkartans beteckningar** och **upplysningar** (plan- och bygglagen, koordinat- och höjdsystem),
   - en **titelruta** med skede (till exempel *SAMRÅDSHANDLING*), planens namn, kommun, ritad av, datum och rader för
     antagande och laga kraft.
4. Lägg till grundkartan i kartan och anpassa resten, till exempel kommunens logotyp, färger, typsnitt och vem som ritat
   planen. Objekten i layouten är låsta så att de inte flyttas av misstag. Lås upp dem med **Element → Lås upp allt** innan
   du ändrar.
5. Spara layouten som mall med **Layout → Spara som mall…**, så kan du använda den för nästa plan.

<!-- BILD: exempellayout.png | Exempellayouten: karta, teckenförklaring, norrpil, skalstock och titelruta på A2 -->

Exempellayouterna är en **utgångspunkt**, inte mallar som bestämmer hur kommunens plankartor ska se ut. Alla åtta är samma
plankarta: de liggande är samma sida i olika storlek, och de stående har kartan överst. Skedet, planens namn, kommunen och
datumen för antagande och laga kraft hämtas från <img src="../../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;*Planens uppgifter* när layouten skapas; det som saknas står som
*202x-xx-xx*. Ändrar du uppgifterna senare skapar du en ny exempellayout eller skriver om texten i layouten.

Mallarna finns också som vanliga QGIS-mallar (`.qpt`) i pluginets mapp `data/layouts/`, så att du kan öppna dem i
layoutläget och göra en egen mall av dem. Den streckade rutan *Plats för teckenförklaring* visar var teckenförklaringen
ska ligga och skrivs inte ut.

> Ryms inte planen i kartan i referensskalan i det format du valt får du en varning. Ändra då skalan i kartans
> egenskaper eller välj ett större format.

## Skapa teckenförklaringen

1. Öppna eller skapa en **layout** i QGIS.
2. Vill du bestämma var teckenförklaringen ska ligga: rita ett objekt, till exempel en rektangel, och markera det.
   Teckenförklaringen fyller då den ytan. Annars läggs den längst till höger på sidan.
3. Klicka på <img src="../../rita_detaljplan/icons/legend.svg" width="18" alt="">&nbsp;**Teckenförklaring** i verktygsfältet *Rita Detaljplan* i layoutfönstret.

<!-- BILD: teckenforklaring-layout.png | En layout med en färdig teckenförklaring till höger om kartan -->

Teckenförklaringen blir en grupp som du kan flytta. Klickar du på knappen igen ersätts den på samma plats, till exempel
när du ändrat i planen.

Är den för lång för ytan görs den mindre eller delas i två kolumner, och du får en varning.

> Syns inte verktygsfältet? Det kan döljas under menyn *Visa* eller med högerklick på verktygsfälten i layoutfönstret.

## Exportera plankartan som PDF

Klicka på <img src="../../rita_detaljplan/icons/export_pdf.svg" width="18" alt="">&nbsp;**Exportera PDF** bredvid teckenförklaringsknappen när layouten är klar och välj var filen ska sparas. Det är
hela exporten: knappen sköter inställningarna och kontrollerar filen efteråt.

- **Vektorgrafik:** kartan blir ritade linjer och ytor, inte en bild, så att filen går att göra om till PDF/A.
- **Ingen georeferens:** en plankarta behöver den inte, och den ger anmärkningar i en strikt PDF/A-kontroll.
- **Kontrollen** läser den färdiga filen och säger till om Acrobat inte kan spara sidan som bild (felet ”Streckargument
  är ogiltiga”), om kartan blev en bild, om filen innehåller genomskinlighet eller georeferens som en PDF/A-konvertering
  måste hantera, och om filen redan är PDF/A.

Pluginet gör inte filen till PDF/A. Konvertera den i till exempel Acrobat (helst till PDF/A-2b) och kontrollera resultatet
med en PDF/A-validerare som veraPDF. I en PDF med vektorutskrift finns inget blandningsläge: användningens färg täcker
då grundkartan. Vill du att grundkartan ska synas genom planens färger, lägg den överst i lagerpanelen.

## Exportera plankartan till DXF

Behöver någon plankartan i ett CAD-program kan du spara den som DXF:

1. Välj **Rita Detaljplan → <img src="../../rita_detaljplan/icons/export_dxf.svg" width="18" alt="">&nbsp;Exportera plankartan till DXF…** i menyn, eller **Spara plankartan som DXF** i dialogen
   <img src="../../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;*Leverans och export*.
2. Välj var filen ska sparas.

Kartan får samma utseende som i QGIS, i meter och i planens koordinatsystem. Koordinatsystemet står inte i filen, så tala om
för mottagaren vilket det är.

| I planen | I DXF-filen |
|---|---|
| Gränser | polylinjer med rätt streck och bredd. Gränser som sammanfaller ritas en gång, som i kartan |
| Användning | ytor fyllda med användningens färg, ett lager för varje beteckning, till exempel *DP_Användning B* |
| Prickmark, korsmark och ringprickad mark | ett block för varje yta |
| Utfartsförbud, stängsel och lutningspilar | linjer och block |
| Beteckningar | texter som går att redigera |

- Alla planens lager börjar med **DP_**, så att de hålls ihop i CAD-programmets lagerlista.
- Mönster, streck och texter har rätt storlek i planens skala (referensskalan i *Planens uppgifter*).
- Alla beteckningar följer med, även de som kartan döljer för att de krockar med en annan text. Flytta dem vid behov i
  CAD-programmet.
- Teckenförklaringen, planbestämmelsernas text, hjälplagren och grundkartan följer inte med.
- LibreCAD ritar gränserna med sina egna streck, som liknar men inte är exakt desamma som plankartans.
  Linjernas bredd visas bara under *File → Print Preview*: klicka på *Fit to page* och skriv planens skala.
- Ser alla linjer lika tunna ut i AutoCAD är visningen av linjebredd avstängd. Slå på den med kommandot `LWDISPLAY`.

QGIS egen export (*Projekt → Importera/exportera*) tappar gränsernas streck, prickmarken och de flesta beteckningarna.

## Vad som kommer med i teckenförklaringen

- Rubrikerna **PLANBESTÄMMELSER**, **GRÄNSLINJER**, **ANVÄNDNING AV …** och **EGENSKAPSBESTÄMMELSER FÖR …**, med
  kategorier.
- Längst ned **GENOMFÖRANDETID**.
- Färgrutor och mönster med samma symboler som i kartan.
- Beteckningar med nedsänkta siffror.

## Anpassa utseendet

Klicka på <img src="../../rita_detaljplan/icons/legend_settings.svg" width="18" alt="">&nbsp;**Inställningar för teckenförklaring** bredvid knappen. Där ställer du in

- teckensnitt,
- storlek på rubriker och texter,
- storlek på rutor och linjer,
- avstånd mellan ruta och text, rader, underrubriker, rubriker och kolumner,
- om den inledande texten ska vara med,
- om allt ska skalas efter sidans bredd. Måtten gäller A1.

Inställningarna sparas i din QGIS-profil. En teckenförklaring som redan finns görs om på samma plats.

> Standardteckensnittet är **Arial**. Finns det inte på datorn väljer QGIS ett annat. Byt i så fall teckensnitt i
> inställningarna.

## Utskrift och symbologi

Symbologin följer Boverkets föreskrifter och kommer från stilbiblioteket
[Detaljplaner (Bfs 2020:6)](https://hub.qgis.org/styles/238/).

Användningens färg ritas med blandningsläget *Multiplicera*, så att grundkartans byggnader och gränser syns genom
färgen. En PDF med vektorutskrift har inget blandningsläge. Där täcker användningens färg grundkartan, men
egenskapernas mönster syns.
