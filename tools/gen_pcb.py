"""Erzeugt loconet-funk.kicad_pcb: Footprints aus der Netzliste des Schaltplans,
Platzierung aus PLACE unten, Umriss, Befestigungslöcher, Netzklassen.
Mit --route wird anschließend mit Freerouting entflochten und GND gegossen.
"""
import glob
import json
import os
import subprocess
import sys
import tempfile

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import find, get, parse  # noqa: E402

PROJECT = 'loconet-funk'
HERE = os.path.dirname(os.path.abspath(__file__))
PDIR = os.path.normpath(os.path.join(HERE, '..', PROJECT))
SCH = os.path.join(PDIR, PROJECT + '.kicad_sch')
PCB = os.path.join(PDIR, PROJECT + '.kicad_pcb')
PRO = os.path.join(PDIR, PROJECT + '.kicad_pro')
FPLIB = '/usr/share/kicad/footprints'
FREEROUTING = sorted(glob.glob(os.path.expanduser(
    '~/.local/share/kicad/*/3rdparty/plugins/app_freerouting_kicad-plugin/jar/freerouting-*.jar')))[-1]

# Platine: x 100..200, y 100..170 (100 x 70 mm)
X0, Y0, X1, Y1 = 100, 100, 200, 170
HOLES = [(104, 104), (196, 104), (104, 166), (196, 166)]

# Ref: (x, y, Drehung) – Position = Pad 1 des Footprints
PLACE = {
    # Versorgung (links)
    'J1': (114.5, 113, 0),      # Hohlbuchse, Öffnung nach links
    'J2': (106, 128, 270),      # MKDS, Einführung nach links
    'D1': (121, 104, 0),
    'F1': (122, 109, 0),
    'D2': (121, 117, 0),
    'C1': (118, 127, 0),
    'C2': (127, 123, 0),
    'C3': (128, 129, 0),
    'U1': (118, 140, 0),
    'C4': (130, 138, 0),
    'D3': (136, 130, 0),
    # Bedienung und Anzeigen (oben Mitte)
    'SW1': (139, 104, 0),
    'D4': (153, 104, 0),
    'D5': (153, 110, 0),
    'D11': (153, 116, 0),
    'R1': (159, 104, 0),
    'R2': (159, 110, 0),
    'R15': (159, 116, 0),
    # XIAO ESP32-C3 (oben rechts, USB an der Oberkante)
    'J3': (172, 102.5, 0),
    'J4': (187.24, 102.5, 0),
    # RailSync-Erkennung
    'D12': (138, 120, 0),
    'D13': (138, 124, 0),
    'R16': (186, 152, 0),
    'R17': (186, 157, 0),
    'C6': (186, 162, 0),
    # Bus-Master (rechts Mitte)
    'R12': (152, 127, 0),
    'R13': (164, 127, 0),
    'R18': (176, 127, 0),
    'R19': (188, 127, 0),
    'Q5': (153, 133, 0),
    'Q6': (160, 133, 0),
    'Q7': (172, 133, 0),
    'U2': (180, 133, 0),
    'F2': (187, 133, 0),
    'R20': (152, 140, 0),
    'R21': (164, 140, 0),
    'R14': (176, 140, 0),
    'D10': (188, 140, 0),
    'D14': (152, 146, 0),
    'D9': (166, 146, 0),
    'C5': (181, 146, 0),
    # LocoNet-Stufe (unten links)
    'R3': (103, 148, 0),
    'R4': (115, 148, 0),
    'R5': (127, 148, 0),
    'R6': (139, 148, 0),
    'Q1': (104, 154, 0),
    'Q2': (112, 154, 0),
    'Q3': (120, 154, 0),
    'Q4': (128, 154, 0),
    'D7': (134, 154, 0),
    'R7': (103, 160, 0),
    'R8': (115, 160, 0),
    'R9': (127, 160, 0),
    'R10': (109, 166, 0),
    'R11': (121, 166, 0),
    'D6': (133, 166, 0),
    # LocoNet-Buchsen (Unterkante, Öffnung nach unten)
    'J5': (150, 152.7, 0),
    'J6': (172, 152.7, 0),
}

# Referenztext relativ zum Footprint verschieben, damit nichts überlappt
REF_OFFSET = {
    'D4': (-3.5, 0), 'D5': (-3.5, 0), 'D11': (-3.5, 0),
    'J3': (0, 18.5), 'J4': (0, 18.5),
}

POWER_NETS = ['VIN', 'VIN_P', '+12V', 'GND', '+5V', 'XIAO_5V', '12V_SW',
              'RS_FEED', 'RS_P', 'RS_M', 'Q7_D']


def mm(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


def read_netlist():
    with tempfile.NamedTemporaryFile(suffix='.net', delete=False) as t:
        path = t.name
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '-o', path, SCH],
                   check=True, capture_output=True)
    n = parse(open(path).read())
    os.unlink(path)
    comps = []
    for c in find(get(n, 'components'), 'comp'):
        fp = get(c, 'footprint')
        if not fp or not fp[1]:
            continue
        comps.append({'ref': get(c, 'ref')[1], 'value': get(c, 'value')[1], 'fp': fp[1],
                      'uuid': get(c, 'tstamps')[1]})
    pads = {}
    for net in find(get(n, 'nets'), 'net'):
        name = get(net, 'name')[1]
        for node in find(net, 'node'):
            pads[(get(node, 'ref')[1], get(node, 'pin')[1])] = name
    return comps, pads


def netclasses(board):
    ns = board.GetDesignSettings().m_NetSettings
    d = ns.GetDefaultNetclass()
    d.SetTrackWidth(pcbnew.FromMM(0.4))
    d.SetClearance(pcbnew.FromMM(0.2))  # TO-92 im Dreieck: 0,23 mm zwischen den Pads
    d.SetViaDiameter(pcbnew.FromMM(0.8))
    d.SetViaDrill(pcbnew.FromMM(0.4))
    pw = pcbnew.NETCLASS('Power')
    pw.SetTrackWidth(pcbnew.FromMM(1.0))
    pw.SetClearance(pcbnew.FromMM(0.2))
    pw.SetViaDiameter(pcbnew.FromMM(1.0))
    pw.SetViaDrill(pcbnew.FromMM(0.5))
    ns.SetNetclass('Power', pw)
    for n in POWER_NETS:
        ns.SetNetclassPatternAssignment('/' + n, 'Power')

    # Gleiches in die Projektdatei, dort speichert KiCad die Netzklassen
    pro = json.load(open(PRO))
    s = pro.setdefault('net_settings', {})
    classes = [c for c in s.get('classes', []) if c.get('name') != 'Power']
    for c in classes:
        if c.get('name') == 'Default':
            c.update(track_width=0.4, clearance=0.2, via_diameter=0.8, via_drill=0.4)
    classes.append({'name': 'Power', 'priority': 0, 'track_width': 1.0, 'clearance': 0.2,
                    'via_diameter': 1.0, 'via_drill': 0.5, 'wire_width': 6, 'bus_width': 12,
                    'line_style': 0, 'pcb_color': 'rgba(0, 0, 0, 0.000)',
                    'schematic_color': 'rgba(0, 0, 0, 0.000)'})
    s['classes'] = classes
    s['netclass_patterns'] = [{'netclass': 'Power', 'pattern': '/' + n} for n in POWER_NETS]
    json.dump(pro, open(PRO, 'w'), indent=2)


def build():
    comps, pads = read_netlist()
    missing = [c['ref'] for c in comps if c['ref'] not in PLACE]
    if missing:
        raise SystemExit('keine Position für ' + ', '.join(missing))

    board = pcbnew.NewBoard(PCB)
    board.SetCopperLayerCount(2)
    netclasses(board)

    nets = {}
    for name in sorted(set(pads.values())):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        nets[name] = ni

    for c in comps:
        lib, name = c['fp'].split(':')
        f = pcbnew.FootprintLoad(os.path.join(FPLIB, lib + '.pretty'), name)
        f.SetFPID(pcbnew.LIB_ID(lib, name))
        f.SetReference(c['ref'])
        f.SetValue(c['value'])
        f.SetPath(pcbnew.KIID_PATH('/' + c['uuid']))
        x, y, rot = PLACE[c['ref']]
        f.SetPosition(mm(x, y))
        f.SetOrientationDegrees(rot)
        if c['ref'] in REF_OFFSET:
            dx, dy = REF_OFFSET[c['ref']]
            f.Reference().SetPosition(mm(x + dx, y + dy))
        for p in f.Pads():
            net = pads.get((c['ref'], p.GetNumber()))
            if net in nets:
                p.SetNet(nets[net])
            # RJ12: zwischen den engen Pads entstehen sonst Inseln mit nur einem Steg
            if c['ref'] in ('J5', 'J6') and net == '/GND':
                p.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
        board.Add(f)

    for i, (x, y) in enumerate(HOLES, 1):
        f = pcbnew.FootprintLoad(os.path.join(FPLIB, 'MountingHole.pretty'), 'MountingHole_3.2mm_M3')
        f.SetFPID(pcbnew.LIB_ID('MountingHole', 'MountingHole_3.2mm_M3'))
        f.SetReference('H%d' % i)
        f.SetPosition(mm(x, y))
        f.SetBoardOnly(True)
        f.Reference().SetVisible(False)
        board.Add(f)

    edge = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_RECTANGLE)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetStart(mm(X0, Y0))
    edge.SetEnd(mm(X1, Y1))
    edge.SetWidth(pcbnew.FromMM(0.1))
    board.Add(edge)

    txt = pcbnew.PCB_TEXT(board)
    txt.SetText('LocoNet-Funk\nRev. 0.1')
    txt.SetLayer(pcbnew.F_SilkS)
    txt.SetPosition(mm(143, 136))
    board.Add(txt)

    # 1 mm Rand ohne Leiterbahnen, Freerouting kennt den Randabstand sonst nicht
    for x0, y0, x1, y1 in ((X0, Y0, X1, Y0 + 1), (X0, Y1 - 1, X1, Y1),
                           (X0, Y0, X0 + 1, Y1), (X1 - 1, Y0, X1, Y1)):
        k = pcbnew.ZONE(board)
        k.SetIsRuleArea(True)
        k.SetLayerSet(pcbnew.LSET.AllCuMask())
        k.SetDoNotAllowTracks(True)
        k.SetDoNotAllowVias(True)
        k.SetDoNotAllowZoneFills(False)
        k.SetDoNotAllowPads(False)
        k.SetDoNotAllowFootprints(False)
        ol = k.Outline()
        ol.NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            ol.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        board.Add(k)

    board.Save(PCB)
    return board


def zones(board):
    for layer in (pcbnew.B_Cu,):  # wie beim Servoboard nur unten
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(board.FindNet('/GND'))
        z.SetLocalClearance(pcbnew.FromMM(0.4))
        z.SetMinThickness(pcbnew.FromMM(0.3))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(pcbnew.FromMM(0.4))
        z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.6))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        z.SetIsFilled(False)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in ((X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)):
            ol.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        board.Add(z)
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def route(board):
    tmp = tempfile.mkdtemp()
    dsn, ses = os.path.join(tmp, PROJECT + '.dsn'), os.path.join(tmp, PROJECT + '.ses')
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        raise SystemExit('DSN-Export fehlgeschlagen')
    subprocess.run(['java', '-jar', FREEROUTING, '-de', dsn, '-do', ses, '-mp', '40', '-mt', '1', '-l', 'de'],
                   check=True)
    if not pcbnew.ImportSpecctraSES(board, ses):
        raise SystemExit('SES-Import fehlgeschlagen')
    # Freerouting lässt gelegentlich offene Stummel stehen
    while True:
        board.BuildConnectivity()
        con = board.GetConnectivity()
        lose = [t for t in board.GetTracks()
                if t.Type() == pcbnew.PCB_TRACE_T and con.TestTrackEndpointDangling(t, False)]
        if not lose:
            break
        for t in lose:
            board.Remove(t)
    zones(board)
    board.Save(PCB)


if __name__ == '__main__':
    b = build()
    if '--route' in sys.argv:
        route(b)
    print('geschrieben:', PCB)
