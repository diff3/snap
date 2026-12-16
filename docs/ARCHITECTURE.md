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
lokal socket. Daemonen äger urklippet (krav på X11) och orkestrerar resten.

```
Cinnamon-genväg ─▶ main.py <action> ─(QLocalSocket)─▶ Daemon.dispatch
                                                        │
   frys skärm (capture) ─▶ välj område/fönster (selection, windows)
        ─▶ beskär ─▶ urklipp (clipboard) ─▶ spara (capture) ─▶ miniatyr (preview)
   eller: välj område ─▶ spela in (recorder) ─▶ stoppa ─▶ urklipp ─▶ miniatyr
```

## Data och ägare

| Data | Representation | Ägare | Kommentar |
|---|---|---|---|
| Skärmens pixlar | PIL `Image` (RGB), hela virtuella skrivbordet | `capture.py` | Fryses en gång per åtgärd; markering beskär från samma bild. |
| Rektanglar | `(x, y, w, h)` i **skärmbildens fysiska pixlar**, relativt rotfönstret | skapas av `selection.py`/`windows.py`, används av alla | Widgets räknar om logiska ↔ fysiska koordinater internt och exponerar bara fysiska. |
| Fönstergeometri | lista av rektanglar, översta först | `windows.py` | Inkluderar WM-ram, exkluderar CSD-skugga. |
| Muspekare | `(RGBA Image, x, y)` | `windows.py` | Via XFIXES. |
| Inställningar | `prefs.json`: platt dict, nycklar enligt `DEFAULT_PREFS` | `capture.py` (läs/skriv), daemonen (håller i minnet) | Okända nycklar ignoreras vid inläsning. |
| Senaste område | `last_area.json`: `[x, y, w, h]` | `capture.py` | |
| Utdatafiler | `~/Pictures/Screenshots/Screenshot_…png`, `Screen Recording_….mp4/.ogg` | `capture.py` (sökväg, namn, kollisioner) | |
| Pågående inspelning | ffmpeg-process + rektangel + sökväg | `recorder.py` (`Recorder`) | Stoppas med `q` på stdin så filen avslutas korrekt. |
| Kortkommandon | Cinnamon custom keybindings via `gsettings` | `shortcuts.py` | |
| Färger och form | konstanter | `theme.py` | |

Tillståndsfilerna ligger i `$XDG_STATE_HOME/snap/` (normalt `~/.local/state/snap/`).

## Moduler och ansvar

| Modul | Ansvar | Känner inte till |
|---|---|---|
| `main.py` | Daemon: IPC, dispatch, orkestrering av flöden, håller inställningar i minnet | Hur widgets ritas |
| `capture.py` | Skärmfångst, beskärning, skugga, filer och sökvägar, tillståndsfiler | Qt-fönster |
| `windows.py` | X11-frågor: fönsterlista, muspekare | Qt |
| `selection.py` | Fryst overlay för område/fönster; returnerar en rektangel eller avbryt | Filer, urklipp |
| `preview.py` | Flytande miniatyr: öppna, dra, stäng, spela upp video | Hur bilden togs |
| `recorder.py` | ffmpeg-inspelning och inspelningsindikatorn | Markering, filnamn |
| `toolbar.py` | Verktygsfältet och Options-panelen; meddelar vald åtgärd och ändrade val | Hur åtgärden utförs |
| `clipboard.py` | Lägga bild på urklippet | |
| `shortcuts.py` | Registrera/avregistrera Cinnamon-genvägar | Daemonen |
| `theme.py` | Visuell identitet | |

Endast `main.py` kopplar ihop moduler. Övriga moduler beror inte på varandra, med
undantag för `theme.py` (färger) och `capture` → `windows` (muspekare).

## Kontrakt

**IPC:** en rad UTF-8 per åtgärd, t.ex. `full\n`. Giltiga åtgärder är `full`, `window`,
`area`, `repeat`, `toolbar`, `quit`. Okända åtgärder ignoreras. Socketnamn:
`snap-<uid>`.

**Markering:** `SelectionOverlay` signalerar antingen `selected(rect, mode)` med
`rect` i fysiska pixlar och `mode` = `"area" | "window"`, eller `cancelled()`. Exakt
en av dem, en gång.

**Verktygsfält:** `Toolbar` signalerar `run(mode)` där `mode` är
`"capture-full" | "capture-window" | "capture-area" | "record-full" | "record-window" |
"record-area"`, och `prefs_changed()` när ett val ändrats.

**Inspelning:** `Recorder(rect, path, fmt, audio, on_finished, on_error, pointer)`.
Exakt en av `on_finished(path)` och `on_error(message)` anropas.

**Fel:** fel som användaren ska se rapporteras med `notify_error` (skrivbordsnotis).
Daemonens `dispatch` är den enda platsen där breda exceptions fångas.

## Tillstånd i daemonen

Daemonen har i praktiken dessa lägen: **ledig**, **verktygsfält öppet**,
**markering pågår**, **inspelning pågår**. Idag representeras de av fälten `busy`,
`toolbar` och `recorder`. Regler:

- Under markering ignoreras nya åtgärder (utom `quit`).
- Verktygsfältet är icke-modalt; genvägar fungerar medan det är öppet och stänger det
  först (om inte Debug Mode är på).
- Under inspelning stoppar `toolbar` inspelningen.

Om fler lägen eller fler otillåtna kombinationer tillkommer ska detta göras till en
explicit tillståndsmaskin.

## Plattformsval

- **X11-specifikt:** fönster utan WM (`X11BypassWindowManagerHint`) med explicit
  input-grab för markeringen, `x11grab` för inspelning, XFIXES för muspekaren,
  EWMH för fönsterlistan.
- **Urklipp:** på X11 ägs urklippet av den process som satte det; därför är Snap en
  daemon.
- **Popups:** Qt-popups (t.ex. `QMenu`) tar över tangentbordet och blockerar
  Cinnamons genvägar. Använd icke-modala fönster eller paneler i stället.

## Medvetet öppna beslut

- Wayland-stöd.
- HiDPI med blandade skalfaktorer mellan skärmar.
- Paketering och distribution (namn, ikon, autostart-installation).
- Om fler inställningar ska finnas än de nuvarande.
