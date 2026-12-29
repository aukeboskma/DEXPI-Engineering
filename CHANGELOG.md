# Wijzigingen

## 1.4.0 (29-12-2026)

- Meer koppelingen tussen tekeningen. Een vlag kan nu bij meer vlaggen horen, bijvoorbeeld een CIP-leiding die naar meerdere tanks gaat. Er wordt ook gezocht op de klep die op de vlag staat, op aanvoer en retour als paar, en op codes die maar twee keer voorkomen.
- CIP+ en CIP- van een CIP-set worden niet meer verwisseld.
- Staat hetzelfde schema dubbel op een tekening, dan telt alleen het schema waarvan de codes op de andere tekeningen staan.
- Vlaggen hebben een kleur: groen is gekoppeld, oranje is nog los, grijs gaat naar iets buiten het project.
- Bij een losse vlag staat waarom hij los is, met vlaggen die misschien passen. De AI ziet dat ook.

## 1.3.1 (29-12-2026)

- Een open U onder lekvrije kleppen, met één afvoer eronder, is nu een lekbak. De afvoer zit eraan vast en er zijn geen open einden meer. Bij de lekbak staat van welke kleppen hij lekkage opvangt.
- Leidingen die achter een lekbak langs lopen blijven los en zijn gewoon aan te klikken.

## 1.3.0 (29-12-2026)

- Het aantal poorten van een klep (2, 3 of 4) staat in het DEXPI-bestand, in het standaardveld NumberOfPorts. Zo herkent een ander programma een mixproof-klep.
- Uitleg over gebruik van het bestand in Skipper.
- De sensorenlijst heeft een omschrijving op het exportscherm.

## 1.2.0 (29-12-2026)

- Teksten in blokken worden getoond: vlaggen naar andere tekeningen en instrumenten zijn niet leeg meer.
- De algemene servicelaag heet niet meer automatisch accuwater. Het medium wordt afgeleid uit vlaggen, teksten, tanks, titel en aansluitende leidingen, ook over tekeningen heen. Zonder bewijs staat er "Onbekend (servicelaag)", in grijs.
- Nieuwe media, zoals proceswater, permeaat, onthard water, spoelwater, desinfectiewater, condensaat en ontluchting. Een zelf gekozen medium geldt ook voor aansluitende hulpleidingen zonder eigen vlag of tekst.
- Een dakje boven een leidingeinde of tank is een ontluchting en geen open einde.
- Een leiding die dubbel getekend is, ook op de servicelaag, blijft één doorlopende leiding met het echte medium.
- De legenda toont alleen de media die op de tekening voorkomen.
- Opgelost: na het verplaatsen van een leiding kon een nieuwe leiding op de oude plek de verplaatste overschrijven.

## 1.1.1 (29-12-2026)

- Leidingen en signalen sluiten direct aan op het getekende object. De speling van 1 mm eromheen is weg en het selectiekader is krapper.
- Een signaal sluit niet meer aan op een meethuis, tank, wisselaar of monsternamepunt, maar loopt erlangs of eroverheen.
- Een signaal dat net voor een andere signaallijn stopt, wordt een T-stuk.
- Het versienummer staat in beeld, met een melding als een project met een oudere versie is ingelezen.

## 1.1.0 (29-12-2026)

- Sensoren (niveau, temperatuur, druk, stroming, standmelders, toerental) worden zichtbaar gekoppeld aan de tank, klep, pomp of leiding waar ze meten. Paarse lijn in de tekening, lijst bij het onderdeel.
- Koppelen, anders koppelen en loskoppelen in de editor en door de AI.
- Nieuwe controle: sensor niet gekoppeld. Nieuwe lijst bij export: sensoren.csv. De koppeling staat ook in DEXPI.
- Roerwerken op grote tanks worden herkend.

## 1.0.2 (29-12-2026)

- Tanks: het dakje van kleine schuine lijntjes boven op een tank is geen leiding meer. De CIP-aansluiting bovenop heet nu poort CIP.
- Een ontluchtingspijp die met twee lijnen getekend is, is één aansluiting (poort ONTL).
- Het sproeisymbool binnen in een tank is een sproeibol en geen slang.
- Monstername: het MN-nummer komt op het monsternamepunt. Een septum wordt aangesloten op de leiding of tank waar het naartoe wijst, ook als het met losse lijntjes getekend is.
- Monsterkranen hebben poorten P, CIP, LUCHT en UIT, met standen, en zitten vast aan de afvoer eronder.

## 1.0.1 (28-12-2026)

- Regelkleppen: blok met huis en bolle kop wordt herkend (werd overgeslagen). De bolle kop hoort nu bij de klep en is aan te klikken; het stuursignaal zit op poort ACT.
- CV-tags komen op de regelklep en niet meer op de klep ernaast.
- Tags met een spatie ("CV 900101") en tags op leverancierslagen worden gelezen.
- Sproeibollen en pulsatiedempers worden herkend.
- Nieuwe controle: regelklep zonder stuursignaal.

## 1.0.0 (28-12-2026)

Opnieuw opgebouwd; vervangt 0.9.0-beta.

- Alle DXF's in één keer inladen, nieuwste revisie wordt gekozen.
- Meer dan 30 soorten onderdelen met benoemde poorten; mixproof-kleppen met 4 poorten en standen.
- Open einden worden automatisch gerepareerd, met reden en zekerheid, elk los terug te draaien.
- Tekeningen worden aan elkaar gekoppeld via de verwijzingen.
- Eén editor in drie stappen; elke wijziging is meteen definitief opgeslagen, met onbeperkt ongedaan maken.
- AI-koppeling (MCP) die kan lezen en schrijven.
- Export als gevalideerd DEXPI 2.0.1, JSON en CSV.
