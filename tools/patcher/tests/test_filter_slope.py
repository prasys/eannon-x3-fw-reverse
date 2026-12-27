"""Patch D (HPF/LPF slope at boot, FINDINGS 29): selection rules and builds from real stock libraries."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.patcher.core import sun_cave
from tools.patcher.core.firmware import FIRMWARES_BY_STOCK_MD5
from tools.patcher.core.patch_engine import PatchError, PatchSelection, SunConfig, build_libinfomodule
from tools.patcher.core.squashfs import load_stock_libinfomodule

_FW_DIRS = [_REPO_ROOT / "fw", Path("/Users/pradeesh/orca/projects/eanon-fw/fw")]
_JUL = next((p for d in _FW_DIRS for p in (d / "soc" / "ISPBOOOT.BIN", d / "X3_20250718.zip") if p.is_file()), None)
_AUG = _REPO_ROOT / "diag" / "issue6_round2" / "libinfomodule_aug2025.so"
_TABLES = _REPO_ROOT / "tools" / "strings" / "tables_final.json"


def _target(b: bytes, pc: int) -> tuple[str, int]:
    """Decode one Thumb-2 BL / BLX / B.W at pc, independently of the encoder."""
    h1, h2 = int.from_bytes(b[:2], "little"), int.from_bytes(b[2:4], "little")
    s, j1, j2 = h1 >> 10 & 1, h2 >> 13 & 1, h2 >> 11 & 1
    off = (s << 24) | ((1 - (j1 ^ s)) << 23) | ((1 - (j2 ^ s)) << 22) | (h1 & 0x3FF) << 12 | (h2 & 0x7FF) << 1
    off -= s << 25
    kind = {0xC000: "blx", 0xD000: "bl", 0x9000: "b"}[h2 & 0xD000]
    return kind, ((pc + 4) & ~3 if kind == "blx" else pc + 4) + off


class TestSelection(unittest.TestCase):
    def test_requires_patch_b(self) -> None:
        with self.assertRaises(PatchError):
            PatchSelection(emperor_restore=False, daynight_ill=False, filter_slope=True).validate()
        PatchSelection(filter_slope=True).validate()

    def test_off_by_default(self) -> None:
        self.assertFalse(PatchSelection().filter_slope)

    def test_cave_is_inside_the_dead_branch_after_the_sun_code(self) -> None:
        for fw in FIRMWARES_BY_STOCK_MD5.values():
            if fw.sun is not None:
                self.assertGreaterEqual(fw.patchd_cave, fw.sun.cave + len(sun_cave.CODE))
                self.assertEqual(fw.patchd_cave + 12, fw.sun.cave_end)


class _Build:
    src: Path

    def setUp(self) -> None:
        self.res = load_stock_libinfomodule(self.src)

    def _build(self, **kw):
        return build_libinfomodule(self.res.data, PatchSelection(**kw))

    def test_only_cave_and_site_change(self) -> None:
        a, b = self._build(), self._build(filter_slope=True)
        fw = b.firmware
        c, s = fw.patchd_cave - fw.base, fw.patchd_site - fw.base
        self.assertEqual(len(a.binary), len(b.binary))
        for i, (x, y) in enumerate(zip(a.binary, b.binary)):
            if x != y:
                self.assertTrue(c <= i < c + 12 or s <= i < s + 4, hex(i))
        self.assertIn("filter-slope", b.build_txt)

    def test_branches(self) -> None:
        b = self._build(filter_slope=True)
        fw, d = b.firmware, b.binary
        at = lambda va: _target(d[va - fw.base:va - fw.base + 4], va)
        self.assertEqual(at(fw.patchd_site), ("b", fw.patchd_cave))
        self.assertEqual(at(fw.patchd_cave), ("blx", fw.plt_filter_info_default))
        self.assertEqual(at(fw.patchd_cave + 4), ("blx", fw.plt_dsp_data_resume))
        self.assertEqual(at(fw.patchd_cave + 8), ("b", fw.patchd_site + 4))

    def test_cli_parity(self) -> None:
        want = self._build(filter_slope=True)
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "stock.so").write_bytes(self.res.data)
            run = lambda *a: subprocess.run([sys.executable, "-I", *map(str, a)], check=True, capture_output=True)
            tools = _REPO_ROOT / "tools"
            run(tools / "build_payload.py", t / "stock.so", _TABLES, t / "full", "--daynight", "--filter-slope")
            run(tools / "build_payload.py", t / "stock.so", _TABLES, t / "bc", "--daynight")
            run(tools / "apply_filter_slope.py", t / "bc" / "libinfomodule.so", t / "added")
            for n in ("full", "added"):
                self.assertEqual((t / n / "libinfomodule.so").read_bytes(), want.binary, n)
                self.assertEqual((t / n / "libinfomodule.so.md5").read_text().strip(), want.md5)
                self.assertEqual((t / n / "libinfomodule.so.stock_md5").read_text().strip(), want.stock_md5)


@unittest.skipIf(_JUL is None, "Local firmware (fw/soc/ISPBOOOT.BIN or fw/X3_20250718.zip) not present")
class TestJuly(_Build, unittest.TestCase):
    src = _JUL

    def test_with_sun(self) -> None:
        cfg = SunConfig("Berlin", 52.52, 13.40, 60, "eu", True)
        a = self._build(daynight_sun=True, sun=cfg)
        b = self._build(daynight_sun=True, sun=cfg, filter_slope=True)
        fw = b.firmware
        o = fw.sun.cave - fw.base
        n = len(sun_cave.CODE)
        self.assertEqual(a.binary[o:o + n], b.binary[o:o + n])


@unittest.skipUnless(_AUG.is_file(), "Aug 2025 libinfomodule not present")
class TestAugust(_Build, unittest.TestCase):
    src = _AUG


if __name__ == "__main__":
    unittest.main()
