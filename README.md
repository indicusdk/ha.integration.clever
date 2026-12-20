# ha.integration.clever

Uofficiel Home Assistant-integration til **Clever**-ladebokse (hjemmelader). Den bruger de samme kald som Clever-appen, så Clever kan ændre noget uden varsel.

## Funktioner
- **Live-status** (opdateres hvert 15. sekund): status, bil tilsluttet, lader nu, statusbesked fra Clever-appen, energi i denne opladning, opladning startet, forventet færdig, smart opladning venter til
- **Styring:** smart opladning til/fra, klimastart, kWh pr. opladning, klar-til-tidspunkt
- **Boost:** lad nu, boost 30 min, stop boost
- **Statistik** (hvert 30. minut): kWh hjemme i dag / denne måned / i år, i alt denne måned, seneste opladning, energitillæg (estimat)

## Installation
### Via Marketplace (Home Assistant 2026.11+)
1. Gå til *Indstillinger → Marketplace* og vælg **Tilføj fra link** øverst til højre.
2. Indsæt `indicusdk/ha.integration.clever` og vælg **Tilføj**. Spørger den om typen, så vælg **Integration**.
3. Installer **Clever (uofficiel)** og genstart Home Assistant, hvis den beder om det.

### Manuelt
Kopiér mappen `custom_components/clever` til `config/custom_components/` og genstart Home Assistant.

## Opsætning
*Indstillinger → Enheder & tjenester → Tilføj integration → Clever* og log ind med din Clever-konto (e-mail og adgangskode). Login gemmes kun i din egen Home Assistant.

## Ændringer
- **0.5.0** – live-status hvert 15. sek., vælger altid den nyeste opladning og læser begge live-samlinger, nye sensorer *Lader nu* og *Statusbesked*, bedre boost-genkendelse.

## Kreditering
Live-status-forbedringerne bygger på idéer og kode fra [ham-der-udvikleren/clever-home-assistant](https://github.com/ham-der-udvikleren/clever-home-assistant) (MIT) – se `custom_components/clever/NOTICE.md`.

*Ikke tilknyttet eller godkendt af Clever A/S.*
