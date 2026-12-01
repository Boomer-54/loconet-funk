"""Minimaler S-Expression-Parser/-Writer für KiCad-Dateien."""
import re

_tok = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))')


class Sym(str):
    """Unquotiertes Atom (Schlüsselwort/Zahl)."""


def parse(text):
    stack, cur = [], []
    pos = 0
    while True:
        m = _tok.match(text, pos)
        if not m or m.end() == pos:
            break
        pos = m.end()
        o, c, s, a = m.groups()
        if o:
            stack.append(cur)
            cur = []
        elif c:
            done = cur
            cur = stack.pop()
            cur.append(done)
        elif s is not None:
            cur.append(s[1:-1].replace('\\"', '"').replace('\\\\', '\\'))
        else:
            cur.append(Sym(a))
    return cur[0]


def q(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'


def dump(e, ind=0):
    if not isinstance(e, list):
        return e if isinstance(e, Sym) else q(e)
    if all(not isinstance(x, list) for x in e):
        return '(' + ' '.join(dump(x) for x in e) + ')'
    head = []
    rest = []
    for i, x in enumerate(e):
        if isinstance(x, list):
            rest = e[i:]
            break
        head.append(dump(x))
    t = '\t' * (ind + 1)
    out = '(' + ' '.join(head)
    for x in rest:
        out += '\n' + t + dump(x, ind + 1)
    return out + '\n' + '\t' * ind + ')'


def find(e, key):
    return [x for x in e if isinstance(x, list) and x and x[0] == key]


def get(e, key):
    r = find(e, key)
    return r[0] if r else None
