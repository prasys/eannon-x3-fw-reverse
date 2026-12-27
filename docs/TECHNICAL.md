# Technical details

How the Eanon X3 works inside and how each patch is made. Start here if you want to check our work, port a
patch to another firmware, or add one. The README covers using the patcher; this file and the ones it links
to cover the rest.

## Where things are documented
| File | Contents |
| --- | --- |
| [`docs/FINDINGS.md`](FINDINGS.md) | Everything learned. Each claim carries a coordinate and an evidence level (*parsed / strings / decompiler / assembly / runtime / inferred*) |
| [`docs/MAP.md`](MAP.md) | Where things live: partitions, libraries, functions, INI keys, boot files |
| [`docs/MCU_PROTOCOL.md`](MCU_PROTOCOL.md) | SoC to MCU UART framing, CRC, command tables |
| [`docs/ROADMAP.md`](ROADMAP.md) | Prioritised next steps and fix-delivery options |
| [`AGENTS.md`](../AGENTS.md) / [`CLAUDE.md`](../CLAUDE.md) | Working rules, gotchas and toolchain notes for AI agents |
| [`docs/discoveries/`](discoveries/) | One short file per topic: Emperor bug, EQ gate, day/night (headlights and sun), UI resources and the theme, shuffle, audio fixes, MCU protocol and firmware decryption, nvm override, strings, Wi-Fi/AA, USB hook, storage, the reboot incident |
| [`patches/`](../patches/) | Byte-level descriptors of each patch (sites, old/new bytes, md5s) |

## The hardware and software
| Part | What it is |
| --- | --- |
| SoC | Sunplus SPHE8368-U "Gemini", ARM32, Linux 4.9, Qt 5.3.2 userland |
| MCU | JieLi AC690x (BR17), image `mcu8368u.bin` is encrypted |
| Firmware | `X3_20250718` (`ISPBOOOT.BIN`, 77 MB, SquashFS 4.0 LZO + YAFFS2 for `nvm`) |
| UI | `spapp` (`/application`): Launcher plus plugin libraries (`libinfomodule`, `libsetupmodule`, `libcomdspviews`, …) |
| Settings | INI files in `/media/flash/nvm/Sunplus/` (`SETUPMENU.ini`, `ResumeInfo.ini`) |

## What we learned (headlines)
- **Emperor (DSP master) is not restored after a short or long off** (FINDINGS 5, 9). Emperor
  is the switch that enables the EQ and all sound processing. At boot `SetupExec::loadSystemSettings`
  skips restoring the saved DSP state whenever the MCU reports a "memory reset", and the next
  shutdown then overwrites the saved state with defaults. Short offs keep MCU memory, so they
  looked fine. A related gate in `libsetupmodule` (`exeSetupEq`) does the same for the EQ curve (patch A).
- **Emperor / time alignment is never written to `SETUPMENU.ini`** (FINDINGS 5.3, 5.8):
  `DspEmperorView::saveSetting` is dead code. It only survives through the shutdown blob in `ResumeInfo.ini`.
- **A library placed in `/media/flash/nvm` overrides the stock one** (FINDINGS 10). `nvm` is first in
  `LD_LIBRARY_PATH`, so no reflash is needed and removing the file restores stock. Proven with an
  unmodified copy.
- **UI strings live in 21 language tables** of 417 entries each in `libinfomodule.so`
  (FINDINGS 11). Many non-English entries are untranslated or wrong. `nl` has no table in this build.
- **Wi-Fi AP** for wireless Android Auto / CarPlay ran at 20 MHz. hostapd lacks 802.11ac but accepts
  an `ht_capab` line for HT40 (FINDINGS 8.5).
- **A USB stick runs a script as root.** The stock autorun hook runs `<usb>/gemn_auto.sh` on insert
  (FINDINGS 7). That is the delivery channel for every diagnostic and patch here. Raw `nanddump`
  reads during extras are suspected of having rebooted the unit once (FINDINGS 8, incident).

## The MCU protocol (summary; full tables in [`MCU_PROTOCOL.md`](MCU_PROTOCOL.md))
Recovered **statically** from `mcusrv` and `libmcusrv.so`. Nothing has been seen on the wire yet,
because sniffing `ttyS1` would steal bytes from `mcusrv`.
- Link: `/dev/ttyS1`, **115200 baud**, started as `mcusrv 1 115200`.
- Frame: `FF AA LEN P[0..LEN-1] CHK CRC_hi CRC_lo`. `P[0]` is the command byte.
  `CHK = -(LEN + ΣP) & 0xFF`. CRC16 is table-driven, **poly 0x8432**, MSB-first, init 0, no final XOR.
  Max frame 0x7F bytes. Which bytes the CRC covers is *not yet verified*.
- MCU to SoC includes: `0x00` power state, `0x39` **RstMemory** (the flag behind the Emperor and EQ bug),
  `0x36` time, `0x37` detect inputs, `0x6a` steering-wheel keys, `0x68` CAN bus, `0x41` Bluetooth,
  `0x12` IR remote, `0x7e` backlight, `0x0a/0x0b` volume knob.
- SoC to MCU includes: `0x17` system power, `0x10` backlight, `0x1a` amp, `0x67` audio channel/gain,
  `0x6a` wheel control, `0x41` Bluetooth command, `0x68` CAN bus, and **`0x75` MCU upgrade: never send**.
- Safety: never write to `ttyS1` while `mcusrv` runs, and do not restart `mcusrv` in the car. It
  carries the power handshake, and killing it can skip the shutdown save.
- `SetupExec::getSystemPowerState()` is misnamed. It returns the MCU RstMemory flag.

## Patches in detail
All are delivered through the USB stick and are reversible. **Nothing is written to the unit without
the owner's go-ahead.**

| Patch | Where | State |
| --- | --- | --- |
| **B: Emperor restore** (1 byte, `libinfomodule.so` file offset `0x41d2b`, `0x80`→`0xb8`, `beq.w`→`b.w`) | nvm library override | on the owner's unit since 2026-10-25, mapped from nvm (FINDINGS 14); overnight Emperor test still pending |
| **Language strings** (all 20 languages with tables, plus English fixes) | same library | in the same build |
| **C: day/night follows live ILL at boot** (31 bytes in `libinfomodule.so`: call site `0x41ef2024`, cave `0x41ef1d2c`; needs B) | same library | on the owner's unit (installed 2026-10-26), owner reports it works; `DimmerState` flips `true`/`false` with `DimmerLevel` 16/32 in the snapshots (FINDINGS 15.9) |
| **D: filter slope at boot** (site `0x41ef1fdc`, 12-byte cave `0x41ef1f18`; needs B) | same library | built, host-tested, **not on a unit** (FINDINGS 28, 29; issue #12) |
| **wifi40** (adds `ht_capab=[HT40+][SHORT-GI-20][SHORT-GI-40]` to `softap.conf`) | `/media/flash/nvm/softap.conf` | applied, verified after cold boots (`secondary_channel=1`) |
| **Theme: Settings images and list highlight** (Settings images recoloured to the theme colour/graphite in `libsetupviews`; list highlight `#41d4eb`→theme colour in `libcomwidgets`, 3 bytes) | nvm library override (`tools/usb-patch/reskin`, patcher cards) | amber on a contributor's unit since 2026-12-02, Launcher maps both from nvm and it works (FINDINGS 19.1). Orange Settings images on the owner's unit 2026-12-06, owner sees the new colour (FINDINGS 27). Other colours host-tested only |
| **Theme: home icons and clock** (22 white home tiles and the clock digits in the theme colour, added to `libcomviews`' three resource trees, which shadow the home plugin's copies) | nvm library override (same script, patcher card) | amber icons + clock (`73de3727…`) on a contributor's unit since 2026-12-03, loaded from nvm, icons work (FINDINGS 25) |
| **Day/night by sun** (sunrise/sunset table for a chosen place; 50 ms `KeyTimer` hook + cave after patch C; headlights ignored; needs B) | nvm library override (patcher card or `tools/sun_daynight.py` + `x3patch`) | on a contributor's unit since 2026-12-02 (Berlin, without patch C), loaded from nvm; a sunrise/sunset switch not yet observed (FINDINGS 20, 25) |
| **Charcoal wallpapers** (picker slots 3/4 point at `/media/flash/nvm/wallpaper/wp3.png`, `wp4`; Charcoal + a horizon glow in the theme colour, or own 1024x600 picture) | `libinfomodule` build + files via `x3patch` (patcher card) | on a contributor's unit since 2026-12-03, works (FINDINGS 25) |
| **Random shuffle** (whole list instead of blocks of 80, Fisher-Yates seeded from the clock; 157 bytes in `libapis`) | nvm library override (`tools/usb-patch/reskin`, patcher card) | on a contributor's unit since 2026-12-03, loaded from nvm; randomness not yet checked by listening (FINDINGS 21, 25) |
| **Audio fixes**: EQ User curve kept when a preset is chosen (`libcomeqviews`, `libcomdspviews`); high/low-pass "off" sent as through instead of a refused 0 Hz filter, dead DPS calls skipped (`libapis`) | nvm library overrides (`tools/usb-patch/reskin`, patcher card) | on a contributor's unit since 2026-12-03, loaded from nvm. Filter fix works (`set eq failed` at boot 8 → 0); DPS and the EQ User curve not yet checked (FINDINGS 22, 25). EQ pair also on the owner's unit 2026-12-06, not yet checked (FINDINGS 27) |
| **A: EQ restore gate** (`libsetupmodule.so` `0xaa1e`, `90 b1`→`12 e0`) | not delivered | only if EQ resets with a good `audio.EQ.custom` |

Each patch is described in `patches/*.json` (offsets, bytes, md5s). Built binaries are not committed.

Undo: make an undo stick in the patcher (Step 4), or by hand set `x3patch/mode` or `reskin/mode` to `uninstall`
(or `wifi40/mode` to `undo`), plug the stick in again and do a full car off/on.
The USB hook runs from mdev, independent of the UI, so this works even if the Launcher won't start.

## Tools
| Path | Use |
| --- | --- |
| `tools/patcher/` | The patcher app (see the [README](../README.md)); Windows `.exe` from GitHub Actions, or Python source on any OS. Build and test notes in [`tools/patcher/README.md`](../tools/patcher/README.md) |
| `tools/usb-diag/gemn_auto.sh` | Read-only diagnostic snapshot per plug-in: settings diff, audio log window, Wi-Fi/AA state, redacted logs. `extras.flag` on the stick adds a hardware inventory and a 30 s input/UART capture. It also calls the patch scripts first |
| `tools/usb-patch/x3patch/patch.sh` | Installs or removes the `libinfomodule.so` override and the wallpapers. Checks the stock md5 and that the payload md5 is known. Keeps a copy of the replaced file |
| `tools/usb-patch/reskin/reskin.sh` | Installs or removes the theme and audio library overrides (`libsetupviews`, `libcomwidgets`, `libcomviews`, `libapis`, and the EQ pair, which go in together or not at all). Checks the stock md5, the payload md5 and size, copies through a temp file, and only replaces or removes an nvm copy of `libapis` or `libcomviews` that it installed itself |
| `tools/reskin.py` | Builds the theme payloads from the command line (same engine as the patcher, `--accent` for the colour): recolours embedded UI images in place and patches `movs` colour constants. `tools/rcc_extract.py` lists/dumps the images, `tools/rcc_tree.py` dumps the resource path trees |
| `tools/usb-patch/wifi40/wifi40.sh` | HT40 patch with a health check and automatic undo if hostapd doesn't come up |
| `tools/sun_daynight.py` | Day/night by sunrise & sunset: list places, print a table, or build the `x3patch` payload (B + strings + C + sun) |
| `tools/apply_daynight.py` | Applies patch C to an installed patch-B payload (keeps its strings), writes `libinfomodule.so` + `.md5` |
| `tools/apply_filter_slope.py` | Applies patch D to an existing patch-B payload (keeps its strings) |
| `tools/build_payload.py` | Builds the payload: stock library + patch B + string tables → `libinfomodule.so`, `.md5`, `BUILD.txt` |
| `tools/strings/strtab.py` | Extracts and rebuilds the string tables (`extract` / `build` / `check`) |
| `tools/strings/overrides.json`, `tables_final.json` | Hand fixes, and the finished tables for all languages |
| `tools/jl_udfir.py` | Parse and verify the MCU image header and both CRCs |
| `tools/gotres.py`, `tools/annotate_strings.py` | Resolve GOT-relative symbol refs and PC-relative strings in Ghidra exports |

### Building and deploying the payload
```
python3 -I tools/build_payload.py <stock libinfomodule.so> tools/strings/tables_final.json <outdir>
```
Copy the three output files to `<stick>/x3patch/payload/`, set `<stick>/x3patch/mode` to `install`, plug
in, wait for `install: OK` in `x3patch/log.txt`, then do a full car off/on. The stock library comes from
the firmware, or from `<stick>/x3patch/stock/`, which `patch.sh` fills from the unit on first run.
Payloads are built from firmware so they are not committed.

## Roadmap (short form; details in [`ROADMAP.md`](ROADMAP.md))
1. Overnight test that Emperor survives a long off with patch B loaded.
2. Check on a unit what is still unverified: shuffle randomness (by listening), the EQ User curve
   (edit User, pick a preset, restart), DPS, a sunrise/sunset switch, and theme colours other than amber
   on the list highlight and home icons.
3. Review the language tables on the unit, and fix what is wrong in `tables_final.json`.
4. Emperor / Filter / Loudness / VBass are not saved when changed. Needs new code, so probably a shim library.
5. Screen brightness set at night above 16 doesn't survive a day cycle (FINDINGS 23, ROADMAP Bug 6).
6. More of the UI in the theme colour: radio and phone screens. Layout changes wait for a reflash route.
7. Optional: real 802.11ac for wireless AA by cross-building hostapd.
8. Tooling: `extract.py`, `repack.py` (only if a reflash route is needed), an ARM cross toolchain for shims.

## Environment
macOS host. Ghidra 12.2 headless (Java 25 or later, `JAVA_HOME=/opt/homebrew/opt/openjdk`), `brew install squashfs`, LLVM `objdump`
with `--triple=thumbv7-linux-gnueabi` for app code (the PLT is ARM). See `CLAUDE.md` for details.
