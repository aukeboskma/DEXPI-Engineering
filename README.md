# DEXPI Engineering

Laadt P&ID's (DXF) in, zoekt zelf uit wat waaraan vast zit, laat zien wat het heeft gerepareerd en maakt er een geldig DEXPI 2.0.1-bestand van.

## Starten

Dubbelklik op `start.bat`. Projecten komen in de map `projecten`. De eerste keer worden de onderdelen opgehaald (internet en Python 3.11 of nieuwer nodig). Daarna opent de browser vanzelf. Alles draait op je eigen computer; er gaat niets naar buiten.

## Werken in drie stappen

1. **Inladen.** Kies alle DXF's tegelijk, of een hele map. Van elke tekening wordt de nieuwste revisie gebruikt.
2. **Nakijken.** Links de tekeningen, met in rood de open einden en in oranje de reparaties om na te kijken.
   - *Open einden*: kies een voorstel met `1` tot `4`, trek zelf een leiding, of zeg wat voor einde het is.
   - *Nakijken*: `G` = goed, `F` = fout, terugdraaien.
   - *Controle*: dingen die opvallen, zoals onbekende blokken of een klep met te weinig aansluitingen.
3. **Exporteren.** DEXPI, het volledige model als JSON en lijsten voor Excel.

Elke wijziging is meteen opgeslagen. Er zijn geen voorstellen die je nog moet toepassen. `Ctrl+Z` werkt ook na opnieuw starten.

| Toets | Doet |
|---|---|
| slepen vanaf een open einde of poort | leiding trekken |
| `V` | twee punten verbinden |
| `K` | leiding doorknippen |
| `N` | gemist onderdeel toevoegen |
| `Delete` | leiding of onderdeel verwijderen |
| `↓` `↑` | volgende of vorige in de lijst |
| `Ctrl+Z` `Ctrl+Y` | ongedaan maken, opnieuw |
| `Ctrl+F` | zoeken op tag |

## Kleppen met meer poorten

Elk onderdeel heeft poorten met een naam. Een mixproof-klep heeft er vier: `B-L` en `B-R` (bovenste leiding) en `O-L` en `O-R` (onderste). Per stand ligt vast welke poorten met elkaar verbonden zijn. Dat is per klep aan te passen, of in één keer voor alle gelijke kleppen.

## Sensoren

Klik op een tank, klep of pomp: rechts staan de sensoren die daaraan meten. Klik op een sensor om te zien waar hij meet, of om hem ergens anders aan te koppelen. Een paarse lijn laat de koppeling zien.

## Medium

De tekenlaag zegt meestal wat er in een leiding zit. Op de algemene servicelaag staan veel hulpstromen door elkaar. Daar leidt het programma het medium af uit vlaggen, teksten, tanks en aansluitende leidingen. Is er geen bewijs, dan staat er "Onbekend (servicelaag)" en is de lijn grijs. Kies je zelf een medium, dan nemen aansluitende leidingen zonder eigen vlag of tekst dat over.

## Gebruik in Skipper

DEXPI Engineering draait los van Skipper. Exporteer, kies in Skipper *DEXPI importeren* en neem `fabriek.dexpi.xml` uit de exportmap. Skipper stelt dan objecten voor: tanks, pompen, sensoren en automatische kleppen. Is een tekening gewijzigd, exporteer en importeer dan opnieuw; Skipper stelt alleen nieuwe tags voor.

## Een lokale AI laten meewerken (MCP)

Zolang het programma draait, staat de AI-koppeling op `http://127.0.0.1:8765/mcp`. In LM Studio (`mcp.json`):

```json
{ "mcpServers": { "dexpi": { "url": "http://127.0.0.1:8765/mcp" } } }
```

Het model moet tools kunnen gebruiken (Qwen3 kan dat). De AI leest en schrijft in hetzelfde project als jij; je ziet het meteen in beeld. Wat hij doet staat met zijn reden bij *Nakijken*. Werk dat jij hebt gedaan of goedgekeurd kan hij niet terugdraaien. Rechtsboven zet je schrijven uit.

- Draait de AI op een andere computer: start met `start.bat --ai-netwerk`. In het venster staat dan het adres en een sleutel. Alleen de AI-koppeling is dan bereikbaar, niet de editor.
- Naam van het model in het logboek: `start.bat --ai-naam Qwen`.
- Zonder editor, via stdin/stdout: `python -m dexpi_engineering project.dexpiproj --stdio`.

## Hoe het herstel werkt

Alle regels staan in `dexpi_engineering/herstel.py`, van zeker naar minder zeker. Elke reparatie heeft een reden en een zekerheid en is los terug te draaien. Zekere reparaties staan standaard niet in de lijst, maar je kunt ze aanzetten.

Nieuwe tekensymbolen: kies in de editor de soort en vink "voor alle blokken" aan. Dat geldt ook voor tekeningen die je later inlaadt. Vaste herkenning staat in `soorten.py`.

## Code

| Bestand | Wat |
|---|---|
| `soorten.py` | onderdelen, poorten, standen, CAD-blokken |
| `lezen.py` | DXF naar onderdelen en leidingen, precies zoals getekend |
| `herstel.py` | open einden oplossen, tekeningen koppelen, stroomrichting |
| `project.py` | projectbestand (SQLite), elke wijziging met oude en nieuwe stand |
| `bewerken.py` | alle bewerkingen, gedeeld door editor en AI |
| `inlezen.py` | veel bestanden tegelijk, revisies, eigen werk behouden |
| `werklijst.py` | open einden met voorstellen, controles, routes |
| `server.py`, `web/` | editor |
| `mcp_tools.py` | AI-koppeling |
| `exporteren.py`, `vendor/` | DEXPI, JSON, CSV |

Testen: `pip install -e .[dev]` en `pytest`. De DEXPI-modelbestanden in `vendor/dexpi_2.0.1` zijn van DEXPI Initiative (CC BY 4.0, zie `SOURCE.md`).
