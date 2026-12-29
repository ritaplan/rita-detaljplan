"""Hur planbestämmelser såg ut, var de stod och hur de formulerades under olika tider, för AI-assistentens läsning av pdf:er.

Epokerna bygger på de statliga anvisningarna: Byggnadsstyrelsens publikation 1950:2, Planverkets publikation 37 (1970), Planverkets
detaljplaneanvisningar (1976) och Boverkets Boken om detaljplan (1996 och 2002), alla på boverket.se under Äldre regler om planering.
Ämnena bygger på formuleringar ur 102 planer från före 1988 i NGP, där kommunerna själva har angett både den ursprungliga
formuleringen och vilken post i planbestämmelsekatalogen de valde. Kommuner följde inte alltid anvisningarna: planens egen
teckenförklaring och egna bestämmelser går alltid före."""
from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

_KM = "DP_KM_"
_EG = "DP_KM_Eg_"


@dataclass(frozen=True)
class Era:
    first: int
    last: int
    name: str
    where: str
    signs: str
    words: str
    traps: str


@dataclass(frozen=True)
class Topic:
    """Ett slags krav i en äldre plan: hur det känns igen och vilka poster i katalogen kommunerna har valt för det."""
    name: str
    pattern: str
    codes: tuple[str, ...]
    hint: str = ""
    keep: bool = False  # dagens poster betyder inte riktigt samma sak: Boverket rekommenderar tolkningsbestämmelsen


_ORDER_BL = ("§ 1 användning, § 2 mark som inte får bebyggas, § 3 ledningar och allmän trafik, sedan byggnadssätt, tomtstorlek, "
             "byggnads läge, bebyggd del av tomt och antal byggnader, våningsantal, byggnadshöjd, taklutning, antal lägenheter och "
             "sist utfart och stängsel. Paragrafnumren skiljer sig mellan planer.")
_SHARED_SIGNS = ("prickar: får inte bebyggas. Kryss: bara uthus, garage och liknande. Prickar och kryss: uthus bara undantagsvis. "
                 "Ringar: får överbyggas eller underbyggas. Romersk siffra: högsta antal våningar. Siffra i romb: byggnadshöjd i meter, med + "
                 "höjd över nollplanet. Siffra i triangel: största taklutning i grader. +siffra vid gata: gatuhöjd. Siffra i cirkel: annan "
                 "markhöjd. u: underjordiska ledningar. x: allmän gångtrafik. z: allmän gatutrafik. ")
_OLD_LETTERS = ("A allmänt ändamål, B bostäder, H handel, J industri, Jm småindustri, G garage, C samlingslokaler, K begravningsplats, "
                "E säkerhetsområde (Es transformator, El högspänning), T trafik (Ta gata, Tp parkering, Tj järnväg, Th hamn), R fritid och "
                "idrott, V vatten, U upplag. Tillägg: F fristående hus, S sammanbyggda hus (Sr radhus, Sk kedjehus), Ö öppet "
                "byggnadssätt, fristående eller två och två. BF är alltså två krav: bostäder och fristående hus.")
_TRAP_LETTERS = ("Bokstäverna betyder inte samma sak som i dag: K är inte kontor, S inte skola, F inte flyg, V inte hamn och E inte "
                 "alltid teknisk anläggning.")
_TRAP_BS = ("39 § byggnadsstadgan om avstånd till tomtgräns gällde om planen inte sa annat, och står därför oftast inte i planen: "
            "nämn det för användaren men hitta inte på en rad.")

ERAS = (
    Era(1800, 1949, "Före 1950: stadsplanelagarna 1907 och 1931 och första åren med byggnadslagen",
        "Kartan är ofta handritad och har få tecken. Bestämmelserna står i en egen maskinskriven handling, i paragrafer och moment, "
        "ibland i slutet av beskrivningen eller i länsstyrelsens beslut. Avstyckningsplaner har ofta nästan inga bestämmelser.",
        "Ingen gemensam standard: läs kartans egen teckenförklaring. Vanligt är svarta prickar (får inte bebyggas), svarta kryss (uthus) och "
        "bokstäver med planens egen betydelse, till exempel M för affärer.",
        "\"må icke\", \"skall\", \"Å med B betecknat område får byggnad endast uppföras för bostadsändamål\", \"boningshus\", \"gårdsbyggnad\", "
        "mått med bokstäver och siffror, bråkdelar som \"en fjärdedel av tomtens areal\", höjd ibland till taknocken, på kartan ibland i rektangel.",
        "Ett moment innehåller ofta flera krav och ett undantag som byggnadsnämnden får medge. En eller två höjder kan gälla för huvudbyggnad och "
        "uthus var för sig."),
    Era(1950, 1969, "1950 till 1969: Byggnadsstyrelsens anvisningar 1950:2",
        "Stadsplane- eller byggnadsplanebestämmelserna är en egen handling som hör till kartan. Kartan har bara beteckningar och en "
        "teckenförklaring med korta namn. Ordningen är oftast " + _ORDER_BL,
        _SHARED_SIGNS + "v efter våningssiffran (Iv, IIv): vind får inredas utöver våningarna. " + _OLD_LETTERS,
        "\"Med B betecknat område får användas endast för bostadsändamål\", \"Med punktprickning betecknad mark får icke bebyggas\", \"Å med I eller "
        "II betecknat område får byggnad icke uppföras till större höjd än respektive 4,4 och 7,6 meter\", \"tomtplats får icke givas mindre "
        "areal än\", \"må dock medgivas\".",
        _TRAP_LETTERS + " Höjder står ofta bara i texten, kopplade till våningssiffran, och inte på kartan. " + _TRAP_BS),
    Era(1970, 1976, "1970 till 1976: Planverkets publikation 37",
        "Bestämmelserna är en egen handling. Ordningen är oftast " + _ORDER_BL,
        _SHARED_SIGNS + "n: vind får inte inredas utöver våningarna (tidigare angavs i stället v där den fick inredas). Siffra i rektangel: "
        "största byggnadsyta i kvadratmeter, ibland våningsyta. Ofyllda cirklar längs en gräns: utfartsförbud. Fyllda cirklar: utfartsförbud "
        "och stängsel. " + _OLD_LETTERS,
        "\"Å\" och \"må\" byts mot \"På\" och \"får\". \"På med siffra i romb betecknat område får byggnad uppföras till högst den höjd i meter som "
        "siffran anger\", \"Av tomt som omfattar med F betecknat område får högst en femtedel bebyggas\", \"Utfart må icke anordnas över "
        "områdesgräns som jämväl betecknats med ofyllda cirklar\".",
        _TRAP_LETTERS + " " + _TRAP_BS),
    Era(1977, 1987, "1977 till juni 1987: Planverkets detaljplaneanvisningar 1976",
        "Bestämmelserna är oftast en egen handling, men kortformen kan stå till höger på kartan. Ordningen är oftast § 1 användning, § 2 "
        "mark som inte får bebyggas, § 3 allmän trafik och ledningar, § 4 gemensamma anordningar, sedan markhöjd, byggnadssätt, läge, "
        "exploatering, utformning (våningar, höjd, vind, tak) och sist utfartsförbud.",
        _SHARED_SIGNS + "n: vind får inte inredas utöver våningarna. Siffra i rektangel: största byggnadsyta i kvadratmeter. e med siffra: "
        "exploateringstal eller våningsyta, läs bestämmelsen. g med tillägg: gemensam anordning. Q eller q: kulturhistoriskt värde. Ofyllda "
        "cirklar längs en gräns: utfartsförbud. Fyllda cirklar: utfartsförbud och stängsel. " + _OLD_LETTERS,
        "\"På med romersk siffra betecknat område får byggnad uppföras med högst det antal våningar som siffran anger\", \"Huvudbyggnad får icke "
        "inrymma mer än en bostadslägenhet\", \"Utfart får icke anordnas över områdesgräns som även betecknats med ofyllda cirklar\".",
        _TRAP_LETTERS + " Sluttningsvåning kan vara tillåten utöver våningsantalet. " + _TRAP_BS),
    Era(1988, 1995, "Juli 1987 till 1995: plan- och bygglagens första år",
        "Bestämmelserna står oftast på plankartan, till höger, med rubriker i stället för paragrafer. Övergångsplaner från 1987 till 1989 kan "
        "följa den äldre formen. Beskrivning och genomförandebeskrivning är egna handlingar och är inte bestämmelser.",
        "Stor bokstav för användning (B bostäder, H handel, K kontor, J industri, S skola, C centrum, E tekniska anläggningar), versala ord för "
        "allmän plats (LOKALGATA, PARK, NATUR), liten bokstav med index för egenskaper. Prickar och kryss som förut. Siffra i romb: byggnadshöjd. "
        "e: utnyttjandegrad. Romersk siffra: våningar. Cirklar längs en gräns: utfart får inte anordnas.",
        "\"Marken får inte bebyggas\", \"Marken får endast bebyggas med uthus och garage\", \"Marken skall vara tillgänglig för allmänna underjordiska "
        "ledningar\", \"Högsta byggnadshöjd i meter\", \"Lokaltrafik\", \"Naturområde\".",
        "Siffran i romben eller efter e står bara på kartan. Genomförandetid, huvudmannaskap och ändrad lovplikt står under Administrativa "
        "bestämmelser. Rader som börjar med Alternativ, eller hänvisar till ett tecken som inte finns på kartan, är ofta rester av en mall: ta "
        "med det alternativ som stämmer med kartan och fyll i kontrollera."),
    Era(1996, 2014, "1996 till 2014: Boken om detaljplan",
        "Bestämmelserna står på plankartan, oftast till höger, under rubrikerna Användning av mark och vatten, Utformning av allmän plats, "
        "Utnyttjandegrad, Begränsning av markens bebyggande, Markens anordnande, Placering, utformning, utförande, Störningsskydd och "
        "Administrativa bestämmelser.",
        "Som 1987 till 1995. Små bokstäver: e utnyttjandegrad, d fastighetsstorlek, n mark och vegetation, p placering, v utformning och omfattning, "
        "f utseende, b byggnadsteknik, k varsamhet, q skydd, m störningsskydd, g gemensamhetsanläggning, u ledningar, x gång- och "
        "cykeltrafik, z körtrafik, a administrativa.",
        "\"Största byggnadsarea i procent av fastighetsarea\", \"Körbar utfart får inte anordnas\", \"Endast källarlösa hus\".",
        "v och n har bytt betydelse: v är utformning och n är mark och vegetation, inte vind. En bokstav utan index och en med index kan båda "
        "finnas."),
    Era(2015, 9999, "Från 2015: Boverkets allmänna råd och föreskrifter",
        "Bestämmelserna står på plankartan under katalogens rubriker.",
        "Beteckningar enligt planbestämmelsekatalogen.", "Nästan samma formuleringar som i katalogen.",
        "Sök med planens egna ord."),
)

# Det som en äldre plan brukar reglera. Listan är till för att AI:n ska märka vad som saknas, inte för att fylla på.
CHECKLIST = ("användning för varje bokstav, allmän plats (gata, väg, park), prickar och kryss, ledningar (u), byggnadssätt (F, S, Ö), "
             "minsta tomtstorlek, avstånd till tomtgräns, bebyggd del av tomt eller största yta, antal byggnader, antal lägenheter, bostad i "
             "uthus, våningar, vind, höjd för huvudbyggnad och för uthus, taklutning, gatuhöjder, utfartsförbud och stängsel")

_OLD = "_Aldre"
TOPICS = (
    Topic("mark som inte får bebyggas", r"(prick\w*|mark(en)?|område)\b.{0,90}\b(icke|ej|inte) (får )?bebygg|(ytpunkt|kvartersdel)\w*.{0,90}(icke|ej|inte) uppför|"
          r"(icke|ej|inte) får bebyggas|byggnad(er)? får (inte|ej|icke) uppföras(?! (till|med|närmare|på|inom|i ))|får (inte|ej) förses med byggnad",
          (_EG + "BegransningAvMarkensUtnyttjande_EjByggnadsverk_Prickmark",
           _EG + "BegransningAvMarkensUtnyttjande_EjByggnadsverk_EjByggnadsverkPrickmark",
           _EG + "BegransningAvMarkensUtnyttjande_EjByggnadsverk_EjByggnadsverkPrickmark_Annan",
           _EG + "BegransningAvMarkensUtnyttjande_EjByggnadsverk_Prickmark_Aldre"),
          "Prickmark hindrade byggnader men sällan parkering, och hur murar och plank räknades har skiftat. Därför betyder dagens poster inte "
          "riktigt samma sak.", keep=True),
    Topic("mark för bara uthus", r"kors\w*prick|svarta kryss|korsmark|endast (bebyggas )?med .{0,20}uthus|mark för .{0,10}(uthus|gårdsbyggn)",
          (_EG + "BegransningAvMarkensUtnyttjande_TypByggnadsverk_Korsmark",
           _EG + "BegransningAvMarkensUtnyttjande_TypByggnadsverk_Korsmark_Annan",
           _EG + "BegransningAvMarkensUtnyttjande_TypByggnadsverk_Korsmark_Aldre"), keep=True),
    Topic("mark som får byggas under eller över", r"ringprick|under- ?byggas|byggas under|under med .{0,20}bjälklag|underbyggas|överbyggd|överbyggas med gård",
          (_EG + "BegransningAvMarkensUtnyttjande_ByggnadsverkUnderMark_Ringmark",
           _EG + "BegransningAvMarkensUtnyttjande_ByggnadsverkUnderMark_Ringmark_Annan")),
    Topic("underjordiska ledningar", r"underjordiska .{0,20}ledning|ledningsområde",
          (_EG + "Markreservat_UnderjordiskLedning_Underjordisk", _EG + "Markreservat_UnderjordiskLedning_Annan")),
    Topic("luftledning", r"högspänning|luftledning|starkström", (_EG + "Markreservat_Luftledning_Luftledning",
                                                                _EG + "Markreservat_Luftledning_Annan", _KM + "E2_Annan")),
    Topic("våningshöjd", r"våningshöjd", (_EG + "Utform_AnnanUtform_Aldre", _EG + "Utform_AnnanUtform_Annan")),
    Topic("placering mot gata", r"placera\w* .{0,30}(gata|gatan|byggrättsgräns)|(öppning|port|garage\w*) .{0,40}(meter|\d ?m\b).{0,20}(gata|gräns)|fri yta .{0,30}gata",
          (_EG + "Plac_Byggnadsverk_ByggnadPlac", _EG + "Plac_Byggnadsverk_Aldre", _EG + "Plac_Byggnadsverk_Annan")),
    Topic("skärm mot störning", r"(plank|skärm|mur|vall)\w* .{0,60}(bostad|stör|buller)|(bostad|stör|buller)\w* .{0,60}(plank|skärm|vall)\b", (_EG + "Skydd_AnnatSkyddMotStorning_Aldre",
                                                                                                       _EG + "Skydd_AnnatSkyddMotStorning_Annan")),
    Topic("hållfasthet och schakt", r"\bkpa\b|belastning|totalstabilitet|stabilitet|schaktas av", (_EG + "Utforande_AnnatUtforande_Aldre", _EG + "Utforande_AnnatUtforande_Annan")),
    Topic("annan utformning", r"arkitektonisk|kraga ut|uppföras (endast|enbart) av |föreskrifter om tak", (_EG + "Utform_AnnanUtform_Aldre", _EG + "Utform_Form_Aldre")),
    Topic("byggnadens delar", r"(hälften|del|delar) av (bottenvåning|byggnad)\w* .{0,20}(ska|skall|får) användas", (_EG + "ByggnadersAnvandning_ByggnAnv_DelarEndast",
          _EG + "ByggnadersAnvandning_ByggnAnv_Aldre")),
    Topic("servitut", r"servitut", ("DP_AP_Eg_Fastighetsindel_Servitut_Aldre", _EG + "Fastighetsindel_Servitut_Aldre")),
    Topic("allmän gång- eller gatutrafik över kvartersmark", r"till?gäng?lig\w* för (allmän )?(gång|gatu|kör|väg|cykel)?-?.{0,20}trafik|^(allmän )?cykel- och gångtrafik",
          (_EG + "Markreservat_GC_GC", _EG + "Markreservat_GC_Annan", _EG + "Markreservat_Kortrafik_Kortrafik")),
    Topic("körtrafik över kvartersmark", r"tillgänglig\w* för .{0,30}(kör|gatu|fordons|bil)-? ?trafik",
          (_EG + "Markreservat_Kortrafik_Kortrafik", _EG + "Markreservat_Kortrafik_Annan", _EG + "Markreservat_Kortrafik_Aldre")),
    Topic("gemensam anläggning", r"gemensam(ma|t)? (förbindelse|lek|anordn|anlägg|anlagd|parkering|led)|gemensamhetsanl",
          (_EG + "MarkreservatGemensam_Gemensam_Gemensam", _EG + "MarkreservatGemensam_Gemensam_Annan")),
    Topic("stängsel", r"stängsel|staket|\bhäck\b", (_EG + "StangselUtfart_Stangsel_Stangsel", _EG + "StangselUtfart_Stangsel_SkaFinnas",
                                   _EG + "StangselUtfart_Stangsel_Aldre"),
          "Fyllda cirklar är ofta både stängsel och utfartsförbud: två rader."),
    Topic("utfartsförbud", r"(utfart(?!sväg)|in- och utfart).{0,80}(inte|ej|icke|förbud)|(inte|ej|icke|förbud).{0,60}utfart|utfartsförbud|^(körbar )?utfart\w*$|"
          r"(körbar )?förbindelse mellan .{0,40}gata.{0,60}(inte|ej|icke)", (_EG + "StangselUtfart_Utfart_UtfartForbud", _EG + "StangselUtfart_Utfart_EjUtfart",
                                               _EG + "StangselUtfart_Utfart_Aldre", "DP_AP_Eg_StangselUtfart_Utfart_UtfartForbud")),
    Topic("mark för utfart", r"tillgänglig .{0,40}(ut|in)fart", (_EG + "Markreservat_Kortrafik_Aldre", _EG + "MarkreservatGemensam_Gemensam_Gemensam")),
    Topic("minsta tomtstorlek", r"(givas|ges|tomt\w*|areal\w*)\b(?! .{0,40}avstånd) .{0,60}(mindre|understiga|minsta).{0,30}\d|minsta .{0,12}(tomt|fastighet)|mindre areal än",
          (_EG + "Fastighetsstorlek_Minsta_Minsta", _EG + "Fastighetsstorlek_Minsta_Aldre",
           _EG + "Utnytt_MinstaAreaKvm_Annan")),
    Topic("bebyggd del av tomten", r"(femtedel|fjärdedel|tredjedel\w*|åttonde?del|sjättedel|tiondel|tjugondel|\d ?%|procent|\d/\d).{0,60}(bebygg|areal|"
          r"obebygg|utnyttj)|(bebygg|areal|obebygg|andel).{0,50}(femtedel|fjärdedel|tredjedel|åttonde?del|sjättedel|\d ?%|procent|\d/\d)",
          (_EG + "Utnytt_StorstaAreaProc_ByggnadsAnv", _EG + "Utnytt_StorstaAreaProc_ByggnadsEgen", _EG + "Utnytt_StorstaAreaProc_Annan"),
          "Räkna om bråkdelen till procent: en femtedel är 20. \"Minst två tredjedelar obebyggda\" blir högst en tredjedel bebyggd."),
    Topic("våningsyta i kvadratmeter", r"våningsyta\w*.{0,30}(m2|m²|kvm|kvadrat)|(m2|m²|kvm|kvadrat\w*) .{0,12}våningsyta",
          (_EG + "Utnytt_StorstaAreaKvm_Brutto", _EG + "Utnytt_StorstaAreaKvm_BruttoFastigh", _EG + "Utnytt_StorstaAreaKvm_Aldre")),
    Topic("våningsyta eller exploateringstal", r"våningsyta|exploateringstal|exploateringsgrad(?! i (brutto|byggnads))",
          (_EG + "Utnytt_StorstaAreaKvm_Brutto", _EG + "Utnytt_StorstaAreaProc_BruttoAnv", _EG + "Utnytt_AreaPerByggnad_Annan",
           _EG + "Utnytt_AnnanUtnytt_Aldre", _EG + "Utnytt_StorstaAreaProc_ByggnadsEgen")),
    Topic("största yta per byggnad", r"(komplementbyggnad|huvudbyggnad|uthus|garage)\w* .{0,25}(exploatering|storlek)|(exploatering|storlek|byggnadsarea|byggnadsyta)\w* .{0,25}(komplementbyggnad|huvudbyggnad|uthus|garage)",
          (_EG + "Utnytt_AreaPerByggnad_StorstaByggnadsKvm", _EG + "Utnytt_AreaPerByggnad_Aldre", _EG + "Utnytt_AreaPerByggnad_Annan")),
    Topic("exploateringsgrad", r"(exploaterings|utnyttjande)grad\w* .{0,20}(brutto|byggnads)\w* .{0,20}(per|av) .{0,20}(fastighet|tomt)",
          (_EG + "Utnytt_StorstaAreaProc_ByggnadsEgen", _EG + "Utnytt_StorstaAreaProc_BruttoEgen", _EG + "Utnytt_StorstaAreaProc_ByggnadsAnv",
           _EG + "Utnytt_StorstaAreaProc_BruttoAnv", _EG + "Utnytt_StorstaAreaProc_Aldre"),
          "Skilj på byggnadsarea och bruttoarea. 0,25 är 25 procent."),
    Topic("sammanlagd yta", r"(?!.*uppvärm)(sammanlag\w*|sammantag\w*|per (fastighet|tomt)\b).{0,60}(area|areal|yta)|(area|areal|yta)\b.{0,60}(sammanlag\w*|per (fastighet|tomt)\b)|"
          r"bebyggelse på tomt|tomt\w* .{0,60}får .{0,10}bebyggas med (högst|en yta)",
          (_EG + "Utnytt_StorstaAreaKvm_ByggnadsareaFastigh", _EG + "Utnytt_StorstaAreaKvm_Byggnadsarea", _EG + "Utnytt_StorstaAreaKvm_Aldre",
           _EG + "Utnytt_StorstaAreaKvm_Annan"), "Skilj på byggnadsarea och bruttoarea."),
    Topic("största yta för byggnader", r"(uppta|yta|areal|byggnadsarea).{0,80}(större|högst|av).{0,50}\d|(större|högsta?) .{0,30}(yta|areal|byggnadsarea)|"
          r"byggnadsyta",
          (_EG + "Utnytt_AreaPerByggnad_StorstaByggnadsKvm", _EG + "Utnytt_StorstaAreaKvm_ByggnadsareaFastigh",
           _EG + "Utnytt_StorstaAreaKvm_Byggnadsarea", _EG + "Utnytt_AreaPerByggnad_Annan", _EG + "Utnytt_StorstaAreaKvm_Annan"),
          "Gäller ytan en typ av byggnad (huvudbyggnad, uthus): posten per typ av byggnad. Gäller den allt på tomten: posten per fastighet. En rad för "
          "varje siffra."),
    Topic("antal byggnader", r"(endast|högst|blott) (en|ett|två|1|2) (fristående )?(huvudbyggn|uthus)|en huvudbyggnad|endast uppföras huvudbyggn|"
          r"antal huvudbyggn|flera (tomt|fastighet)|högst .{0,12}(fastigheter|tomter)",
          (_EG + "Utnytt_AnnanUtnytt_Annan", _EG + "Utnytt_AnnanUtnytt_Aldre")),
    Topic("antal lägenheter", r"(?<!o)lägenhet(?!sdaghem)|komplementbostad", (_EG + "LghFordelningOchStorlek_LghFordelning_Annan",
                                                          _EG + "LghFordelningOchStorlek_LghFordelning_Aldre",
                                                          _EG + "LghFordelningOchStorlek_LghFordelning_Fordelning",
                                                          _EG + "ByggnadersAnvandning_Lagenhetsutform_Aldre",
                                                          _EG + "Utnytt_AnnanUtnytt_Annan")),
    Topic("antal kök", r"(ett|två|flera) kök", (_EG + "ByggnadersAnvandning_ByggnAnv_Annan", _EG + "LghFordelningOchStorlek_LghFordelning_Annan")),
    Topic("bostad i uthus", r"(uthus|gårds?byggnad|garage).{0,60}(bostad|bostäder|boningsrum|sommarrum|gästrum)|(sommarrum|gästrum).{0,40}(uthus|gårdsb)",
          (_EG + "ByggnadersAnvandning_ByggnAnv_Annan", _EG + "ByggnadersAnvandning_ByggnAnv_EjAnvandning",
           _EG + "ByggnadersAnvandning_ByggnAnv_Aldre")),
    Topic("inredning av vind", r"\bvind(en|s\w*)?\b(?!skydd)", (_EG + "ByggnadersAnvandning_ByggnAnv_Annan",
                                                       _EG + "ByggnadersAnvandning_ByggnAnv_EjAnvandning",
                                                       _EG + "ByggnadersAnvandning_ByggnAnv_DelarEndast",
                                                       _EG + "ByggnadersAnvandning_ByggnAnv_Aldre"), keep=True),
    Topic("källare och sluttningsvåning", r"källar|sou?t{1,2}er+[aä]ng|sluttningsv", (_EG + "Utforande_Grundlagg_Annan", _EG + "Utforande_Grundlagg_EjKallare",
                                                                 _EG + "Utforande_Grundlagg_Grundlagg", _EG + "Utform_AnnanUtform_Annan",
                                                                 _EG + "Utform_AnnanUtform_Aldre")),
    Topic("antal våningar", r"antal(et)? våning|(högst|en|ett) våning|våningsantal(?! (får )?(vind|suter|källare))|\b(en|två|tre|fyra|flera?|\d) (och (en|två|tre|fyra) )?våning",
          (_EG + "Hojd_HogstaHojd_HogstaVan_Aldre", _EG + "Hojd_HogstaHojd_Aldre", _EG + "Hojd_ExaktHojd_ExaktVan_Aldre"), "Romersk siffra på kartan: en rad för varje olika siffra."),
    Topic("byggnadshöjd", r"byggnadshöjd|(större|mindre|högst\w*|medel\w*) .{0,20}höjd|höjd (av|i meter|än)|höjd.{0,20}taknock|siffra i romb|husets höjd",
          (_EG + "Hojd_HogstaHojd_Annan", _EG + "Hojd_HogstaHojd_Aldre"),
          "Byggnadshöjd finns inte bland dagens poster. Skriv \"Högsta byggnadshöjd är … meter\" som värde och gör aldrig om den till nock- eller "
          "totalhöjd. Huvudbyggnad och uthus, eller I och II, har ofta olika höjd: en rad för varje."),
    Topic("taklutning med två mått", r"(mellan|intervall).{0,20}(tak|lutning|grader)|(tak\w*lutning|takvinkel|lutning)\w* .{0,20}(mellan|intervall)|(minsta|största) ?(/|,|och|resp\w*)? ?(minsta|största) .{0,12}(tak|lutning)|intervall .{0,12}tak|lutning (av |på )?mellan",
          (_EG + "Takvinkel_Minsta_Minsta", _EG + "Takvinkel_Storsta_Storsta", _EG + "Takvinkel_Exakt_Aldre", _EG + "Takvinkel_Exakt_Exakt",
           _EG + "Takvinkel_Exakt_Annan"), "Ett spann, till exempel mellan 27 och 38 grader, blir två rader: en med minsta och en med största taklutning. Ta båda de två första."),
    Topic("bestämd taklutning", r"lutning .{0,40}motsvara|(takvinkel|taklutning) \d+ ?(grader|°)|(takvinkel|taklutning) \(?\d+[ -–]+\d+|tillåten .{0,12}(tak|lutning)|tak\w* ska(ll)? .{0,20}lutning (av|på) \d",
          (_EG + "Takvinkel_Exakt_Exakt", _EG + "Takvinkel_Exakt_Byggnad", _EG + "Takvinkel_Exakt_Aldre", _EG + "Takvinkel_Exakt_Annan"),
          "Står det högst eller minst är det i stället största eller minsta."),
    Topic("minsta taklutning", r"(minst|minsta) .{0,25}(lutning|takvinkel)|(lutning|takvinkel)\w* .{0,25}(minst|inte understi|ej understi|icke understi)",
          (_EG + "Takvinkel_Minsta_Minsta", _EG + "Takvinkel_Minsta_Byggnad", _EG + "Takvinkel_Minsta_Annan", _EG + "Takvinkel_Minsta_Aldre")),
    Topic("taklutning", r"brantare tak|\btak\w* .{0,40}lutning|taklutning|takvinkel|triangel",
          (_EG + "Takvinkel_Storsta_Storsta", _EG + "Takvinkel_Storsta_Byggnad", _EG + "Takvinkel_Storsta_Annan",
           _EG + "Takvinkel_Minsta_Minsta", _EG + "Takvinkel_Exakt_Exakt", _EG + "Takvinkel_Exakt_Annan", _EG + "Takvinkel_Exakt_Aldre")),
    Topic("avstånd och läge", r"parallell\w* med|orienteras|längs (med )?linje|närmare .{0,20}gräns|avstånd|meter från|§ (i )?(den äldre )?(byggnadsstadg|bs)|byggnads läge|byggnaders placering|fönster (mot|får|i)|"
          r"förgård|minst .{0,20} från",
          (_EG + "Plac_Byggnadsverk_Fastgrans", _EG + "Plac_Byggnadsverk_ByggnadPlac", _EG + "Plac_Byggnadsverk_ByggnadsverkPlac",
           _EG + "Plac_Byggnadsverk_Annan", _EG + "Plac_AnnanPlac_Annan",
           _EG + "Plac_Byggnadsverk_Aldre")),
    Topic("byggnad i tomtgräns", r"(i|vid) .{0,20}gräns(en)? mot grann|i .{0,20}gemensam tomtgräns",
          (_EG + "Plac_Byggnadsverk_ByggnadPlac", _EG + "Plac_AnnanPlac_Annan", _EG + "Plac_Byggnadsverk_Aldre", _EG + "Plac_AnnanPlac_Aldre")),
    Topic("fristående eller parvis kopplade hus", r"två och två|två med varandra|parhus|öppet byggnadssätt",
          (_EG + "Utform_EnOchTva_Annan", _EG + "Utform_EnOchTva_Parhus")),
    Topic("fristående hus", r"fristående\b(?! (uthus|gårds|garage))|friliggande",
          (_EG + "Utform_EnOchTva_Friliggande", _EG + "Utform_Flerbostad_Friliggande")),
    Topic("sammanbyggda hus", r"radhus|kedjehus|sammanbygg|slutet byggnadssätt",
          (_EG + "Utform_EnOchTva_Radhus", _EG + "Utform_EnOchTva_Kedjehus", _EG + "Utform_AnnanUtform_Annan")),
    Topic("planterat skydd", r"planterat skydd|skyddsområde|skyddsbälte", (_EG + "MarkensAnordOchVeg_Vegetation_Annan",)),
    Topic("brand och byggnadsmaterial", r"brandmur|brandsäker|ytterväggar", (_EG + "Utforande_AnnatUtforande_Annan",)),
    Topic("varsamhet", r"karaktärsdrag|vid (ändring|ombyggnad).{0,40}(beakta|bevara|hänsyn|bibehåll)|varsam", (_EG + "Varsam_Varsam_ByggnadsverkKaraktar",
          _EG + "Varsam_Varsam_ByggnadsverkVarde", _EG + "Varsam_Varsam_Aldre")),
    Topic("hänsyn till äldre bebyggelse", r"(anknyt|anpassa|hänsyn|ansluta)\w* .{0,50}bebyggelse", (_EG + "Utform_AnnanUtform_Aldre", _EG + "Varsam_Varsam_Aldre",
                                                                                                 _EG + "Plac_AnnanPlac_Aldre")),
    Topic("det som ska bevaras", r"förvansk|(yttre|exteriör|byggnad\w*|mur\w*|fasad\w*) .{0,20}bevara", (_EG + "SkyddKultur_Byggnad_Bevaras",
          _EG + "SkyddKultur_Byggnadsdel_Bevaras", _EG + "SkyddKultur_ByggAnlagg_Bevaras", _EG + "SkyddKultur_Tomt_Bevaras", _EG + "SkyddKultur_Byggnad_Aldre"),
          "Välj efter vad som ska bevaras. Träd och alléer: vegetation."),
    Topic("radon och grundläggning", r"radon|grundlägg", (_EG + "Utforande_Grundlagg_Grundlagg", _EG + "Utforande_Grundlagg_Aldre", _EG + "Utforande_Grundlagg_Annan")),
    Topic("markens nivå får inte ändras", r"mark\w* .{0,20}(nivå|höjd|höjdläge) .{0,20}(inte|ej|icke) .{0,10}(ändra|förändra|höja|sänka)|(schaktning|utfyllnad|fyllning) .{0,30}(inte|ej|icke)",
          (_EG + "MarkensAnordOchVeg_Markforhallanden_MarkhojdEjAndras", _EG + "MarkensAnordOchVeg_Markforhallanden_Aldre")),
    Topic("anpassning till marken", r"anpassa\w* .{0,30}(mark|terräng)", (_EG + "Plac_Byggnadsverk_Aldre", _EG + "MarkensAnordOchVeg_Markforhallanden_Aldre")),
    Topic("takets material", r"\btak\w* .{0,40}(tegel|pannor|plåt|papp|skiffer)|takpannor|lertegel", (_EG + "Utform_Form_Tak", _EG + "Varsam_Varsam_Takmaterial",
                                                                                                  _EG + "Utform_Form_Aldre")),
    Topic("sammanbyggda flerbostadshus", r"(?=.*sammanbygg)(?=.*(\btre\b|\bfyra\b|\biii\b|\biv\b|flerbostad))(?!.*(radhus|kedjehus))", (_EG + "Utform_Flerbostad_Aldre",
                                                                                                                       _EG + "Utform_Flerbostad_Annan")),
    Topic("kulturhistoriskt värde", r"kulturhistorisk|kulturreservat", (_EG + "SkyddKultur_Bebyggelseomr_Annan", _EG + "Varsam_Varsam_Annan")),
    Topic("annan markhöjd", r"(annan|övrig) markhöjd|markens höjd|marknivå",
          (_EG + "MarkensAnordOchVeg_Markforhallanden_MarkhojdNollplan", _EG + "MarkensAnordOchVeg_Markforhallanden_MarkhojdNollplan_Aldre",
           "DP_AP_Eg_UtformAP_Mark_Plushojd")),
    Topic("gatans eller markens höjd", r"plushöjd|höjd över nollplan|vägbanehöjd|gatuhöjd|väghöjd|markhöjd|höjdsystem|\bi shl\b",
          (_EG.replace("KM", "AP") + "UtformAP_Mark_Plushojd", "DP_AP_Eg_UtformAP_Mark_Annan", _EG + "MarkensAnordOchVeg_Markforhallanden_MarkhojdNollplan"),
          "En rad för varje olika siffra. Understruken eller gällande höjd ska behållas, höjd inom parentes utgår."),
    Topic("enskilt huvudmannaskap", r"huvudmann\w* .{0,80}enskilt|enskilt huvudmannaskap|(inte|ej|icke) (är )?huvudman",
          ("DP_AP_Eg_Huvudman_EnskiltHuvudm_Enskilt",)),
    Topic("bostäder", r"^(\w+ )?boningshus|bostads?-?( ?ändamål|,| ?och|-)|bostäder", (_KM + "B2", _KM + "B2_Annan")),
    Topic("handel", r"handel(?!strädg)|affärs", (_KM + "H2", _KM + "H2_Aldre")),
    Topic("småindustri och hantverk", r"småindustri|hantverk", (_KM + "Z2_Annan", _KM + "Z2_Aldre", _KM + "Z2", _KM + "J2_Annan")),
    Topic("industri", r"(?<!små)industri", (_KM + "J2", _KM + "J2_Annan", _KM + "Z2_Annan")),
    Topic("allmänt ändamål", r"allmänt? (ändamål|område)|allmänna (byggnader|ändamål)", (_KM + "Y2_Annan", _KM + "Y2_Aldre")),
    Topic("samlingslokaler", r"samling|föreningslokal|\bcentrum", (_KM + "C2", _KM + "C2_Annan")),
    Topic("garage och parkering", r"garageändamål|användas (endast |enbart )?för garage|(område|mark|tomt) för (garage|bilparkering)|bilparkering|parkeringsändamål|fordonsparkering|^parkering",
          (_KM + "P2", _KM + "P2_Annan", "DP_AP_Eg_UtformAP_Fordon_Parkering")),
    Topic("trafikområde", r"^(väg)?trafik(område|ändamål)?\b|trafikändamål|trafikområde", (_KM + "T2", _KM + "T2_Aldre", "DP_AP_Vag")),
    Topic("järnväg", r"järnväg", (_KM + "T2_Jarnvag", _KM + "T2_Annan")),
    Topic("flygtrafik", r"luftfart|flygfält|flygplats|flygtrafik", (_KM + "F2", _KM + "F2_Aldre")),
    Topic("olja och cisterner", r"\bolj(a|or|e\w+)\b|cistern", (_KM + "J2", _KM + "J2_Aldre")),
    Topic("tillfällig vistelse", r"korttidsboende|fritidsområde|fritidsby|stugby|camping", (_KM + "O2", _KM + "O2_Aldre", _KM + "N2_Friluftsomrade")),
    Topic("friluftsområde", r"friluftsområde|friluftsändamål", (_KM + "N2_Friluftsomrade", _KM + "N2_Aldre")),
    Topic("största mått", r"diameter|(största|högsta?) (längd|bredd)", (_EG + "Utnytt_AnnanUtnytt_Aldre", _EG + "Utnytt_AnnanUtnytt_Annan")),
    Topic("idrott och fritid", r"idrott|fritidsändamål|rekreation", (_KM + "R2_Idrott", _KM + "R2_Annan", _KM + "N2_Annan")),
    Topic("transformator", r"transformator", (_KM + "E2_Transformator", _KM + "E2")),
    Topic("hamn", r"\bhamn|småbåt|båthus|båtupplägg", (_KM + "V2", _KM + "V2_Smabat", _KM + "V2_Annan", "DP_VO_W2_Smabatshamn", "DP_VO_W2_Hamn"),
          "Börjar beteckningen med W gäller det vattenområde."),
    Topic("skola och förskola", r"skol(or\b|verk|änd|tomt|område|hus|byggnad)|(?<!som )(?<!byggnader )(?<!byggnad )\bskola\b(?! (\w+ )?(\w+as|\w+s|vara|äga|gälla|hållas|ha)\b)|\w{3,}skola\b|barndag|barnstuga|(?<!lägenhets)daghem|lekskola", (_KM + "S2", _KM + "S2_Forskola", _KM + "S2_Annan")),
    Topic("hotell", r"hotell|pensionat", (_KM + "O2_Hotell", _KM + "O2")),
    Topic("kontor", r"kontor", (_KM + "K2",)),
    Topic("upplag", r"upplags?(ändamål|område|plats)", (_KM + "J2_Upplag", _KM + "J2_Lager")),
    Topic("begravningsplats", r"begravning|kyrkogård|gravplats", (_KM + "M2",)),
    Topic("vattenområde", r"vattenområde|^(öppet )?vatten$", ("DP_VO_W2", "DP_VO_W2_Annan")),
    Topic("gata", r"\bgata|^gatu?mark|(tillfarts|huvud)gata|lokaltrafik|gatutrafik|allmän trafik", ("DP_AP_Gata", "DP_AP_Gata_Lokal", "DP_AP_Gata_Huvud", "DP_AP_Gata_Aldre")),
    Topic("torg", r"\btorg", ("DP_AP_Torg",)),
    Topic("väg", r"vägmark|allmän plats,? väg|^väg(?!trafik)|(huvud|riks|tillfarts)väg", ("DP_AP_Vag", "DP_AP_Vag_Aldre", "DP_AP_Gata")),
    Topic("gång- och cykelväg", r"gång(väg|bana|-? ?(och|,) ?cykel)", ("DP_AP_GC", "DP_AP_GC_Gang", "DP_AP_GC_CykelMoped", "DP_AP_Eg_UtformAP_GC_GCVag",
                                                                             "DP_AP_Eg_UtformAP_GC_Gang")),
    Topic("naturmark", r"(?<!mot )natur(område|park|mark)|grönområde", ("DP_AP_Natur", "DP_AP_Natur_Annan", _KM + "N2_Annan")),
    Topic("friluftsbad", r"friluftsbad|badplats|badändamål", (_KM + "N2_Bad", _KM + "N2_Friluftsomrade")),
    Topic("bensin och bilservice", r"bensin|bilservice|drivmedel", (_KM + "G2", _KM + "G2_Annan")),
    Topic("takets form", r"taks? .{0,20}(form|utformning)", (_EG + "Utform_Form_Aldre", _EG + "Utform_Form_Annan", _EG + "Utform_AnnanUtform_Aldre")),
    Topic("byggnad som kräver avlopp", r"avlopps(ledning|nät|system)", (_EG + "Fastighetsindel_Annan_Aldre",
                                                                       _EG + "VillkorLov_Avloppsanl_Aldre",
                                                                       "DP_AP_Eg_Fastighetsindel_Annan_Aldre", "DP_VO_Eg_Fastighetsindel_Annan_Aldre")),
    Topic("upphävt strandskydd", r"strandskydd|strandområde", tuple(f"DP_{form}_Eg_Strandskydd_Strandskydd_Strandskydd"
                                                                  for form in ("KM", "AP", "VO"))),
    Topic("genomförandetid", r"genomförandetid", ("DP_AP_Eg_Genomforande_Genomforande_Aldre", _EG + "Genomforande_Genomforande_Aldre",
                                                  "DP_VO_Eg_Genomforande_Genomforande_Aldre"),
          "Lämna tiden i genomforandetid i stället för en egen rad. Gäller olika tider i olika delar: en rad för varje."),
    Topic("tomtindelning eller fastighetsplan", r"(tomtindelning|fastighetsplan)", (_EG + "Fastighetsindel_IndelningFastigh_Aldre",
                                                                               _EG + "Fastighetsindel_IndelningFastigh_IndelningFastigh")),
    Topic("antal fastigheter", r"(högst|mer|mera|fler|flera) än en (fastighet|tomt)|(delas|indelas) i (fler|flera|högst)|endast en (fastighet|tomt)\b|högst .{0,8} fastighet",
          (_EG + "Fastighetsstorlek_Ingen_Aldre", _EG + "Fastighetsindel_IndelningFastigh_Aldre", _EG + "Utnytt_AnnanUtnytt_Aldre")),
    Topic("byggnadsstadgan gäller", r"byggnadsstadga\w* .{0,30}(gäll|tilläm)", (_EG + "Fastighetsindel_Annan_Aldre",)),
    Topic("teknisk anläggning", r"pumpstation|reningsverk|återvinnings|vattenverk|värmecentral|teknisk\w* anläggning", (_KM + "E2", _KM + "E2_Annan")),
    Topic("inte till bostad", r"(inte|ej|icke) (får )?(inredas|användas) .{0,20}bosta", (_EG + "ByggnadersAnvandning_ByggnAnv_Annan",
                                                                                      _EG + "ByggnadersAnvandning_ByggnAnv_EjAnvandning")),
    Topic("vård", r"\bvård\b|vårdändamål|sjukhus|vårdcentral", (_KM + "D2", _KM + "D2_Annan")),
    Topic("gågata och gångtrafik", r"gågata|gårdsgata|^gångtrafik", ("DP_AP_Gata_Ga", "DP_AP_GC_Gang", "DP_AP_Gata_Annan")),
    Topic("busshållplats", r"hållplats", ("DP_AP_Eg_UtformAP_Fordon_Hallplats",)),
    Topic("gångtunnel", r"gång-? ?(och cykel)?tunnel", ("DP_AP_Eg_UtformAP_GC_GCTunnel",)),
    Topic("lekplats", r"lekplats", ("DP_AP_Eg_UtformAP_LekAktivitet_Lek", _EG + "MarkensAnordOchVeg_AnnanMark_Aldre"),
          "Den första gäller på allmän plats, den andra på kvartersmark."),
    Topic("brygga", r"brygg(a|or)\b", ("DP_VO_W2_Bryggor",)),
    Topic("dagvattendamm", r"dagvattendamm|damm för dagvatten", ("DP_AP_Eg_UtformAP_Dagv_Damm",)),
    Topic("lägsta antal våningar", r"lägst\w* .{0,15}våning|minst .{0,8}våning", (_EG + "Hojd_LagstaHojd_LagstaVan_Aldre",)),
    Topic("kommunalt huvudmannaskap", r"(kommunen|kommun|stad) är huvudman|kommunalt huvudmannaskap|huvudmannaskap\w* .{0,40}kommunalt",
          ("DP_AP_Eg_Huvudman_Ingen_Aldre",)),
    Topic("lokalgata", r"lokal(gata|nät)|^lokal ?trafik", ("DP_AP_Gata_Lokal", "DP_AP_Gata", "DP_AP_Vag_Aldre")),
    Topic("huvudgata", r"trafik mellan områden|huvudgata", ("DP_AP_Gata_Huvud", "DP_AP_Gata", "DP_AP_Gata_Aldre")),
    Topic("industrigata", r"industri(trafik|gata)", ("DP_AP_Gata_Industri",)),
    Topic("genomfart", r"genomfart|länsväg|infart(strafik|sväg)", ("DP_AP_Vag_Genomfart", "DP_AP_Vag_Infart")),
    Topic("nockhöjd", r"nockhöjd", (_EG + "Hojd_HogstaHojd_Nockhojd", _EG + "Hojd_HogstaHojd_NockhojdNollplan",
                                    _EG + "Hojd_HogstaHojd_ByggnadsverkNockhojd")),
    Topic("totalhöjd", r"totalhöjd", (_EG + "Hojd_HogstaHojd_Totalhojd", _EG + "Hojd_HogstaHojd_TotalhojdNollplan",
                                      _EG + "Hojd_HogstaHojd_ByggnadsverkTotalhojd")),
    Topic("andel av fastighetens area", r"(byggnadsarea|byggnadsyta|bruttoarea|exploatering|utnyttjande)\w* .{0,40}(procent|%|av (fastighet|tomt))",
          (_EG + "Utnytt_StorstaAreaProc_ByggnadsEgen", _EG + "Utnytt_StorstaAreaProc_ByggnadsAnv", _EG + "Utnytt_StorstaAreaProc_BruttoEgen",
           _EG + "Utnytt_StorstaAreaProc_Annan"),
          "Skilj på byggnadsarea och bruttoarea, och på procent och kvadratmeter: det står i planen vilket som gäller."),
    Topic("bruttoarea", r"bruttoarea|bruksarea", (_EG + "Utnytt_StorstaAreaKvm_Brutto", _EG + "Utnytt_StorstaAreaKvm_Aldre",
                                                  _EG + "Utnytt_StorstaAreaKvm_Annan")),
    Topic("mark för komplementbyggnad", r"(endast|annan byggnad än) .{0,30}(komplementbyggn|skärmtak|förråd|carport)|än komplementbyggn",
          (_EG + "BegransningAvMarkensUtnyttjande_TypByggnadsverk_Korsmark", _EG + "BegransningAvMarkensUtnyttjande_TypByggnadsverk_Korsmark_Annan",
           _EG + "BegransningAvMarkensUtnyttjande_TypByggnadsverk_Annan")),
    Topic("allmän parkering", r"allmän parkering|^p-?plats", ("DP_AP_Parkering", "DP_AP_Parkering_Bil", "DP_AP_Parkering_Aldre")),
    Topic("parkering", r"parkering(?!sändamål)", (_EG + "MarkensAnordOchVeg_ParkeringLastning_Parkering", _KM + "P2",
                                                 _EG + "MarkensAnordOchVeg_ParkeringLastning_EjParkering", "DP_AP_Parkering")),
    Topic("angöring", r"angöring", (_EG + "MarkensAnordOchVeg_AnnanMark_Aldre", _EG + "MarkensAnordOchVeg_ParkeringLastning_Aldre",
                                    _EG + "MarkensAnordOchVeg_AnnanMark_Annan")),
    Topic("enligt illustration", r"enlighet med .{0,20}illustration|enligt illustration", (_EG + "Plac_Byggnadsverk_Aldre", _EG + "Utform_AnnanUtform_Aldre")),
    Topic("bara i en del av byggnaden", r"i (botten|markplan|gatuplan|källar|entré)\w*", (_EG + "ByggnadersAnvandning_ByggnAnv_DelAnvandningEndast",
          _EG + "ByggnadersAnvandning_ByggnAnv_DelarEndast", _EG + "ByggnadersAnvandning_ByggnAnv_Aldre"),
          "Användningen blir en egen rad, och begränsningen till en del av byggnaden en till."),
    Topic("undantag och eftergift", r"eftergift|undantag från .{0,40}(får|må|kan) medges|(får|må) medges undantag", (_EG + "Utform_AnnanUtform_Aldre",
          _EG + "Plac_AnnanPlac_Aldre", _EG + "Utnytt_AnnanUtnytt_Aldre"), "Välj rubriken efter vad undantaget gäller."),
    Topic("träd och växtlighet", r"träd(en)?\b|\ballé|\bträd|skyddsplantering|planter(as|ad)|planteringar? (ska|skall|bör)|vegetation|buskar|skogen", (_EG + "MarkensAnordOchVeg_Vegetation_Annan",
          _EG + "MarkensAnordOchVeg_Vegetation_Aldre", "DP_AP_Eg_UtformAP_Veg_Aldre"),
          "På allmän plats finns egna bestämmelser om träd och plantering."),
    Topic("genomsläpplig mark", r"hårdgör|genomsläpplig", (_EG + "MarkensAnordOchVeg_MarkensGenomslapp_Genomslapp", _EG + "MarkensAnordOchVeg_MarkensGenomslapp_Proc",
                                                       _EG + "MarkensAnordOchVeg_MarkensGenomslapp_Aldre")),
    Topic("dagvatten och markbeläggning", r"dagvatten|infiltration", (_EG + "MarkensAnordOchVeg_AnnanMark_Annan",
                                                 _EG + "MarkensAnordOchVeg_AnnanMark_Aldre",
          )),
    Topic("buller", r"buller|ljudnivå|\bdba?\b", (_EG + "Skydd_Buller_Annan", _EG + "Skydd_AnnatSkyddMotStorning_Annan")),
    Topic("störande verksamhet", r"stör(ande|ning)", (_EG + "Skydd_AnnatSkyddMotStorning_Annan",)),
    Topic("skydd mot olyckor", r"obrännbar|friskluft|ventilation|nödstopp", (_EG + "Skydd_Olyckor_Annan", _EG + "Skydd_Olyckor_Aldre")),
    Topic("villkor för lov", r"lov (får|ska|skall|kan) (inte|ej|icke) (ges|lämnas|beviljas|medges)|lov .{0,60}(förrän|innan|först när)",
          tuple(f"{_EG}VillkorLov_{what}_{kind}" for kind in ("Bygglov", "Aldre") for what in
                ("Avloppsanl", "Vattenanl", "Trafikanl", "Markfororening", "Buller", "SkyddSakerhet", "Rivning")),
          "Välj efter vad som ska vara klart innan lov ges."),
    Topic("utökad lovplikt", r"bygglov (krävs|erfordras|fordras) (även |också )?(för|vid|till)", (_EG + "UtokadLovplikt_UtokadeKrav_Bygglov", _EG + "AndradLovplikt_Bygglov_Aldre")),
    Topic("lovplikt för mark", r"marklov (krävs|erfordras|fordras)|(krävs|kräver|fordrar) .{0,20}marklov", (_EG + "AndradLovplikt_Marklov_Aldre", "DP_AP_Eg_AndradLovplikt_Marklov_Aldre")),
    Topic("ändrad lovplikt", r"\b(bygg|mark|rivnings)lov", (_EG + "AndradLovplikt_Bygglov_Aldre", _EG + "AndradLovplikt_Marklov_Aldre",
                                                           "DP_AP_Eg_AndradLovplikt_Marklov_Aldre")),
    Topic("rivningsförbud", r"får (inte|ej) rivas|rivningsförbud", (_EG + "Rivningsforbud_Rivningsforbud_Byggnad", _EG + "SkyddKultur_Byggnad_Annan")),
    Topic("balkong", r"balkong", (_EG + "Utform_Form_Balkong", _EG + "Utform_Form_Annan")),
    Topic("fasad och utformning", r"fasad|byggnadskropp|indragen|\btak\w* (får|ska|skall) (inte |ej |icke )?(vara|utföras|ha) .{0,20}(svart|röd|grå|kulör|färg|tegel|matt)", (_EG + "Utform_AnnanUtform_Annan", _EG + "Utform_Form_Annan",
                                                                    _EG + "Utforande_Fasader_Annan", _EG + "Utform_AnnanUtform_Aldre")),
    Topic("park", r"\bpark(område)?\b|plantering(?! (ska|skall|bör)|ar)|parkmark|grönområde", ("DP_AP_Park", "DP_AP_Park_Annan", "DP_AP_Natur", "DP_AP_Park_Aldre")),
)
_PATTERNS = tuple((topic, re.compile(topic.pattern)) for topic in TOPICS)
# Det som nästan alltid finns i en plan från före 1988, med ämnenas namn
USUAL = ("mark som inte får bebyggas", "antal våningar", "byggnadshöjd", "inredning av vind", "bebyggd del av tomten", "största yta för byggnader",
         "antal byggnader", "antal lägenheter", "bostad i uthus", "underjordiska ledningar", "taklutning", "gatans eller markens höjd", "utfartsförbud")
SENTENCE = 4  # så många ord är en formulering ur en plan, inte ett sökord


def era(year: int) -> Era:
    return next(e for e in ERAS if e.first <= year <= e.last)


_COVERS = (("största yta per byggnad", "största yta för byggnader", r"$^"), ("största yta per byggnad", "sammanlagd yta", r"$^"),
           ("våningsyta i kvadratmeter", "våningsyta eller exploateringstal", r"$^"), ("våningshöjd", "antal våningar", r"$^"),
           ("våningsyta i kvadratmeter", "största yta för byggnader", r"$^"),
           ("placering mot gata", "gata", r"$^"), ("placering mot gata", "avstånd och läge", r"$^"), ("skärm mot störning", "parkering", r"$^"),
           ("skärm mot störning", "byggnadshöjd", r"$^"), ("annan utformning", "taklutning", r"\d"), ("garage och parkering", "parkering", r"^parkering"),
           ("byggnadens delar", "samlingslokaler", r"$^"), ("träd och växtlighet", "parkering", r"$^"), ("lovplikt för mark", "utökad lovplikt", r"bygglov"),
           ("bestämd taklutning", "taklutning", r"högst|största"), ("taklutning med två mått", "bestämd taklutning", r"$^"), ("mark för utfart", "utfartsförbud", r"förbud"), ("utfartsförbud", "gata", r"$^"), ("allmän parkering", "parkering", r"$^"),
           ("allmän parkering", "garage och parkering", r"$^"), ("exploateringsgrad", "sammanlagd yta", r"$^"), ("exploateringsgrad", "bruttoarea", r"$^"),
           ("exploateringsgrad", "andel av fastighetens area", r"$^"), ("exploateringsgrad", "bebyggd del av tomten", r"$^"),
           ("exploateringsgrad", "största yta för byggnader", r"$^"),
           ("utökad lovplikt", "ändrad lovplikt", r"$^"), ("utökad lovplikt", "bruttoarea", r"$^"), ("lovplikt för mark", "ändrad lovplikt", r"$^"),
           ("varsamhet", "kulturhistoriskt värde", r"$^"), ("markens nivå får inte ändras", "annan markhöjd", r"$^"),
           ("anpassning till marken", "dagvatten och markbeläggning", r"dagvatten"), ("anpassning till marken", "annan markhöjd", r"$^"),
           ("takets material", "fasad och utformning", r"fasad"), ("sammanbyggda flerbostadshus", "sammanbyggda hus", r"$^"),
           ("buller", "avstånd och läge", r"meter från|gräns"), ("stängsel", "naturmark", r"$^"),
           ("taklutning", "antal våningar", r"^(?!.*brantare)"), ("huvudgata", "trafikområde", r"$^"), ("huvudgata", "gata", r"$^"),
           ("fristående eller parvis kopplade hus", "fristående hus", r"$^"), ("fristående eller parvis kopplade hus", "sammanbyggda hus", r"radhus|kedjehus"),
           ("fristående eller parvis kopplade hus", "byggnad i tomtgräns", r"meter|\d"),
           ("tillfällig vistelse", "idrott och fritid", r"idrott"),
           ("småindustri och hantverk", "antal lägenheter", r"kök"), ("småindustri och hantverk", "brand och byggnadsmaterial", r"$^"),
           ("avstånd och läge", "minsta tomtstorlek", r"areal|storlek|m2|m²|kvm|kvadrat"),
           ("taklutning med två mått", "taklutning", r"$^"), ("taklutning med två mått", "minsta taklutning", r"$^"),
           ("sammanlagd yta", "största yta för byggnader", r"huvudbyggn|uthus|gårdsbyggn|garage|komplement"),
           ("sammanlagd yta", "andel av fastighetens area", r"procent|%"), ("sammanlagd yta", "bruttoarea", r"brutto|bruks"),
           ("andel av fastighetens area", "sammanlagd yta", r"m2|m²|kvm|kvadrat"),
           ("annan markhöjd", "gatans eller markens höjd", r"gat|väg"), ("villkor för lov", "ändrad lovplikt", r"$^"),
           ("villkor för lov", "byggnad som kräver avlopp", r"$^"), ("våningsyta eller exploateringstal", "sammanlagd yta", r"byggnads(area|yta)"),
           ("minsta taklutning", "taklutning", r"högst|största|mellan|resp"),
           ("körtrafik över kvartersmark", "allmän gång- eller gatutrafik över kvartersmark", r"gång|cykel"),
           ("nockhöjd", "byggnadshöjd", r"byggnads-?(höjd| och)"), ("totalhöjd", "byggnadshöjd", r"byggnads-?(höjd| och)"),
           ("andel av fastighetens area", "bebyggd del av tomten", r"$^"), ("andel av fastighetens area", "bruttoarea", r"m2|m²|kvm|kvadrat"),
           ("andel av fastighetens area", "största yta för byggnader", r"m2|m²|kvm|kvadrat"),
           ("bruttoarea", "våningsyta eller exploateringstal", r"våningsyta|exploatering"), ("lokalgata", "gata", r"\bgata"),
           ("bruttoarea", "största yta för byggnader", r"byggnads(area|yta)"), ("naturmark", "park", r"\bpark"))


def topics(text: str) -> list[Topic]:
    """De krav som formuleringen verkar innehålla. Flera betyder oftast att den ska delas i flera rader."""
    plain = " ".join(text.lower().split())
    found = [topic for topic, pattern in _PATTERNS if pattern.search(plain)]
    names = {topic.name for topic in found}
    # samma krav, igenkänt på två sätt: det som är mer precist gäller
    covered = {less for more, less, still in _COVERS if more in names and not re.search(still, plain)}
    return [topic for topic in found if topic.name not in covered]


def guide(year: int) -> str:
    """Det AI:n behöver veta för att läsa en plan från det året."""
    e = era(year)
    lines = [e.name, f"Var: {e.where}", f"Tecken på kartan: {e.signs}", f"Så formulerades de: {e.words}", f"Se upp: {e.traps}"]
    if year < 1988:
        lines.append(f"Brukar regleras (kontrollera att inget är missat, men lägg inte till något som inte står i planen): {CHECKLIST}.")
    lines.append("Beteckningar som finns på kartan men inte i teckenförklaringen, eller tvärtom, tyder på att något är missat eller fel "
                 "läst. Ta inte med det som är markerat att utgå, som inte är avsett att fastställas eller som bara är illustration. I en "
                 "ändringsplan gäller både det nya och det som inte har ändrats.")
    lines.append("Det här är vad som var vanligt. Planens egen teckenförklaring och bestämmelser går alltid före.")
    return "\n".join(lines)


_WORDS = {"en": 1, "ett": 1, "två": 2, "tre": 3, "fyra": 4, "fem": 5, "sex": 6, "sju": 7, "åtta": 8, "nio": 9, "tio": 10}
_PARTS = {"hälften": 2, "tredjedel": 3, "fjärdedel": 4, "femtedel": 5, "sjättedel": 6, "åttondel": 8, "tiondel": 10, "tjugondel": 20}
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}


def numbers(text: str) -> set[float]:
    """Alla tal som en formulering kan mena: siffror, räkneord, romerska siffror och bråkdelar i procent (också det som blir kvar)."""
    plain = " ".join(text.lower().split())
    found = {float(n.replace(" ", "").replace(",", ".")) for n in re.findall(r"\d{1,3}(?: \d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?", plain)}
    found |= {float(n.replace(".", "")) for n in re.findall(r"\d{1,3}\.\d{3}\b", plain)}
    words = re.findall(r"\w+", plain)
    for at, word in enumerate(words):
        found |= {float(table[word]) for table in (_WORDS, _ROMAN) if word in table}
        if word.rstrip("v") in _ROMAN or word.rstrip("n") in _ROMAN:
            found.add(float(_ROMAN.get(word.rstrip("v")) or _ROMAN[word.rstrip("n")]))
        part = next((n for name, n in _PARTS.items() if word.startswith(name)), None)
        if part:
            share = 100 * (_WORDS.get(words[at - 1], 1) if at else 1) / part
            found |= {share, 100 - share}
    for over, under in re.findall(r"(\d+)/(\d+)", plain):
        if int(under):
            found |= {100 * int(over) / int(under), 100 - 100 * int(over) / int(under)}
    return found


def figures(values: Iterable[str]) -> list[str]:
    """Siffrorna i värdena, också de som står i en fritext. En upphöjd tvåa i m2 är ingen siffra."""
    return [n for value in values for n in re.findall(r"\d+(?:[.,]\d+)?", re.sub(r"(?<=\d) (?=\d{3}\b)|\bm2\b", "", value))]


def stated(value: str, known: set[float]) -> bool:
    number = float(value.replace(" ", "").replace(",", "."))
    # en bråkdel blir sällan ett helt tal: 33 procent är en tredjedel
    return any(abs(number - other) < (0.51 if other != round(other, 2) and number == int(number) else 0.005) for other in known)


def shares(seen: set[float]) -> set[float]:
    """Andelen i procent som två lästa siffror kan vara: 1 och 5 är en femtedel."""
    return {n for over in seen for under in seen if 0 < over < under <= 20 for n in (100 * over / under, 100 - 100 * over / under)}


def unsupported(text: str, values: Iterable[str]) -> list[str]:
    """Siffror som inte går att hitta i formuleringen: fel lästa, eller hämtade från kartan utan att det syns."""
    known = numbers(text)
    return [value for value in values if not stated(value, known)]


def odd(text: str, values: Iterable[str]) -> str:
    """Varför siffrorna är orimliga för en höjd eller taklutning, eller tomt. Vanligast är ett tappat decimaltecken."""
    names, plain = {t.name for t in topics(text)}, text.lower()
    limits = [(1.5, 30, "byggnadshöjd i meter")] if "byggnadshöjd" in names and "+" not in plain and "nollplan" not in plain else []
    limits += [(0, 70, "taklutning i grader")] if names == {"taklutning"} else []
    for low, high, what in limits:
        strange = [v for v in values if float(v.replace(",", ".")) > high or (what.startswith("bygg") and len(values) == 1
                                                                            and float(v.replace(",", ".")) < low)]
        if strange:
            return f"{', '.join(strange)} är ovanligt för {what}"
    return ""


# -- hur samma formulering har översatts förut -----------------------------------------------------
REGULATED = 2021  # planer från och med det året följer Boverkets föreskrifter, och har inga äldre bestämmelser att tolka
SAME_SIGNS = 2012  # till dess användes prickmark och liknande med den äldre innebörden
PRECEDENTS = Path(__file__).resolve().parent.parent / "data" / "aldre_formuleringar.json"
_SPELLING = ((r"\bå\b", "på"), (r"\b(må|må ej)\b", "får"), (r"\b(icke|ej)\b", "inte"), (r"\bjämväl\b", "även"), (r"\bgivas\b", "ges"),
             (r"\b(vidtagas)\b", "vidtas"), (r"\b(upptaga)\b", "uppta"), (r"\b(uppföras|uppföres|uppförs)\b", "uppförs"), (r"\bhindra\b", "hindrar"),
             (r"\bangiver\b", "anger"), (r"\b(kvadratmeter|kvm|m²|m2)\b", "m2"), (r"\b(fler|flera|mera)\b", "mer"))


_LEAD = re.compile(r"^(?:\[[^\]]{1,20}\]|\([^)]{1,20}\))\s*(?:[-–:]\s*)?(?=\S)")  # "[2019-02-18] ", "(prickmark) – "
_LABEL = re.compile(r"^(?:[A-ZÅÄÖ]{1,8}|[a-zåäö]{1,2})\d{0,2}\s*[-–:]\s+(?=\S)")  # beteckningen före texten: "B - Bostäder"


def normalise(text: str) -> str:
    """Formuleringen utan det som skiljer mellan planer: siffror, beteckningen, områdets bokstav, ålderdomlig stavning och skiljetecken."""
    plain = " ".join(_LABEL.sub("", _LEAD.sub("", text.strip())).lower().split())
    plain = re.sub(r"\bmed [a-zåäö0-9]{1,3}(?: (?:eller|och|jämte) [a-zåäö0-9]{1,3})* (?=beteckna)", "med * ", plain)
    for old, new in _SPELLING:
        plain = re.sub(old, new, plain)
    return " ".join(re.sub(r"[^\w*#]+", " ", re.sub(r"\d+(?:[.,]\d+)?(?!\w)", "#", plain)).split())


@lru_cache(maxsize=1)
def _precedents() -> dict[str, list]:
    return json.loads(PRECEDENTS.read_text(encoding="utf-8"))["formuleringar"]


_FILLER = frozenset("# * endast blott även dock den det de detta denna som på i av till för med och eller samt är får skall ska skola vara varje a "
                    "sådan sådana så att en ett inom område mark betecknat betecknad betecknade".split())


_TURNING = frozenset(("inte", "utan", "undantag", "minst", "minsta", "högst", "största"))  # vänder eller ändrar kravet


def _same_word(one: str, other: str) -> bool:
    """Samma ord med annan böjning eller stavning. Bostadsändamål och kontorsändamål är inte det."""
    shared = next((i for i, (a, b) in enumerate(zip(one, other)) if a != b), min(len(one), len(other)))
    return shared >= max(4, 0.7 * max(len(one), len(other))) or (shared >= 1 and difflib.SequenceMatcher(None, one, other).ratio() >= 0.88)


def _same_meaning(one: str, other: str) -> bool:
    """Om bara böjning, stavning, småord eller ett tillagt ord skiljer. Ett utbytt innehållsord är ett annat krav."""
    left, right = ([w for w in words.split() if w not in _FILLER and w not in _WORDS] for words in (one, other))
    for word in list(left):
        twin = word if word in right else next((w for w in right if w not in left and _same_word(word, w)), None)
        if twin:
            left.remove(word)
            right.remove(twin)
    return not (left and right) and not _TURNING.intersection(left + right)


def closest(text: str, known: Iterable[str]) -> Optional[str]:
    """Den kända formuleringen som är samma, eller så gott som samma: inget ord som ändrar meningen får skilja."""
    key, known = normalise(text), list(known)
    if key in known:
        return key
    near = difflib.get_close_matches(key, known, 8, 0.92) if len(key) > 30 else []
    return next((wording for wording in near if _same_meaning(key, wording)), None)


def precedents(text: str) -> list[tuple[str, int]]:
    """Katalogkoderna som kommuner har valt för formuleringen, och hur många kommuner. Tomt om den inte är känd."""
    found = closest(text, _precedents())
    return [(kod, count) for kod, count in _precedents()[found]] if found else []
