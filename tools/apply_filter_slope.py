#!/usr/bin/env python3
# Apply patch D (HPF/LPF slope at boot, FINDINGS 28/29) to an existing x3patch payload that
# already has patch B, keeping its strings and other patches.
#
#   apply_filter_slope.py <in libinfomodule.so> <outdir>
#
# Writes <outdir>/libinfomodule.so, .md5 and .stock_md5 (what x3patch/patch.sh checks).
import hashlib, os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_payload as bp

src, out = sys.argv[1:3]
d = bytearray(open(src, 'rb').read())
orig = bytes(d)
fw = bp.patch_filter_slope(d)
stock = next(k for k, v in bp.FIRMWARES.items() if v is fw)
os.makedirs(out, exist_ok=True)
so = os.path.join(out, 'libinfomodule.so')
open(so, 'wb').write(d)
h = hashlib.md5(d).hexdigest()
open(so + '.md5', 'w', newline='\n').write(h + '\n')
open(so + '.stock_md5', 'w', newline='\n').write(stock + '\n')
print('fw     ', fw['name'])
print('in  md5', hashlib.md5(orig).hexdigest())
print('out md5', h, '(%d bytes changed)' % sum(a != b for a, b in zip(d, orig)))
