import sys
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, find, get
LIB = '/usr/share/kicad/symbols/'
_cache = {}

def libsym(libid):
    lib, name = libid.split(':')
    if lib not in _cache:
        _cache[lib] = {s[1]: s for s in find(parse(open(LIB + lib + '.kicad_sym').read()), 'symbol')}
    return _cache[lib][name], _cache[lib]

def pins(libid):
    s, lib = libsym(libid)
    ext = get(s, 'extends')
    body = lib[ext[1]] if ext else s
    out = []
    for u in find(body, 'symbol'):
        for p in find(u, 'pin'):
            at = get(p, 'at'); n = get(p, 'number')[1]; nm = get(p, 'name')[1]
            out.append((n, nm, float(at[1]), float(at[2]), int(float(at[3])) if len(at) > 3 else 0, p[1]))
    return out

if __name__ == '__main__':
    for l in sys.argv[1:]:
        print(l, [(n, nm, t) for n, nm, x, y, a, t in pins(l)])
