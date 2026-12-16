# AGENTS.md — Projekt- och arbetsregler för Snap

## Projektets mål

Snap är ett snabbt, minimalistiskt verktyg för skärmbilder och skärminspelning på Linux
Cinnamon (X11). Användarupplevelsen går före teknisk bredd: få funktioner som fungerar
riktigt bra, inga onödiga dialogrutor, inga inställningsfönster.

Koden ska vara lätt att förstå, felsöka, ändra och bygga vidare på. Den vägledande
principen är:

> **Data först. Funktionalitet därefter. Abstraktion vid behov.**

Kort sagt: **enkelt, lättläst, top-down, data först, ingen onödig abstraktion, stabilt.**

## Utvecklingsmiljö och kataloger

- Python 3 i en lokal venv (`.venv/`). Beroenden: PySide6, mss, Pillow, python-xlib.
  Externa program: `ffmpeg`, `xdg-user-dir`, `notify-send`, `gsettings`, `pactl`.
- Målplattform är Cinnamon på X11. Wayland är inte ett mål ännu; anta inte att det fungerar.
- `make help` listar målen: install, uninstall, restart, config, logs, test.
- Källkoden ligger platt i projektroten så länge den är liten. Skapa underkataloger först
  när en grupp filer med gemensamt ansvar faktiskt uppstår.
- Justerbara värden (storlekar, tider, kodning, färger) hör hemma i
  `config/default.toml`, inte som hårdkodade konstanter. Den filen är enda källan för
  standardvärdena.
- Dokumentation och arbetsfiler ligger under `docs/`. `README.md` ligger i roten.
- Tester ligger under `tests/` när de finns.
- Bakgrundsprocessen måste startas om efter kod- eller konfigändringar: `make restart`.
- Kör `make test` (pyflakes, pycodestyle och pytest) före varje commit. Koden följer
  PEP 8 med högst 99 tecken per rad; `make pep8-test` kontrollerar bara det.

## Prioriteringsordning

Vid design- och kodbeslut, i denna ordning:

1. Tydlig och korrekt datarepresentation.
2. Ett tydligt ägarskap för data och funktionalitet.
3. Lättläst, top-down exekveringsflöde.
4. Robusta, dokumenterade kontrakt och felvägar.
5. Den enklaste lösningen som täcker det konkreta behovet.
6. Abstraktion, OOP, mönster eller optimering endast när de ger en tydlig vinst.

## Grundregler för arbete

- Börja med att identifiera data, dess livscykel, ägare och de operationer som behövs.
- Utgå inte från vilka klasser, mönster eller ramverk som "bör" finnas.
- Gör små, avgränsade ändringar. Bevara etablerade kontrakt eller uppdatera alla
  berörda konsumenter tillsammans.
- Läs närliggande kod och dokumentation innan en ändring görs. Duplicera inte befintlig
  kunskap eller funktionalitet.
- Validera indata vid gränser: filer som läses in (`prefs.json`, `last_area.json`),
  IPC-meddelanden, X11-data och externa program.
- Ta bort det som inte används. Mindre kod är lättare att förstå än flexibel kod.
- Inför inte generaliseringar för hypotetiska framtida behov.

## Tester

Skriv bara tester som ger verklig trygghet:

- Ren logik och datakontrakt: rektangelberäkningar och beskärning, filnamn och
  kollisioner, inläsning och validering av inställningar, IPC-tolkning.
- Viktiga felvägar: trasig eller saknad `prefs.json`, region utanför skärmen,
  ffmpeg som misslyckas.
- Testa inte Qt-rendering eller utseende med automatiska tester; det verifieras genom
  att köra appen och titta (skärmdump vid behov).

## Kodfilers obligatoriska form

Varje Python-fil börjar exakt så här, inklusive den tomma raden efter kodningsraden:

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

```

Därefter en kort moduldocstring som beskriver filens ansvar.

Alla klasser, funktioner och metoder har docstrings som beskriver ansvar och kontrakt:
relevanta indata, utdata, sidoeffekter, undantag och invariants — inte en återberättelse
av implementationen. Triviala Qt-händelsehanterare (`paintEvent`, `mousePressEvent` …)
får ha en enradig docstring.

Allt i koden skrivs på engelska: namn, kommentarer och docstrings. Arbetsdokument i
`docs/` får vara på svenska; `README.md` är på engelska.

## Versionshantering

- Projektet använder Git. Gör små, sammanhängande commits med fungerande ändringar och
  tydliga meddelanden som beskriver syftet.
- Respektera befintliga ändringar. Skriv inte över historik och använd inte force push
  utan uttryckligt godkännande.
- Användaren gör egna kodgranskningar. Gör ändringar lätta att granska: vad som ändrats,
  varför och hur det verifierats.
- Versioner: `VERSION` i `main.py`, en rad per ändring i `CHANGELOG.md` och en git-tagg
  `vX.Y.Z` vid varje release. Ändringar som syns för användaren skrivs i CHANGELOG
  under nästa version.

## Kodstruktur och läsbarhet

- Skriv top-down: huvudflödet först, detaljer därefter.
- Orkestrerande kod ska göra ordningen synlig, t.ex. frys skärm → välj område →
  beskär → kopiera → spara → visa miniatyr, utan dold styrning.
- Var explicit före implicit. Undvik magisk registrering, dold mutation och
  indirekta beroenden.
- Håll funktioner och moduler fokuserade, med namn som uttrycker ansvar.
- Undvik wrappers och passthrough-funktioner som inte tillför validering, anpassning,
  felhantering eller en verklig gräns.
- Lägg dispatch maps (t.ex. IPC-kommando → handler) sist i filen.
- Ge koden luft: tom rad efter funktionens docstring (om mer följer) och efter varje
  block (`if`, `for`, `while`, `try`, `with`, `match`) när fler satser följer. En
  kommentar som förklarar ett block står direkt ovanför blocket, efter den tomma raden.

## Robusthet och felhantering

Ambitionen hämtas från NASA:s *Power of Ten*, anpassad till Python: robusthet,
enkelhet, läsbarhet och begränsad komplexitet före mekanisk regelföljning.

- Kontrollera antaganden vid gränser och hantera misslyckanden tydligt.
- Användaren ser fel som en skrivbordsnotis (`notify-send`), aldrig som en modal dialog.
- Bakgrundsprocessen får inte dö av ett fel i en enskild åtgärd. Den enda breda
  `except` som är tillåten är vid åtgärdsgränsen i daemonen, och den ska rapportera felet.
- Fånga i övrigt inte breda exceptions utan en konkret återhämtningsplan.
- Felmeddelanden ska ge tillräckligt sammanhang utan att dölja grundorsaken.
- Undvik tysta fel och dolda fallback-beteenden. Där en fallback är avsiktlig
  (t.ex. `~/Pictures` om XDG saknas) ska den stå i docstringen.

## Abstraktion, OOP och tillstånd

- Föredra vanliga funktioner och moduler när de uttrycker ansvaret tydligt.
- Använd klasser när de håller ihop verkligt tillstånd och beteende — i Snap främst
  Qt-fönster och daemonen.
- Använd arv och mönster bara när de minskar faktisk duplicering eller komplexitet.
- Använd en formell tillståndsmaskin endast när tillstånd och övergångar annars blir
  svåra att överblicka. Daemonens lägen (ledig, verktygsfält, markering, inspelning)
  är en kandidat om fler lägen eller fler otillåtna kombinationer tillkommer.

## Interna kontrakt

Designa kring datakontrakt, inte klasshierarkier. En väl namngiven funktion med
typannoteringar och docstring är ofta ett fullgott internt API.

- Varje dataområde har en tydlig, unik ägare (se `ARCHITECTURE.md`).
- Andra delar begär förändringar genom ägarens kontrakt och muterar inte dess data direkt.
- Dokumentera dataformat, validering, sidoeffekter och felvillkor vid gränsen.

Se `ARCHITECTURE.md` för hur detta tillämpas i Snap.
