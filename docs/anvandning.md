# Användarhandbok – Rita Detaljplan

Rita Detaljplan är ett QGIS-plugin för att rita detaljplaner enligt Boverkets föreskrifter, kontrollera dem mot
Lantmäteriets regler och leverera dem till Nationella geodataplattformen (NGP).

Handboken går igenom arbetet steg för steg, i den ordning du normalt gör det. Är du ny börjar du med
[Kom igång](handbok/kom-igang.md).

[![Film: En detaljplan från början till slut (3,5 min)](https://ritaplan.xyz/film/detaljplan/oversikt.jpg)](https://ritaplan.xyz/film/detaljplan/oversikt.mp4)

## Innehåll

1. [Kom igång](handbok/kom-igang.md) – installera, skapa en plan och lär känna verktygsfälten
2. [Rita planen](handbok/rita-planen.md) – planområde, användning, egenskap, hjälplager och import
3. [Bestämmelser](handbok/bestammelser.md) – välja, ändra och kopiera planbestämmelser
4. [Planens uppgifter](handbok/planens-uppgifter.md) – namn, syfte, genomförandetid, motiv, beslut och handlingar
5. [Kontrollera planen](handbok/kontrollera.md) – NGP-kontrollen och topologikontrollen i samma panel, och sköldens färg
6. [AI-assistenten](handbok/ai-assistent.md) – låt Claude eller ChatGPT rita i planen
7. [Leverans och export](handbok/leverera.md) – leverera till NGP, spara som JSON, planområdesgränsen till Lantmäteriet, DXF och import av en leverans
8. [Teckenförklaring och plankarta](handbok/teckenforklaring.md) – teckenförklaringen och en exempellayout för plankartan
9. [Tagga planbeskrivning](handbok/tagga-planbeskrivning.md) – tagga planbeskrivningen enligt BFS 2020:8
10. [Arkivpaket](handbok/arkivpaket.md) – förbered planen för långtidsbevarande
11. [Lagring, databaser och flera planer](handbok/lagring.md) – GeoPackage, PostGIS och utcheckning
12. [Sätta upp en databas](handbok/databas.md) – för databasansvariga: schema, rättigheter och användare
13. [Under huven](handbok/teknik.md) – datamodellen, databasen, utcheckningen och leveransen tekniskt

## Arbetsgången i korthet

1. <img src="../rita_detaljplan/icons/new.svg" width="18" alt="">&nbsp;**Ny detaljplan** – välj kommun, koordinatsystem och var planen ska lagras.
2. <img src="../rita_detaljplan/icons/plan.svg" width="18" alt="">&nbsp;**Rita planområdet** med pennan och fyll i <img src="../rita_detaljplan/icons/info.svg" width="18" alt="">&nbsp;*Planens uppgifter*.
3. <img src="../rita_detaljplan/icons/use.svg" width="18" alt="">&nbsp;**Rita användningsområden** som täcker hela planområdet.
4. <img src="../rita_detaljplan/icons/property.svg" width="18" alt="">&nbsp;**Rita egenskapsområden** och <img src="../rita_detaljplan/icons/line.svg" width="18" alt="">&nbsp;egenskapslinjer.
5. <img src="../rita_detaljplan/icons/assign.svg" width="18" alt="">&nbsp;**Tilldela bestämmelser** till alla ytor.
6. **Skriv motiven** och fyll i beslut och handlingar.
7. <img src="../rita_detaljplan/icons/stop.svg" width="18" alt="">&nbsp;**Avsluta redigeringen** och <img src="../rita_detaljplan/icons/validate.svg" width="18" alt="">&nbsp;**kontrollera planen**.
8. <img src="../rita_detaljplan/icons/deliver.svg" width="18" alt="">&nbsp;**Leverera** till NGP eller spara som JSON-fil.
9. <img src="../rita_detaljplan/icons/layout.svg" width="18" alt="">&nbsp;**Skapa plankartan** med exempellayouten, eller teckenförklaringen i en egen layout.
10. <img src="../rita_detaljplan/icons/archive.svg" width="18" alt="">&nbsp;**Skapa ett arkivpaket** för arkivering.

## Visa planerna i en webbkarta

Planer som checkats in i PostGIS (se [Lagring, databaser och flera planer](handbok/lagring.md)) kan visas i
kommunens webbkarta direkt ur databasen, utan någon export. Ett klick på en plan öppnar en panel med planens
uppgifter, plankartan, planbeskrivningen och bestämmelserna i området med motiv. Det görs inte i pluginet, utan med
en integration för kartklienten:

- [Integration för Origo](https://github.com/ritaplan/rita-detaljplan-origomap): databasvyerna med de offentliga
  planerna, GeoServer eller QGIS Server och panelen i Origo 2.x
- [Integration för Hajk](https://github.com/ritaplan/rita-detaljplan-hajk): samma panel som ett plugin för Hajk 4.x,
  med samma databasvyer och karttjänst

## Mer information

- [Kända begränsningar](kanda-begransningar.md) – läs innan du använder pluginet i ett skarpt ärende
- [Regler från Lantmäteriets vägledning](ngp-regler.md) – underlaget för kontrollen och exporten
- [Säkerhetsbeskrivning](sakerhet.md) – vilka data som skickas vart
- [Utveckling](utveckling.md) – köra koden och testerna
- [Ändringslogg](../CHANGELOG.md)
- [Rapportera fel eller önskemål](https://github.com/ritaplan/rita-detaljplan/issues)

Under **Rita Detaljplan → <img src="../rita_detaljplan/icons/about.svg" width="18" alt="">&nbsp;Om Rita Detaljplan…** ser du vilken version du har, och där finns länkar hit och till
[ritaplan.xyz](https://ritaplan.xyz).

## För den tekniskt intresserade

Hur planen är lagrad, hur databasen och utcheckningen fungerar och vad som händer vid export och leverans beskrivs i
[Under huven](handbok/teknik.md).
