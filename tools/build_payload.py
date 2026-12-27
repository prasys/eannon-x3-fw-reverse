#!/usr/bin/env python3
# Build the x3patch payload: stock libinfomodule.so + patch B (Emperor restore, FINDINGS 9)
# + the finished UI string tables (FINDINGS 11/12).
#
#   build_payload.py <stock libinfomodule.so> <tables.json> <outdir> [--daynight] [--filter-slope]
#
# Supports both verified stock firmwares:
#   - X3_20250718 (Jul 2025, md5 f00b52a739bb333307ee9a841bd02369)
#   - X3_20250812 (Aug 12 2025 / 7047-XBB_UI02, md5 6a5ce057b32f19576dfd8b60645d3923)
#
# --daynight adds patch C (FINDINGS 15): loadSystemSettings no longer restores a saved night
# state on the RstMemory==0 path; it calls exec_dimmer_state(0xa5) so the live ILL decides.
# The code sits in the (dead with patch B) MCU-reset branch, so patch C requires patch B.
#
# --filter-slope adds patch D (FINDINGS 29): the restore path sets the default HPF/LPF slope (12)
# before DSPDataResume, so the boot filter sends are valid. Requires patch B.
#
# tables.json is tools/strings/tables_final.json: {lang: [417 strings]}. Only strings that
# differ from stock are written as overrides (nl has no table and is skipped). Writes
# <outdir>/libinfomodule.so, .md5, .stock_md5 and BUILD.txt, the layout x3patch/patch.sh expects.
import hashlib, json, os, subprocess, sys

STOCK_MD5 = 'f00b52a739bb333307ee9a841bd02369'
PATCHB_OFF, PATCHB_OLD, PATCHB_NEW = 0x41d2b, 0x80, 0xb8   # beq.w -> b.w

# Defaults (X3_20250718) kept for backwards-compatible imports (e.g. tools/apply_daynight.py)
BASE = 0x41eb0000
CAVE = 0x41ef1d2c                       # first insn after patch B's `b.w`: dead code
SITE = 0x41ef2024                       # blx systemDimmerState; blx exec_dimmer_state_only (8 bytes)
SITE_OLD = bytes.fromhex('f2f7e0eaf2f794ef')
PLT_SYSTEM_DIMMER_STATE = 0x41ee45e8
PLT_EXEC_DIMMER_STATE_ONLY = 0x41ee4f54
PLT_EXEC_DIMMER_STATE = 0x41ee54b8
CAVE_REGION_LEN = 24

FIRMWARES = {
    'f00b52a739bb333307ee9a841bd02369': {
        'name': 'X3_20250718',
        'base': 0x41eb0000,
        'patchb_off': 0x41d2b,
        'cave': 0x41ef1d2c,
        'site': 0x41ef2024,
        'site_old': bytes.fromhex('f2f7e0eaf2f794ef'),
        'plt_system_dimmer_state': 0x41ee45e8,
        'plt_exec_dimmer_state_only': 0x41ee4f54,
        'plt_exec_dimmer_state': 0x41ee54b8,
        'tables_va': 0x41f30280,
        'patchd_site': 0x41ef1fdc,
        'patchd_site_old': bytes.fromhex('f1f7c0ef'),
        'patchd_cave': 0x41ef1f18,
    },
    '6a5ce057b32f19576dfd8b60645d3923': {
        'name': 'X3_20250812',
        'base': 0x41eb0000,
        'patchb_off': 0x41d33,
        'cave': 0x41ef1d34,
        'site': 0x41ef202c,
        'site_old': bytes.fromhex('f2f7dceaf2f790ef'),
        'plt_system_dimmer_state': 0x41ee45e8,
        'plt_exec_dimmer_state_only': 0x41ee4f54,
        'plt_exec_dimmer_state': 0x41ee54b8,
        'tables_va': 0x41f30288,
        'patchd_site': 0x41ef1fe4,
        'patchd_site_old': bytes.fromhex('f1f7bcef'),
        'patchd_cave': 0x41ef1f20,
    },
}

HERE = os.path.dirname(os.path.abspath(__file__))
STRTAB = os.path.join(HERE, 'strings', 'strtab.py')


def thumb_call(pc, target, blx):
    # Thumb-2 BL (Thumb target) / BLX imm (ARM target, 4-aligned) at address pc
    base = (pc + 4) & ~3 if blx else pc + 4
    off = target - base
    assert -(1 << 24) <= off < (1 << 24) and off % (4 if blx else 2) == 0
    sgn = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = (~(i1 ^ sgn)) & 1, (~(i2 ^ sgn)) & 1
    hw1 = 0xf000 | sgn << 10 | (off >> 12) & 0x3ff
    hw2 = (0xc000 if blx else 0xd000) | j1 << 13 | j2 << 11 | (off >> 1) & 0x7ff
    return hw1.to_bytes(2, 'little') + hw2.to_bytes(2, 'little')


def detect_firmware_for_daynight(d):
    """Detect which supported firmware a patch-B binary belongs to before applying patch C."""
    for fw in FIRMWARES.values():
        so = fw['site'] - fw['base']
        if d[fw['patchb_off']] == PATCHB_NEW and bytes(d[so:so + 8]) == fw['site_old']:
            return fw
    raise AssertionError('not a supported patch-B payload (cannot locate patch C site)')


def patch_daynight(d, fw=None):
    """restore path: if the saved state is night, exec_dimmer_state(0xa5); else exec_dimmer_state_only as before"""
    if fw is None:
        fw = detect_firmware_for_daynight(d)
    c, o = fw['cave'], fw['cave'] - fw['base']
    assert d[fw['patchb_off']] == PATCHB_NEW, 'patch C needs patch B'
    code = bytearray()
    code += bytes.fromhex('08b5')                                                  # push {r3, lr}
    code += thumb_call(c + len(code), fw['plt_system_dimmer_state'], True)         # r0 = saved state 0xa5/0xa6
    code += bytes.fromhex('a628')                                                  # cmp r0, #0xa6
    code += bytes.fromhex('03d1')                                                  # bne +3 -> only
    code += bytes.fromhex('a520')                                                  # movs r0, #0xa5
    code += thumb_call(c + len(code), fw['plt_exec_dimmer_state'], True)           # night saved: go to day
    code += bytes.fromhex('08bd')                                                  # pop {r3, pc}
    code += thumb_call(c + len(code), fw['plt_exec_dimmer_state_only'], True)      # day saved: as stock
    code += bytes.fromhex('08bd')                                                  # pop {r3, pc}
    assert len(code) == CAVE_REGION_LEN, len(code)
    d[o:o + len(code)] = code
    so = fw['site'] - fw['base']
    assert bytes(d[so:so + 8]) == fw['site_old'], 'call site is not the stock bytes'
    d[so:so + 8] = thumb_call(fw['site'], fw['cave'], False) + bytes.fromhex('00bf00bf')  # bl cave; nop; nop


def thumb_b(pc, target):
    # Thumb-2 B.W: the BL encoding with bit 14 of the second halfword clear
    b = bytearray(thumb_call(pc, target, False))
    b[3] &= ~0x40
    return bytes(b)


PLT_FILTER_INFO_DEFAULT = 0x41ee5824     # SpeakerExec::FilterInfoSetting_ToDefault (both firmwares)
PLT_DSP_DATA_RESUME = 0x41ee3f60         # SetupExec::DSPDataResume


def patch_filter_slope(d, fw=None):
    """patch D: restore path calls FilterInfoSetting_ToDefault() (slope 12) before DSPDataResume()"""
    if fw is None:
        fw = next((f for f in FIRMWARES.values() if d[f['patchb_off']] == PATCHB_NEW and
                   bytes(d[f['patchd_site'] - f['base']:f['patchd_site'] - f['base'] + 4]) == f['patchd_site_old']), None)
        assert fw, 'not a supported patch-B payload without patch D'
    assert d[fw['patchb_off']] == PATCHB_NEW, 'patch D needs patch B'
    c, site, base = fw['patchd_cave'], fw['patchd_site'], fw['base']
    assert bytes(d[site - base:site - base + 4]) == fw['patchd_site_old'], 'call site is not the stock bytes'
    d[c - base:c - base + 12] = (thumb_call(c, PLT_FILTER_INFO_DEFAULT, True)
                                 + thumb_call(c + 4, PLT_DSP_DATA_RESUME, True) + thumb_b(c + 8, site + 4))
    d[site - base:site - base + 4] = thumb_b(site, c)
    return fw


def md5(b):
    return hashlib.md5(b).hexdigest()


def strtab(*a):
    subprocess.run([sys.executable, '-I', STRTAB, *a], check=True, stdout=subprocess.DEVNULL)


def main():
    daynight = '--daynight' in sys.argv
    slope = '--filter-slope' in sys.argv
    stock_p, tables_p, out = [a for a in sys.argv[1:] if not a.startswith('--')][:3]
    d = bytearray(open(stock_p, 'rb').read())
    in_md5 = md5(d)
    fw = FIRMWARES.get(in_md5)
    if fw is None:
        sys.exit('refusing: unsupported stock libinfomodule.so (%s)' % in_md5)
    assert d[fw['patchb_off']] == PATCHB_OLD
    d[fw['patchb_off']] = PATCHB_NEW
    os.makedirs(out, exist_ok=True)
    tmp = os.path.join(out, '.work')
    os.makedirs(tmp, exist_ok=True)
    pb, st, ov = (os.path.join(tmp, n) for n in ('patchB.so', 'stock.json', 'ov.json'))
    open(pb, 'wb').write(d)
    strtab('extract', stock_p, st)
    stock, want = json.load(open(st)), json.load(open(tables_p, encoding='utf-8'))
    over = {}
    for lang, tab in want.items():
        if not stock.get(lang):
            continue
        ch = {str(i): s for i, s in enumerate(tab) if s != stock[lang][i]}
        if ch:
            over[lang] = ch
    json.dump(over, open(ov, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    so = os.path.join(out, 'libinfomodule.so')
    strtab('build', pb, ov, so)    # strtab only accepts known builds, so patch C goes on afterwards
    if daynight or slope:
        e = bytearray(open(so, 'rb').read())
        if daynight:
            patch_daynight(e, fw)
        if slope:
            patch_filter_slope(e, fw)
        open(so, 'wb').write(e)
    h = md5(open(so, 'rb').read())
    open(so + '.md5', 'w').write(h + '\n')
    open(so + '.stock_md5', 'w').write(in_md5 + '\n')
    open(os.path.join(out, 'BUILD.txt'), 'w').write(
        'firmware %s\ninput   libinfomodule.so md5 %s\npatches emperor-restore%s%s\nstrings %s (%d languages)\n'
        'output  libinfomodule.so md5 %s, %d bytes\n' % (fw['name'], in_md5, ' daynight-ill' if daynight else '', ' filter-slope' if slope else '', os.path.basename(tables_p), len(over), h, os.path.getsize(so)))
    for n in os.listdir(tmp):
        os.remove(os.path.join(tmp, n))
    os.rmdir(tmp)
    print(h)


if __name__ == '__main__':
    main()
