# Bilder och filmer i handboken

Det här är en arbetsbeskrivning för dig som skriver handboken. Den visas inte på ritaplan.xyz.

Handboken skrivs som Markdown i `docs/`. Samma filer visas på GitHub och på
[ritaplan.xyz/handbok-dp.html](https://ritaplan.xyz/handbok-dp.html), som hämtar dem direkt från GitHub. Ändrar du i `docs/`
och pushar till `main` syns ändringen på webbplatsen inom en kvart.

## Platshållare

Där en bild eller film ska in finns en kommentar. Den syns inte, varken på GitHub eller på webbplatsen:

```
<!-- BILD: ny-plan-dialog.png | Dialogen Ny detaljplan med kommun och koordinatsystem ifyllda -->
<!-- FILM: kom-igang | Från installation till ett ritat planområde, ca 3 min -->
```

Texten efter `|` beskriver vad bilden eller filmen ska visa. Lista alla platshållare som återstår med:

```bash
grep -rn "<!-- \(BILD\|FILM\):" docs/
```

## Lägga in en skärmbild

1. Ta skärmbilden i QGIS och spara den som PNG i `docs/images/handbok/`, med namnet från platshållaren.
2. Byt ut kommentaren mot en vanlig bildlänk. Skriv en alternativtext som beskriver vad bilden visar:

   ```markdown
   ![Dialogen Ny detaljplan med kommun och koordinatsystem ifyllda](../images/handbok/ny-plan-dialog.png)
   ```

Tips:

- Beskär bilden till det som är viktigt, till exempel bara dialogen.
- Bredd omkring 1200–1600 pixlar räcker. Komprimera gärna med till exempel [Squoosh](https://squoosh.app/).
- Använd en exempelplan utan känsliga uppgifter.

## Visa ett verktygs ikon

När texten nämner ett verktyg, en knapp eller ett menyval som har en ikon i pluginet står ikonen före namnet:

```markdown
Klicka på <img src="../../rita_detaljplan/icons/open.svg" width="18" alt="">&nbsp;**Öppna**.
Välj **Rita Detaljplan → <img src="../../rita_detaljplan/icons/new.svg" width="18" alt="">&nbsp;Ny detaljplan…**.
```

- Länka alltid till pluginets egen fil i `rita_detaljplan/icons/`. Byts ikonen i pluginet byts den då också i handboken.
- Lämna `alt` tom: namnet står redan intill. `&nbsp;` hör till: webbplatsen håller ihop ikonen med första ordet i namnet.
- Nämns samma verktyg flera gånger i ett stycke räcker ikonen första gången.
- Sätt inga ikoner i rubriker, eftersom länkarna till rubrikerna kan ändras då.
- QGIS egna knappar och knappar utan ikon får ingen.
- I `docs/anvandning.md` börjar sökvägen med `../` i stället för `../../`.

## Lägga in en film

Filmerna ligger på ritaplan.xyz, inte i repot. Lägg varje film och en stillbild (poster) i mappen `film/detaljplan/` på
webbplatsen:

```
ritaplan.xyz/film/detaljplan/kom-igang.mp4     filmen (H.264, MP4)
ritaplan.xyz/film/detaljplan/kom-igang.jpg     stillbild som visas innan filmen startar
ritaplan.xyz/film/detaljplan/kom-igang.vtt     undertexter (bara om texten inte redan syns i filmen)
```

Byt sedan ut kommentaren mot en bild som länkar till filmen:

```markdown
[![Film: Från installation till ett ritat planområde (3 min)](https://ritaplan.xyz/film/detaljplan/kom-igang.jpg)](https://ritaplan.xyz/film/detaljplan/kom-igang.mp4)
```

- **På GitHub** syns stillbilden. Ett klick öppnar filmen.
- **På ritaplan.xyz** byts länken automatiskt ut mot en spelare (video.js). Finns en `.vtt`-fil med samma namn visas
  den som svenska undertexter.

Regeln är att en länk till en `.mp4`- eller `.webm`-fil på ritaplan.xyz blir en spelare.

Tips:

- Spela in i 1920 × 1080 och håll filmerna korta, helst under 3 minuter. Hellre flera korta än en lång.
- Exportera som MP4 (H.264) så fungerar filmen i alla webbläsare.
- Undertexter hjälper den som inte kan lyssna och gör filmen sökbar.
- Ge en ny version av en film ett nytt filnamn och byt länken. Webbläsaren sparar filmer i sju dagar, så under samma namn
  fortsätter den som redan har tittat att se den gamla.

## Platshållare som återstår

| Sida | Bilder | Filmer |
|---|---|---|
| [Kom igång](kom-igang.md) | installera-pluginkalla, ny-plan-dialog, verktygsfalt-oversikt, flytande-verktygsfalt | |
| [Rita planen](rita-planen.md) | hierarki, egenskapspunkt, importera-geometrier | |
| [Bestämmelser](bestammelser.md) | tilldela-fonster | |
| [Planens uppgifter](planens-uppgifter.md) | planens-uppgifter | |
| [Kontrollera planen](kontrollera.md) | kontrollera-planen, topologikontroll | |
| [Leverans och export](leverera.md) | leverans-och-export, ngp-installningar | |
| [Teckenförklaring och plankarta](teckenforklaring.md) | exempellayout, teckenforklaring-layout | |
| [Tagga planbeskrivning](tagga-planbeskrivning.md) | tagga-steg-2 | |
| [Arkivpaket](arkivpaket.md) | arkivpaket-dialog | |
| [Lagring](lagring.md) | | |

## Skrivregler

- Skriv **du** till läsaren och använd aktiv form: "Klicka på …", inte "Det klickas på …".
- Använd **numrerade steg** för det man gör i ordning och **punktlistor** för det som inte har en ordning.
- Skriv knappar, menyer och fält i **fetstil** och med samma namn som i pluginet: **Planens uppgifter**,
  **Rita Detaljplan → Ny detaljplan…**.
- Använd citatblock (`>`) för viktiga varningar och tips.
- Varje sida slutar med en länk till nästa steg.
- Nya sidor läggs i `docs/handbok/` och i innehållsförteckningen i `docs/anvandning.md`. Webbplatsen bygger sin meny
  från den listan.
