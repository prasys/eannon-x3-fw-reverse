# Eanon X3 head unit: firmware reverse engineering and userland patches

Reverse engineering and bug-fixing the **Eanon X3** Android-Auto / CarPlay car head unit.
Everything here was built for units the contributors own. No firmware images, extracted filesystems,
decompiler output or USB captures are in the repo (they are large, copyrighted, or hold
personal data; see `.gitignore`).

## What we built

The X3 runs Linux with a Qt userland. We have no source for it and reflashing is hard to undo, so every
fix here is a small patch to a copy of a stock library. The unit gives us two ways in. It runs `gemn_auto.sh` as root from any USB stick plugged
into it, and it loads libraries from `/media/flash/nvm` before the stock ones in `/application`. A patch is
therefore a modified copy of one library, put into nvm by a script on a USB stick. The stock firmware is
never touched, and deleting the copy brings back stock behaviour after the next cold boot.

What's in the repo:

- Notes on how the firmware works (`docs/`), each claim tagged with how it is known.
- Patches for real bugs: Emperor/DSP settings lost after a cold boot, day/night stuck in night mode at
start, wrong or untranslated menu text in 20 languages, shuffle that plays the same order every time,
an EQ User curve that presets overwrite, and boot errors from the DSP filter and DPS code.
- A colour theme for the UI (Settings screens, list highlight, home icons and clock, wallpapers) in amber
or any colour you choose, and day/night switching by sunrise and sunset.
- Wi-Fi 40 MHz for smoother wireless Android Auto and CarPlay.
- Install, status and undo scripts that run on the unit from the USB stick, and a desktop app that builds
the stick for you.

## The patcher app

`tools/patcher` is a desktop app (Windows `.exe`, or Python on macOS and Linux) that builds a USB stick
with the patches you pick. It builds the patched libraries itself in pure Python from the stock firmware
ZIP, or from stock libraries a read-only stick copied off your car, so you don't need any other tools.

![Step 2 of the patcher: one card per patch, with the theme colour row and the sun location fields](docs/img/patcher-step2.png)

Using it:

1. Plug a FAT32 USB stick into the computer and start the app (`EanonX3-Patcher-Windows-x64.exe`, or see
 [`tools/patcher/README.md`](tools/patcher/README.md) to run it from source).
2. Step 1: pick the stick and your firmware file (`X3_20250718.zip` or `ISPBOOOT.BIN`). Without a firmware
 file, make a read-only car stick first. Plug it into the car for a minute and bring it back, and the
 app reads the stock libraries from it.
3. Step 2: switch on the patches you want and write the stick. Every card says whether the patch has
 been tried on a unit.
4. Step 3: in the car, wait for the home screen, plug the stick in for 60 seconds, then switch the car off
 completely and back on. Plug the stick in once more, bring it back, and press Inspect USB Stick Now
 to see which libraries the unit loaded from nvm and whether anything was refused.
5. Step 4: if something goes wrong, make an undo stick. It has one checkbox per group of files, and it
 works even when the UI doesn't start, because the USB hook runs independently of the Launcher.

What it can install (all experimental except B, C, strings and wifi40):


| Card                                 | What it does                                                                                                                  | File on the unit                                            |
| ------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| Emperor / DSP restore (B)            | keeps Emperor and DSP settings after a cold boot                                                                              | `libinfomodule.so`                                          |
| Day/night follows headlights (C)     | starts in the mode the headlights call for, instead of stuck in night mode                                                    | same                                                        |
| Quiet audio until DSP > Filter (D)   | sends the high/low-pass filters with a valid slope at boot (option on the B card, experimental)                               | same                                                        |
| Day/night by sunrise and sunset      | switches at sunrise and sunset for a place you choose (the unit has no GPS); the headlights no longer switch it               | same                                                        |
| UI language fixes                    | fixes menu text in 20 languages                                                                                               | same                                                        |
| Charcoal wallpapers                  | two dark wallpapers in picker slots 3 and 4, or your own 1024x600 picture                                                     | same, plus `nvm/wallpaper/`                                 |
| Wi-Fi 40 MHz                         | HT40 for the 5 GHz access point, undoes itself if hostapd doesn't start after a cold boot                                     | `softap.conf`                                               |
| Theme colour                         | one colour for the cards below: Amber, Orange, Red, Green, Teal, Blue, Violet, White or any `rrggbb`                          |                                                             |
| Colour theme: Settings screens       | blue Settings images in the theme colour, steel-blue panels in graphite                                                       | `libsetupviews.so.1`                                        |
| Colour theme: list highlight         | selected list rows in the theme colour instead of cyan                                                                        | `libcomwidgets.so.1`                                        |
| Colour theme: home icons (and clock) | home tiles and clock digits in the theme colour                                                                               | `libcomviews.so.1`                                          |
| Random shuffle play                  | shuffles the whole list in a new order each time                                                                              | `libapis.so.1`                                              |
| Audio fixes                          | keeps the EQ User curve when you pick a preset; sends high/low-pass "off" in a form the DSP accepts; skips the dead DPS calls | `libcomeqviews.so.1`, `libcomdspviews.so.1`, `libapis.so.1` |
| Diagnostics                          | a redacted log snapshot on every plug-in, and an export that strips personal data                                             |                                                             |


Things to know before you use it:

- A stick installs exactly what is ticked. Theme or audio libraries you leave off are removed from the
unit (only copies the stick put there), so tick everything you want to keep. A stick with nothing from those cards leaves them alone.
- One library can carry several patches: B, C, sun, strings and wallpapers all live in `libinfomodule.so`,
and shuffle, the filter fix and the DPS fix share `libapis.so.1`. Undo removes them together.
- The test scripts under `tools/usb-patch/guideline` (and any other script that installs its own
`libapis.so.1` or `libcomviews.so.1`) clash with shuffle, the audio fixes and the home icons. The
install script leaves a copy it didn't make alone and logs an ABORT instead of overwriting it.
- Writing a stick replaces its `gemn_auto.sh` and mode files. Use a separate stick for your own test scripts.
- Libraries the Launcher loads itself (list highlight, home icons, `libapis`) can stop the UI from starting
if something is wrong. Keep an undo stick ready the first time.

## Where each patch stands

Every patch is reversible and goes on through the USB stick. Nothing is written to a unit without its
owner's go-ahead. "Owner's unit" is the repo owner's car; "a contributor's unit" is the car the theme,
sun, shuffle and audio patches were developed on.


| Patch                                     | Status                                                                                                                               |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| Emperor / DSP restore (B)                 | on the owner's unit since 2026-10-25 and loaded from nvm; the overnight test is still to do                                          |
| Day/night follows headlights (C)          | works on the owner's unit                                                                                                            |
| Quiet audio until DSP > Filter (D)        | built and tested on the computer only; not tried on a unit yet                                                                       |
| UI language fixes                         | installed with B; the tables still need a review on the unit                                                                         |
| Wi-Fi 40 MHz                              | works, checked after several cold boots                                                                                              |
| Colour theme: Settings and list highlight | amber works on a contributor's unit; orange Settings screens show on the owner's unit; other colours are tested on the computer only |
| Colour theme: home icons and clock        | amber works on a contributor's unit                                                                                                  |
| Charcoal wallpapers                       | work on a contributor's unit                                                                                                         |
| Day/night by sunrise and sunset           | installed on a contributor's unit; a switch at sunrise or sunset hasn't been seen yet                                                |
| Random shuffle play                       | installed and loaded on a contributor's unit; nobody has listened for the new order yet                                              |
| Audio fixes                               | the filter fix works (the 8 `set eq failed` errors at boot are gone); the EQ User curve and DPS fixes are not checked yet            |


The byte-level details, with evidence for each line, are in [`docs/TECHNICAL.md`](docs/TECHNICAL.md#patches-in-detail).

To undo, make an undo stick in the patcher (Step 4), or set `x3patch/mode` or `reskin/mode` on the stick to
`uninstall` (`wifi40/mode` to `undo`), plug it in and switch the car fully off and on. The USB hook runs
independently of the UI, so this works even if the Launcher won't start.

## Safety and privacy

- The stock firmware in `/application` is never changed. Patched libraries live in `/media/flash/nvm`.
- Stick logs and diagnostics hold paired phone names, media file names and a full settings backup. Use
the patcher's Export Safe Diagnostics button before sharing them; it leaves out the settings backups and
libraries, and redacts device names, Wi-Fi names and passphrases, serials and MAC suffixes. Never commit `diag/`.
- No firmware images, extracted filesystems, decompiler output or USB captures go into the repo.
- Treat all firmware as untrusted input: extract each archive into its own empty directory and
never execute anything from the extracted tree.

## How it works, and contributing

The technical side is in [`docs/TECHNICAL.md`](docs/TECHNICAL.md): the hardware, what we found in the
firmware, the SoC to MCU protocol, every patch at byte level, the tools, and the roadmap. Please read it
before you open an issue about how something works or send a patch. It links to the deeper notes:

- [`docs/FINDINGS.md`](docs/FINDINGS.md): everything learned, each claim with an address and how it is known
- [`docs/MCU_PROTOCOL.md`](docs/MCU_PROTOCOL.md): UART framing, CRC and command tables for the JieLi MCU
- [`docs/MAP.md`](docs/MAP.md): where things live (partitions, libraries, functions, INI keys)
- [`docs/ROADMAP.md`](docs/ROADMAP.md): what's next, and how fixes can be delivered
- [`docs/discoveries/`](docs/discoveries/): one short write-up per topic

When you add something, tag each claim with how you know it (*parsed / strings / decompiler / assembly /
runtime / inferred*), describe new patches in `patches/*.json`, and keep built binaries and captures out of git.

## Contributors

Thank you to everyone who has worked on this:

- Pradeesh ([@prasys](https://github.com/prasys)) started the project and found the Emperor/DSP bug.
They wrote patches B and C, the language fixes, Wi-Fi 40 MHz, the USB diagnostics, the MCU firmware
decryption and protocol notes, and the patcher app.
- Timo ([@galonga](https://github.com/galonga)) built the colour theme (Settings screens, list
highlight, home icons and clock, and the theme colour picker), the charcoal wallpapers, day/night by
sunrise and sunset, random shuffle and the audio fixes, with a patcher card for each. They also tested all
of it on their own unit.

- kagaimiq ([jielie](https://github.com/kagaimiq/jielie), [ghidra-jieli](https://github.com/kagaimiq/ghidra-jieli))
documented the JieLi cipher, flash layout and BR17 firmware format and wrote the Ghidra processor module.
The MCU firmware decryption and analysis here build on that work.

A small token of thanks also goes to the AI coding assistants that worked alongside us: Claude, Codex,
Antigravity and OpenCode. They helped read disassembly, write and review the tools and patches, and keep
these notes in order. As with everything else here, nothing they wrote went onto a unit without its
owner's go-ahead.
