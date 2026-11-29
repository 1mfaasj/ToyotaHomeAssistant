# ToyotaHomeAssistant

Home Assistant-integratie voor Toyota's (Europa) via de Toyota Connected Services-API
(dezelfde API als de MyToyota-app), gebouwd op [pytoyoda](https://github.com/pytoyoda/pytoyoda).
Gemaakt voor een hybride zonder remote-functies, met de nadruk op een **volledig ritten-logboek**.

## Wat je krijgt

- **Auto**: kilometerstand, brandstofniveau, laatste parkeerplek, waarschuwingen, meldingen,
  onderhoudshistorie, voertuiginfo, "rijdt"-indicatie.
- **Ritten**: elke rit wordt opgeslagen (score, sub-scores optrekken/remmen/constante snelheid,
  coachingmomenten, km, duur, liters, l/100 km, km en tijd elektrisch vs. benzine).
- **Periodes**: ritscore vandaag (met lijst van de ritten), deze week, deze maand en dit jaar
  (km-gewogen), plus Toyota's eigen dag/week/maand/jaar-totalen.
- **Long-term statistics** (extern, `toyotahomeassistant:*`), op het uur waarin de rit begon:
  `ritscore`, `score_optrekken`, `score_remmen`, `score_constante_snelheid`, `ev_aandeel`
  (gemiddelde/min/max) en `afstand`, `afstand_elektrisch`, `afstand_benzine`, `brandstof`,
  `rijtijd`, `rijtijd_elektrisch`, `ritten` (som). Te gebruiken in een *statistics graph*-kaart
  met periode dag/week/maand.

## Ophalen

Elke 5 minuten telemetrie, parkeerplek en gezondheid. Ritten zodra de km-stand veranderde
(daarna een uur lang elke ronde, omdat Toyota ritten met vertraging verwerkt) en anders elk
half uur. Meldingen elk half uur, voertuiginfo en onderhoud elke 6 uur. Elk onderdeel faalt
los: de laatste goede gegevens blijven staan en worden bewaard over herstarts heen.

## Installatie

1. Voeg deze repository toe in de Marketplace (categorie integratie) en installeer.
2. Herstart Home Assistant.
3. Instellingen → Apparaten & diensten → Integratie toevoegen → *ToyotaHomeAssistant*,
   log in met je Toyota-account (velden leeg laten = gegevens van de community-integratie
   `toyota` overnemen, als die nog geïnstalleerd is).

Zolang de community-integratie `toyota` nog actief is, wacht deze integratie met opstarten,
zodat de entity-id's (`sensor.toyota_*`) vrij zijn zodra je die verwijdert.

## Acties

- `toyotahomeassistant.ophalen`: alles direct ophalen.
- `toyotahomeassistant.get_trip_route` (`trip_id`): routepunten van een rit (leeg als de auto
  geen route levert) plus de ritgegevens.

## Privacy

Je inloggegevens en ritten blijven in je eigen Home Assistant. De integratie praat alleen met
Toyota's eigen API.
