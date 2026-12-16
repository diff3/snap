# ARCHITECTURE.md — Snap

## Riktning

> **Data först. Funktionalitet därefter. Abstraktion vid behov.**

För varje område frågar vi först:

1. Vilken data behövs?
2. Hur representeras den tydligt och validerbart?
3. Vem äger den?
4. Vilka operationer behövs på den?
5. Vilket kontrakt behöver andra delar använda?

Först därefter avgörs om implementationen är en funktion, modul eller klass.

## Översikt

Snap är en enda långlivad bakgrundsprocess (daemon). Cinnamon äger de globala
kortkommandona och kör `main.py <action>`, som skickar åtgärden till daemonen över en
lokal socket. Daemonen äger urklippet (krav på X11), inställningarna i minnet och
orkestrerar resten. En låsfil garanterar att bara en daemon körs.

Varför en daemon:

- **Urklipp på X11:** innehållet ägs av processen som satte det och försvinner när den
  avslutas.
- **Tillstånd mellan tangenttryck:** pågående inspelning (Ctrl+Shift+5 stoppar den),
  öppet verktygsfält, miniatyr som ligger kvar.
- **Snabbhet:** att starta Python + Qt tar ungefär en sekund; en daemon svarar direkt.

```
Cinnamon-genväg ─▶ main.py <action> ─(QLocalSocket)─▶ Daemon.dispatch
                                                        │
   frys skärm (capture) ─▶ välj område/fönster (selection, windows)
        ─▶ beskär ─▶ urklipp (daemon) ─▶ spara (capture) ─▶ miniatyr (preview)
   eller: välj område ─▶ spela in (recorder) ─▶ stoppa ─▶ urklipp ─▶ miniatyr
```

## Data och ägare

| Data | Representation | Ägare | Kommentar |
|---|---|---|---|
| Skärmens pixlar | PIL `Image` (RGB), hela virtuella skrivbordet | `capture.py` | Fryses en gång per åtgärd; markering beskär från samma bild. |
| Rektanglar | `(x, y, w, h)` i **skärmbildens fysiska pixlar**, relativt rotfönstret | skapas av `selection.py`/`windows.py`, används av alla | Widgets räknar om logiska ↔ fysiska koordinater internt och exponerar bara fysiska. |
| Fönstergeometri | lista av `(fönster-id, rektangel)`, översta först | `windows.py` | Inkluderar WM-ram, exkluderar CSD-skugga. |
| Fönsterbild | PIL Image av fönstrets egna pixlar | `windows.py` | Via XComposite, så fönster som ligger ovanpå inte följer med. Utan kompositor: beskärning av skärmbilden. |
| Muspekare | `(RGBA Image, x, y)` | `windows.py` | Via XFIXES. |
| Konfiguration | `config/default.toml` (alla värden, enda källan) + användarens `~/.config/snap/config.toml` | `config.py` | Läses en gång vid start. Ogiltiga användarvärden ignoreras och rapporteras. |
| Val i verktygsfältet | `prefs.json`: platt dict, nycklar enligt `DEFAULT_PREFS` | `state.py` (läs/skriv/validera), daemonen (håller i minnet, enda som ändrar) | Ogiltiga och okända värden ignoreras vid inläsning. Atomisk skrivning. |
| Senaste område | `last_area.json`: `[x, y, w, h]` | `state.py` | |
| Utdatafiler | `~/Pictures/Screenshots/Screenshot_…png`, `Screen Recording_….mp4/.ogg` | `capture.py` (sökväg, namn, kollisioner) | |
| Pågående inspelning | ffmpeg-process + rektangel + sökväg | `recorder.py` (`Recorder`) | Stoppas med `q` på stdin så filen avslutas korrekt. |
| Kortkommandon | Cinnamon custom keybindings via `gsettings` | `shortcuts.py` | |
| Färger och form | konstanter | `theme.py` | |

Tillståndsfilerna, loggen (`snap.log`, roterad) och låsfilen ligger i
`$XDG_STATE_HOME/snap/` (normalt `~/.local/state/snap/`).

## Moduler och ansvar

| Modul | Ansvar | Känner inte till |
|---|---|---|
| `main.py` | Daemon: IPC, dispatch, orkestrering av flöden, urklipp, inställningar i minnet, loggning | Hur widgets ritas |
| `capture.py` | Skärmfångst, beskärning, skugga, utdatamapp och filnamn | Qt-fönster |
| `state.py` | Tillståndsfiler: val i verktygsfältet, senaste område | Qt |
| `config.py` | Konfiguration: standardvärden + användarens värden, validering | Qt |
| `windows.py` | X11-frågor: fönsterlista, fönsterbild, muspekare | Qt |
| `selection.py` | Fryst overlay för område/fönster; returnerar en rektangel eller avbryt | Filer, urklipp |
| `preview.py` | Flytande miniatyr: öppna, dra, stäng, spela upp video | Hur bilden togs |
| `recorder.py` | ffmpeg-inspelning och inspelningsindikatorn | Markering, filnamn |
| `toolbar.py` | Verktygsfältet och Options-panelen; meddelar vald åtgärd och ändrade val | Hur åtgärden utförs |
| `shortcuts.py` | Registrera/avregistrera Cinnamon-genvägar | Daemonen |
| `theme.py` | Visuell identitet | |

Endast `main.py` kopplar ihop moduler. Övriga moduler beror inte på varandra, med
undantag för `config.py` (värden) och `theme.py` (färger).

## Kontrakt

**IPC:** en rad UTF-8 per åtgärd, t.ex. `full\n`. Giltiga åtgärder är `full`, `window`,
`area`, `repeat`, `toolbar`, `quit`. Okända åtgärder ignoreras. Socketnamn:
`snap-<uid>`.

**Markering:** `SelectionOverlay` signalerar antingen `selected(rect, mode)` med
`rect` i fysiska pixlar och `mode` = `"area" | "window"`, eller `cancelled()`. Exakt
en av dem, en gång.

**Verktygsfält:** `Toolbar` signalerar `run(mode)` där `mode` är
`"capture-full" | "capture-window" | "capture-area" | "record-full" | "record-window" |
"record-area"`, och `pref_changed(key, value)` när ett val ändrats. Verktygsfältet visar
bara en kopia av inställningarna; daemonen validerar (`state.is_valid_pref`) och sparar.

**Inspelning:** `Recorder(rect, path, fmt, audio, pointer, on_finished, on_error)`.
Startar ffmpeg eller kastar `RecorderError`. Efter `stop()` anropas exakt en av
`on_finished(path)` och `on_error(message)`.

**Konfiguration:** `config.CONFIG[section][key]`, med samma typ som i `default.toml`.
Moduler läser sina värden till modulkonstanter vid import.

**Fel:** fel som användaren ska se rapporteras med `notify_error` (skrivbordsnotis och
logg). `Daemon._safely` är den enda platsen där breda exceptions fångas; alla åtgärder,
även de som körs senare via signaler, går igenom den.

## Tillstånd i daemonen

Daemonen har i praktiken dessa lägen: **ledig**, **verktygsfält öppet**,
**markering pågår**, **inspelning pågår**. Idag representeras de av fälten `overlay`,
`toolbar` och `recorder`. Regler:

- Under markering ignoreras nya åtgärder (utom `quit`).
- Verktygsfältet är icke-modalt; genvägar fungerar medan det är öppet och stänger det
  först (om inte Debug Mode är på).
- Under inspelning stoppar `toolbar` inspelningen.

Om fler lägen eller fler otillåtna kombinationer tillkommer ska detta göras till en
explicit tillståndsmaskin.

## Plattformsval

- **X11-specifikt:** fönster utan WM (`X11BypassWindowManagerHint`) med explicit
  input-grab för markeringen, `x11grab` för inspelning, XFIXES för muspekaren, XComposite för fönsterbilden,
  EWMH för fönsterlistan.
- **Urklipp:** på X11 ägs urklippet av den process som satte det; därför är Snap en
  daemon.
- **Popups:** Qt-popups (t.ex. `QMenu`) tar över tangentbordet och blockerar
  Cinnamons genvägar. Använd icke-modala fönster eller paneler i stället.
- **Cinnamons genvägar:** Cinnamon läser om egna genvägar bara när `custom-list`
  ändras, och tar då bara bort bindningar vars id innehåller `custom`. Andra behåller
  sitt gamla kommando tills Cinnamon startas om. Därför heter Snaps id
  `custom-snap-*`, och `install` tar bort dem ur listan innan de läggs tillbaka.

## Medvetet öppna beslut

- **Wayland-stöd.** Snap kräver X11 idag. GNOME och KDE kör Wayland som standard;
  Cinnamon, MATE och Xfce kör fortfarande X11 (Cinnamons Wayland-session är
  experimentell). Målet är Cinnamon, så X11 räcker tills vidare. Om Wayland behövs:
  en separat backend där bara `capture.py`, `windows.py`, `recorder.py` och
  `shortcuts.py` får en Wayland-variant, medan overlay, förhandsvisning, verktygsfält,
  konfiguration och sparande blir kvar.
  - Helskärm och område: Screenshot-portalen (xdg-desktop-portal), ofta med en
    tillståndsdialog.
  - Inspelning: ScreenCast-portalen + PipeWire i stället för `x11grab`.
  - Kortkommandon: GlobalShortcuts-portalen där den finns, annars skrivbordets egna
    inställningar.
  - Fönsterläge: program ser inte andra fönster på Wayland, så fönsterlista och
    fönsterbild kräver skrivbordsspecifik kod (GNOME/KDE) eller får tas bort.
- HiDPI med blandade skalfaktorer mellan skärmar.
- Paketering och distribution (namn, ikon, autostart-installation).
- Om fler val ska finnas i verktygsfältet än de nuvarande.

## Tester

`tests/` täcker ren logik och felvägar: rektanglar och beskärning, filnamn, inläsning av
tillstånd och konfiguration (även trasiga filer), IPC-tolkning, ffmpeg-argument och
fönstergeometri. Qt-gränssnittet verifieras genom att köra appen.
