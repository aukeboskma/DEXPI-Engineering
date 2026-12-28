# Skipper P&ID Converter — 0.2.0

Zelfstandige, offline ontwikkelversie van een DXF → procesmodel → DEXPI-inventaris converter. De bibliotheken worden gebruikt via normale Python-imports; de Skipper-runtime is niet aangepast.

**Alle uitvoer is een concept.** Niet geschikt voor automatische PLC-aansturing, veiligheidsvalidatie of definitieve SCADA-generatie. De oorspronkelijke opdracht `convert` exporteert alleen inventaris-XML; de nieuwe opdracht `bridge` exporteert tevens de fysieke topologie uit een al beschikbaar port-level model. Geen van beide exporteert een DEXPI-diagram. Het rapport bevat een schematische weergave van de herkende geometrie, niet de originele CAD-symbolen.

## Nieuw in 0.2: port-level DEXPI-bridge

De opdracht `bridge` benut een bestaande DXF-extractiepipeline die `model.json` (items, ports, conns, instruments) en `schil.json` (poorten, standen, verbindingen) in het ondersteunde schema produceert. De oorspronkelijke pipeline wordt **niet** meegeleverd; instellingen en CAD-bronbestanden blijven bij de gebruiker. De converter bevat geen installatie-specifieke objecten of PLC-data.

```powershell
.\.venv\Scripts\skipper-pid.exe bridge tekening.dxf --model model.json --shell schil.json --geometry geom.json --context procescontext.json --context plc_xfers.json --out bridge-resultaat
```

Alleen de model- en shell-argumenten zijn vereist naast de DXF (bronhash) en uitvoermap; geometry en context zijn optioneel. Gebruik bestanden uit dezelfde gevalideerde revisie. De opdracht controleert model/shell-IDs en verbindingen, maar bewijst niet dat de DXF bij de JSON hoort. Hash de volledige bronset bij productiegebruik.

Uitvoer:
- `draft-topology.xml`: DEXPI 2.0.1. Fysieke verbindingen als Pipe met expliciete node-referenties; een apart segment per bronverbinding, niet gegroepeerd naar echte lijnnummers. Apparaten krijgen nozzles, inline componenten piping nodes, expliciete junctions een PipeTee of generieke PipeFitting. Geen aannames over interne doorstroom en geen flowDirection-indicatie op basis van willekeurige from/to.
- `process-context.json`: ongewijzigd model/schil en meegeleverde context, waaronder eventuele PLC-fases, symbolische transfers, klepstanden, kanalen en tekeningenkoppelingen. Niet-gevalideerde signaal- en procesrelaties blijven hier.
- `translation-ledger.json`: bron-ID naar XML-ID, fysieke poorten en pijpleidingen, vertaalbeperkingen en DEXPI-validatieresultaat. Ontbrekende of onzekere eindpunten worden niet verzonnen.
- `review.html` indien geometry gegeven: interactieve offline CAD-overlay, mediumfilter, object/leidingdetails en limieten van de vertaling.

De bridge weigert verplichte DEXPI-regelfouten, loaderfouten, dubbele genormaliseerde tags, ontbrekende XML-objecten, poorten of verbindingen en niet-overeenkomende endpoints na een strikte roundtrip. Aanbevelingen zoals dubbele aansluiting aan één port blijven expliciet in de ledger. Exitcode 2 kan dus een bruikbaar **concept** met waarschuwingen betekenen. Bij niet-eenduidig vertaalbare connectorrichting blijft de originele connector uitsluitend in de context; de pipe heeft een open XML-einde. Signaallijnen zijn context-only. Generieke DEXPI-klassen worden gebruikt wanneer een preciezere classificatie niet verantwoord is.

De oorspronkelijke simpele DXF-regelconverter is eveneens beschikbaar. De onderstaande voorbeeldtekening test die eerste opdracht.

## Installatie — Windows 11 / PowerShell

Installeer Python 3.12 of nieuwer, pak de ZIP uit en open PowerShell in de uitgepakte map.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[dexpi]"
.\.venv\Scripts\skipper-pid.exe --help
```

Gebruik van `python.exe` uit de virtuele omgeving vereist geen aanpassing aan het PowerShell execution beleid. Alleen voor DXF/JSON/HTML is `pip install .` voldoende. Internet is nodig voor installatie, niet voor normale conversie.

Linux:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install '.[dexpi]'
.venv/bin/skipper-pid --help
```

## Stap 1 — Probeer de fictieve voorbeeldtekening

```powershell
.\.venv\Scripts\skipper-pid.exe inspect examples\demo.dxf
.\.venv\Scripts\skipper-pid.exe convert examples\demo.dxf --rules examples\rules.json --out demo-resultaat --dexpi-inventory
Start-Process demo-resultaat\review.html
```

Verwacht: 5 objecten (tank, pomp, een klep, warmtewisselaar en instrument), 5 leidingen, 7 aansluitkandidaten en 3 open einden. Een kruisende utility-leiding wordt niet aangesloten. In `examples/result` staat de vooraf gegenereerde uitvoer. Kies bij herhaalde conversie steeds een nieuwe uitvoermap.

## Stap 2 — Inspecteer een eigen DXF

```powershell
.\.venv\Scripts\skipper-pid.exe inspect "C:\Tekeningen\PID01.dxf"
Copy-Item examples\rules.json mijn-regels.json
notepad mijn-regels.json
```

Inspect geeft bloknamen, aantallen, beschikbare attributen, layers, eenheden en auditresultaat. Alleen modelspace wordt verwerkt. De voorbeeldregels zijn fictief; pas ze aan op de echte CAD-standaard.

## Stap 3 — Stel herkenningsregels in

Voorbeeld:

```json
{
  "snap_tolerance": 0.1,
  "pipe_layers": {"PRODUCT": "product", "CIP": "cleaning"},
  "ignore_layers": ["TITLEBLOCK"],
  "tag_attributes": ["TAG", "TAGNAME"],
  "blocks": {
    "PUMP_SYMBOL": {
      "class": "CentrifugalPump",
      "ports": {"in": [-5, 0], "out": [5, 0]}
    }
  }
}
```

- `snap_tolerance`: maximale afstand in **DXF-tekeneenheden**, niet automatisch mm. Kies op basis van schaal en kleinste afstand tussen daadwerkelijk verschillende aansluitpunten.
- `pipe_layers`: alleen opgegeven layers worden behandeld als procesleiding. Layers met dezelfde groepswaarde kunnen gekoppeld worden; verschillende groepen nooit automatisch. Groepswaarde is geen bewezen medium.
- `ignore_layers`: expliciet genegeerde layers, gerapporteerd per type. Sluit geen procesinformatie uit.
- `tag_attributes`: attribuutnamen in de INSERT; hoofdletterongevoelig. Tegelijk verschillende tagwaarden worden niet automatisch gekozen. Zes cijfers zijn ondersteund.
- `blocks`: exacte blocknaam (hoofdletterongevoelig); ondersteunde klassen in v0.1: Tank, CentrifugalPump, HeatExchanger, OperatedValve, ButterflyValve, ProcessInstrumentationFunction.
- `ports`: lokale blockcoördinaten (DXF-definitie, dus niet relatief tot een afwijkend insertion base point). Rotatie, spiegeling, schaal en block-basispunt worden meegenomen. De naam is een label, geen aangenomen stromingsrichting.
- Losse TEXT/MTEXT-tags worden gemeld, niet automatisch toegewezen.

## Stap 4 — Converteren en vergelijken

```powershell
.\.venv\Scripts\skipper-pid.exe convert "C:\Tekeningen\PID01.dxf" --rules mijn-regels.json --out PID01-resultaat --dexpi-inventory --reference "C:\Tekeningen\PID01.xml"
Start-Process PID01-resultaat\review.html
```

`--reference` is optioneel. Vergelijkt tag en klasse met een al geconverteerd DEXPI-model. Hoofdletters en streepjes worden genormaliseerd; dubbele tags, ontbrekende/extra tags en klasseverschillen worden gerapporteerd. De referentie is geen automatisch bewijs van juiste topologie. De adapter weigert een lege taginventaris of loaderfouten. Native DEXPI 2.0.1 getest; legacy Proteus niet getest.

| Uitvoer | Inhoud |
|---|---|
| draft-model.json | Schema v1, bronhash, regels-hash, objecten, poorten, lijnpaden, ongerichte kandidaatlinks, bevindingen en optionele vergelijking. |
| review.html | Offline controlerapport met schematische kaart en tabellen. |
| draft-inventory.xml | Optionele native DEXPI 2.0.1 inventaris; strict reload, tag/klasse-roundtrip en pyDEXPI-regelvalidatie. Losse kleppen hebben eigen segmenten, zonder externe aansluitingen; dit is geen volledige P&ID. |

Exitcodes: 0 = uitvoer gemaakt, geen blokkerende bevindingen (review kan nog nodig zijn); 1 = opdrachtfout; 2 = concept/rapport gemaakt met blokkade, exportweigering of referentieverschillen. Vergelijkingsverschillen verhinderen niet het schrijven van de conceptinventaris. Nooit automatisch publiceren.

## Koppeling met Skipper

De eerste XML-export volgt het bestaande Skipper-inventarismodel (PlantModel → TaggedPlantItems, ProcessInstrumentationFunctions, PipingNetworkSystems). Gebruik bij een testinstallatie de eerder ontwikkelde DEXPI-import in Engineering, of de bestaande CLI:

```text
skipper dexpi draft-inventory.xml --map deploy/examples/dexpi-mapping.toml --csv voorstel.csv
```

Controleer het voorstel en de template-mapping; HeatExchanger is bijvoorbeeld niet standaard gemapt in de geraadpleegde voorbeeldmapping. De Rust-parser en webimport zijn deze ronde niet uitgevoerd; compatibiliteit is op XML-structuur en broncode gecontroleerd, niet end-to-end. De geraadpleegde Skipper-basis was f8112f04934b92c4b024a639be41539a68f66736; latere commits en open branches zijn deze ronde niet gecontroleerd. De zelfstandige converter schrijft niets naar Skipper of naar een PLC.

## Testen

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests bevatten synthetische DXF-varianten en de roundtrip met pyDEXPI. Zonder optionele DEXPI-dependency worden de daarvoor gemarkeerde tests overgeslagen.

## Grenzen en vervolg

- Geen herkenning van geëxplodeerde symbolen, geneste objecten, XREFs, complexe of gesloten polylines, bochten of niet-planaire geometrie. Onbekende blocks/entiteiten komen in de bevindingen of tellingen; CAD-inhoud kan buiten het conceptmodel vallen.
- Geen automatische T-splitsing, knooppuntdot-herkenning, pijlen, mediums, leidingnummers, off-page connectors, PLC-instrumentrelaties of interne port-routes. Eén kandidaatlink betekent geen bewijs van een fysieke verbinding. Meervoudige matches en mogelijke T-aansluitingen blokkeren export. Geen analyse van alle denkbare geometrische overlappingen; altijd review.
- Geen automatische eenheidsconversie. Beperkte schaaltest; grote bestanden, afwijkende DXF-versies en echte bedrijfs-P&ID's zijn nog niet getest. Gebruik lokaal, niet als publiek uploadendpoint; bestandsgrootte begrensd, maar geen procesisolatie/jobtimeout.
- DXF-handles zijn bronreferenties binnen één revisie. Voor toekomstige revisiekoppeling is een apart persistent object-ID nodig.
- Volgende stap: 3–5 echte DXF + bijbehorende DEXPI-bestanden, referentie-inventaris en handmatige topologie-ground-truth. Daarna regels uitbreiden, reviewcorrecties opslaan en goedgekeurde port-links vertalen naar DEXPI. Pas daarna Skipper-service/webintegratie.

## Afhankelijkheden en publicatie

ezdxf 1.4.5 en optioneel pyDEXPI 2.3.0. De converter is eigen code; er is geen broncode uit pidcheck of DEXPI Studio gekopieerd. Distribueer of publiceer pas nadat de licentie van het zelfstandige project en de voorwaarden van de afhankelijkheden, met name pyDEXPI (AGPL-3.0), beoordeeld zijn. Voor deze eerste prototypeversie is nog geen eigen openbare licentie gekozen. Geen publicatie op GitHub of wijziging op Skipper main.
