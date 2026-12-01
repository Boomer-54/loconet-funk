"""Erzeugt loconet-funk.kicad_sch aus der Bauteilliste unten.

Verbindungen laufen über Netz-Labels direkt an den Pins (keine Drähte).
Nicht belegte Pins bekommen ein No-Connect-Kreuz.
"""
import copy
import math
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import Sym, dump, find, get, parse  # noqa: E402
from pins import libsym  # noqa: E402

PROJECT = 'loconet-funk'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', PROJECT, PROJECT + '.kicad_sch')

FP_R = 'Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal'
FP_TO92 = 'Package_TO_SOT_THT:TO-92'
FP_DO41 = 'Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal'
FP_DO35 = 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal'
FP_DO15 = 'Diode_THT:D_DO-15_P10.16mm_Horizontal'
FP_C = 'Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm'
FP_CP5 = 'Capacitor_THT:CP_Radial_D5.0mm_P2.00mm'
FP_CP8 = 'Capacitor_THT:CP_Radial_D8.0mm_P3.50mm'
FP_LED = 'LED_THT:LED_D3.0mm'
FP_RJ12 = 'Connector_RJ:RJ12_Amphenol_54601-x06_Horizontal'
FP_SOCK7 = 'Connector_PinSocket_2.54mm:PinSocket_1x07_P2.54mm_Vertical'

# (Ref, lib_id, Wert, Footprint, x, y, Drehung, {Pin: Netz})
PARTS = [
    # --- Versorgung 12 V -> 5 V ---------------------------------------
    ('J1', 'Connector:Barrel_Jack', '12V DC 5,5/2,1', 'Connector_BarrelJack:BarrelJack_Horizontal',
     30.48, 45.72, 0, {'1': 'VIN', '2': 'GND'}),
    ('J2', 'Connector:Screw_Terminal_01x02', '12V MKDS 5,08',
     'TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal',
     30.48, 63.5, 0, {'1': 'VIN', '2': 'GND'}),
    ('D1', 'Device:D_Schottky', '1N5819', FP_DO41, 76.2, 40.64, 180, {'2': 'VIN', '1': 'VIN_P'}),
    ('F1', 'Device:Polyfuse', '0ZRE0055FF', 'Fuse:Fuse_BelFuse_0ZRE0055FF_L14.0mm_W4.1mm',
     76.2, 50.8, 90, {'1': 'VIN_P', '2': '+12V'}),
    ('D2', 'Device:D_TVS', 'P6KE18CA', FP_DO15, 76.2, 60.96, 0, {'1': '+12V', '2': 'GND'}),
    ('C1', 'Device:C_Polarized', '100µF/25V', FP_CP8, 76.2, 71.12, 90, {'1': '+12V', '2': 'GND'}),
    ('C2', 'Device:C', '100nF', FP_C, 76.2, 81.28, 90, {'1': '+12V', '2': 'GND'}),
    ('U1', 'Regulator_Linear:LM7805_TO220', 'TSR 1-2450', 'Converter_DCDC:Converter_DCDC_TRACO_TSR-1_THT',
     121.92, 45.72, 0, {'1': '+12V', '2': 'GND', '3': '+5V'}),
    ('C3', 'Device:C_Polarized', '10µF/25V', FP_CP5, 121.92, 63.5, 90, {'1': '+12V', '2': 'GND'}),
    ('C4', 'Device:C_Polarized', '10µF/16V', FP_CP5, 121.92, 73.66, 90, {'1': '+5V', '2': 'GND'}),
    ('D3', 'Device:D_Schottky', '1N5819', FP_DO41, 121.92, 83.82, 180, {'2': '+5V', '1': 'XIAO_5V'}),
    ('R1', 'Device:R', '2k2', FP_R, 121.92, 93.98, 90, {'1': '+5V', '2': 'LED_PWR'}),
    ('D4', 'Device:LED', 'grün (Betrieb)', FP_LED, 121.92, 104.14, 180, {'2': 'LED_PWR', '1': 'GND'}),
    ('#FLG01', 'power:PWR_FLAG', 'PWR_FLAG', '', 40.64, 88.9, 0, {'1': '+12V'}),
    ('#FLG02', 'power:PWR_FLAG', 'PWR_FLAG', '', 40.64, 104.14, 0, {'1': 'GND'}),

    # --- XIAO ESP32-C3 ------------------------------------------------
    # J3 = linke Reihe D0..D6 (XIAO-Pin 1..7), J4 = rechte Reihe 5V..D7 (XIAO-Pin 14..8)
    ('J3', 'Connector:Conn_01x07_Socket', 'XIAO links (D0–D6)', FP_SOCK7, 177.8, 63.5, 0,
     {'1': None, '2': 'RS_SENSE', '3': 'LN_TX', '4': 'LN_RX', '5': 'RELAIS', '6': 'LED_STATUS', '7': None}),
    ('J4', 'Connector:Conn_01x07_Socket', 'XIAO rechts (5V–D7)', FP_SOCK7, 210.82, 63.5, 0,
     {'1': 'XIAO_5V', '2': 'GND', '3': '+3V3', '4': 'TASTER', '5': None, '6': None, '7': None}),
    ('SW1', 'Switch:SW_Push', 'Koppeln', 'Button_Switch_THT:SW_PUSH_6mm', 177.8, 93.98, 0,
     {'1': 'TASTER', '2': 'GND'}),
    ('R2', 'Device:R', '1k', FP_R, 228.6, 88.9, 90, {'1': 'LED_STATUS', '2': 'LED_ST_A'}),
    ('D5', 'Device:LED', 'blau (Status)', FP_LED, 228.6, 99.06, 180, {'2': 'LED_ST_A', '1': 'GND'}),

    # --- LocoNet-Schnittstelle (wie Servoboard) ------------------------
    ('R3', 'Device:R', '4k7', FP_R, 38.1, 152.4, 90, {'1': '+3V3', '2': 'LN_TX'}),
    ('R4', 'Device:R', '2k2', FP_R, 38.1, 162.56, 90, {'1': 'LN_TX', '2': 'Q1_B'}),
    ('Q1', 'Transistor_BJT:BC557', 'BC557', FP_TO92, 38.1, 182.88, 0, {'2': 'Q1_B', '3': '+3V3', '1': 'Q1_C'}),
    ('R5', 'Device:R', '1k', FP_R, 38.1, 203.2, 90, {'1': 'Q1_C', '2': 'Q2_B'}),
    ('R6', 'Device:R', '10k', FP_R, 38.1, 213.36, 90, {'1': 'Q2_B', '2': 'GND'}),
    ('Q2', 'Transistor_BJT:BC337', 'BC337', FP_TO92, 38.1, 233.68, 0, {'2': 'Q2_B', '1': 'Q2_C', '3': 'GND'}),
    ('D6', 'Device:D_Schottky', '1N5818', FP_DO41, 38.1, 254.0, 180, {'1': 'Q2_C', '2': 'LOCONET'}),
    ('R7', 'Device:R', '47k', FP_R, 91.44, 152.4, 90, {'1': 'LOCONET', '2': 'Q3_B'}),
    ('R8', 'Device:R', '10k', FP_R, 91.44, 162.56, 90, {'1': 'Q3_B', '2': 'GND'}),
    ('Q3', 'Transistor_BJT:BC337', 'BC337', FP_TO92, 91.44, 182.88, 0, {'2': 'Q3_B', '1': 'Q3_C', '3': 'GND'}),
    ('R9', 'Device:R', '10k', FP_R, 91.44, 203.2, 90, {'1': '+3V3', '2': 'Q3_C'}),
    ('R10', 'Device:R', '10k', FP_R, 91.44, 213.36, 90, {'1': 'Q3_C', '2': 'Q4_B'}),
    ('Q4', 'Transistor_BJT:BC337', 'BC337', FP_TO92, 91.44, 233.68, 0, {'2': 'Q4_B', '1': 'LN_RX', '3': 'GND'}),
    ('R11', 'Device:R', '10k', FP_R, 91.44, 254.0, 90, {'1': '+3V3', '2': 'LN_RX'}),
    ('D7', 'Device:D_TVS', 'P6KE18CA', FP_DO15, 144.78, 152.4, 0, {'2': 'LOCONET', '1': 'GND'}),
    ('J5', 'Connector:RJ12', 'LocoNet A', FP_RJ12, 144.78, 182.88, 0,
     {'1': 'RS_M', '2': 'GND', '3': 'LOCONET', '4': 'LOCONET', '5': 'GND', '6': 'RS_P'}),
    ('J6', 'Connector:RJ12', 'LocoNet B', FP_RJ12, 144.78, 223.52, 0,
     {'1': 'RS_M', '2': 'GND', '3': 'LOCONET', '4': 'LOCONET', '5': 'GND', '6': 'RS_P'}),

    # --- Bus-Master: RailSync 12 V + 15-mA-Quelle, per MOSFET ---------
    # Q5 zieht das Gate von Q6 (P-FET, High-Side) herunter -> 12V_SW.
    # 12V_SW steuert über R20/R21 Q7 (N-FET, Low-Side) für RailSync−.
    ('R12', 'Device:R', '1k', FP_R, 266.7, 60.96, 90, {'1': 'RELAIS', '2': 'Q5_B'}),
    ('R13', 'Device:R', '10k', FP_R, 266.7, 71.12, 90, {'1': 'Q5_B', '2': 'GND'}),
    ('Q5', 'Transistor_BJT:BC337', 'BC337', FP_TO92, 266.7, 91.44, 0,
     {'2': 'Q5_B', '1': 'Q5_C', '3': 'GND'}),
    ('R18', 'Device:R', '4k7', FP_R, 266.7, 111.76, 90, {'1': 'Q6_G', '2': 'Q5_C'}),
    ('R19', 'Device:R', '10k', FP_R, 266.7, 121.92, 90, {'1': '+12V', '2': 'Q6_G'}),
    ('Q6', 'Transistor_FET:IRF9540N', 'IRF9540N', 'Package_TO_SOT_THT:TO-220-3_Vertical', 312.42, 60.96, 0,
     {'1': 'Q6_G', '3': '+12V', '2': '12V_SW'}),
    ('R20', 'Device:R', '4k7', FP_R, 312.42, 81.28, 90, {'1': '12V_SW', '2': 'Q7_G'}),
    ('R21', 'Device:R', '10k', FP_R, 312.42, 91.44, 90, {'1': 'Q7_G', '2': 'GND'}),
    ('D14', 'Device:D_Schottky', '1N5819', FP_DO41, 312.42, 101.6, 180, {'2': 'RS_M', '1': 'Q7_D'}),
    ('Q7', 'Transistor_FET:BS170', 'BS170', FP_TO92, 312.42, 121.92, 0,
     {'2': 'Q7_G', '1': 'Q7_D', '3': 'GND'}),
    ('D9', 'Device:D_Schottky', '1N5819', FP_DO41, 337.82, 101.6, 180, {'2': '12V_SW', '1': 'RS_FEED'}),
    ('F2', 'Device:Polyfuse', '0ZRE0025FF', 'Fuse:Fuse_BelFuse_0ZRE0025FF_L9.6mm_W3.8mm',
     337.82, 111.76, 90, {'1': 'RS_FEED', '2': 'RS_P'}),
    ('U2', 'Regulator_Linear:LM317L_TO92', 'LM317L', FP_TO92, 337.82, 132.08, 0,
     {'3': '12V_SW', '2': 'U2_OUT', '1': 'LN_SRC'}),
    ('R14', 'Device:R', '82R (15 mA)', FP_R, 337.82, 152.4, 90, {'1': 'U2_OUT', '2': 'LN_SRC'}),
    ('D10', 'Device:D', '1N4148', FP_DO35, 337.82, 162.56, 180, {'2': 'LN_SRC', '1': 'LOCONET'}),
    ('C5', 'Device:C', '100nF', FP_C, 337.82, 172.72, 90, {'1': '12V_SW', '2': 'GND'}),
    ('R15', 'Device:R', '4k7', FP_R, 386.08, 101.6, 90, {'1': '12V_SW', '2': 'LED_M'}),
    ('D11', 'Device:LED', 'gelb (Master)', FP_LED, 386.08, 111.76, 180, {'2': 'LED_M', '1': 'GND'}),
    ('#FLG03', 'power:PWR_FLAG', 'PWR_FLAG', '', 386.08, 132.08, 0, {'1': '12V_SW'}),

    # --- RailSync-Erkennung --------------------------------------------
    ('D12', 'Device:D', '1N4148', FP_DO35, 287.02, 213.36, 180, {'2': 'RS_P', '1': 'RS_DET'}),
    ('D13', 'Device:D', '1N4148', FP_DO35, 287.02, 223.52, 180, {'2': 'RS_M', '1': 'RS_DET'}),
    ('R16', 'Device:R', '100k', FP_R, 337.82, 213.36, 90, {'1': 'RS_DET', '2': 'RS_SENSE'}),
    ('R17', 'Device:R', '15k', FP_R, 337.82, 223.52, 90, {'1': 'RS_SENSE', '2': 'GND'}),
    ('C6', 'Device:C', '100nF', FP_C, 337.82, 233.68, 90, {'1': 'RS_SENSE', '2': 'GND'}),
]

TEXTS = [
    (20.32, 25.4, 2.54, 'Versorgung 12 V → 5 V'),
    (160.02, 25.4, 2.54, 'Seeed XIAO ESP32-C3 (gesockelt)'),
    (160.02, 33.02, 1.27,
     'D1/GPIO3 = RS_SENSE (ADC1)   D2/GPIO4 = LN_TX   D3/GPIO5 = LN_RX\n'
     'D4/GPIO6 = RELAIS   D5/GPIO7 = LED_STATUS   D10/GPIO10 = TASTER\n'
     'Frei lassen: D0/GPIO2, D8/GPIO8, D9/GPIO9 (Strapping), D6/D7 (UART0, Boot-Ausgabe)'),
    (20.32, 134.62, 2.54, 'LocoNet-Schnittstelle (wie Servoboard, 3,3-V-Logik, nicht invertiert)'),
    (254.0, 25.4, 2.54, 'Bus-Master – nur am entfernten Abschnitt aktiv'),
    (254.0, 40.64, 1.27,
     'RELAIS high: Q5 → Q6 (P-FET) legt 12 V auf 12V_SW → RailSync+ (Pin 6, über D9/F2).\n'
     '12V_SW schaltet über R20/R21 Q7 (N-FET) ein → RailSync− (Pin 1, über D14) auf GND,\n'
     'und speist die 15-mA-Stromquelle U2/R14 → D10 → LOCONET.\n'
     'RELAIS low (auch beim Booten, R13) = Board hängt an der Zentrale, nichts wird eingespeist.\n'
     'D9/D14 sperren die Body-Dioden, D10 sperrt Rückspeisung in U2.'),
    (254.0, 190.5, 2.54, 'RailSync-Erkennung'),
    (254.0, 198.12, 1.27,
     'Beim Start mit Q6 aus: liegt Spannung auf RailSync (Zentrale/Booster)\n'
     'oder ist LOCONET bereits hochgezogen → Q6/Q7 bleiben aus.\n'
     'Sonst schaltet die Firmware Q6/Q7 ein (entfernter Abschnitt).'),
]


def uid():
    return str(uuid.uuid4())


def rot(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def r2(v):
    return Sym('%g' % round(v, 4))


def font(size=1.27, justify=None, hide=False):
    eff = [Sym('effects'), [Sym('font'), [Sym('size'), r2(size), r2(size)]]]
    if justify:
        eff.append([Sym('justify')] + [Sym(j) for j in justify.split()])
    if hide:
        eff.append([Sym('hide'), Sym('yes')])
    return eff


# Von KiCad selbst aufgelöste Symbole (extends) aus dem Servoboard übernehmen
_SERVO = os.path.expanduser('~/kicad/loconet-pico/loconet-pico/loconet-pico.kicad_sch')
_FLAT = {x[1]: x for x in find(get(parse(open(_SERVO).read()), 'lib_symbols'), 'symbol')} \
    if os.path.exists(_SERVO) else {}


def embedded(libid):
    """Symbol für lib_symbols: umbenannt, 'extends' aufgelöst."""
    if libid in _FLAT:
        return copy.deepcopy(_FLAT[libid])
    s, lib = libsym(libid)
    name = libid.split(':')[1]
    s = copy.deepcopy(s)
    s[1] = libid
    ext = get(s, 'extends')
    if ext:
        base = lib[ext[1]]
        s.remove(ext)
        have = {x[0] for x in s if isinstance(x, list)}
        idx = 2
        for x in base[2:]:
            if isinstance(x, list) and x[0] not in have and x[0] != 'symbol':
                s.insert(idx, copy.deepcopy(x))
                idx += 1
        for u in find(base, 'symbol'):
            u = copy.deepcopy(u)
            u[1] = name + u[1][len(ext[1]):]
            s.append(u)
    return s


def lib_pins(libid):
    s, lib = libsym(libid)
    ext = get(s, 'extends')
    body = lib[ext[1]] if ext else s
    for u in find(body, 'symbol'):
        for p in find(u, 'pin'):
            at = get(p, 'at')
            yield get(p, 'number')[1], float(at[1]), float(at[2]), int(float(at[3]))


def build():
    root = uid()
    sch = [Sym('kicad_sch'), [Sym('version'), Sym('20260306')], [Sym('generator'), 'eeschema'],
           [Sym('generator_version'), '10.0'], [Sym('uuid'), root], [Sym('paper'), 'A3'],
           [Sym('title_block'), [Sym('title'), 'LocoNet-Funkbrücke (ESP-NOW)'],
            [Sym('rev'), '0.1'], [Sym('company'), 'Boomer-54']]]
    libs = [Sym('lib_symbols')]
    seen = []
    for p in PARTS:
        if p[1] not in seen:
            seen.append(p[1])
            libs.append(embedded(p[1]))
    sch.append(libs)

    items = []
    for ref, libid, value, fp, x, y, srot, nets in PARTS:
        s, _ = libsym(libid)
        props = {pp[1]: pp for pp in find(s, 'property')}
        all_pins = list(lib_pins(libid))
        unknown = set(nets) - {n for n, *_ in all_pins}
        if unknown:
            raise SystemExit('%s: unbekannte Pins %s' % (ref, unknown))

        inst = [Sym('symbol'), [Sym('lib_id'), libid], [Sym('at'), r2(x), r2(y), r2(srot)],
                [Sym('unit'), Sym('1')], [Sym('exclude_from_sim'), Sym('no')],
                [Sym('in_bom'), Sym('no' if ref.startswith('#') else 'yes')],
                [Sym('on_board'), Sym('no' if ref.startswith('#') else 'yes')],
                [Sym('dnp'), Sym('no')], [Sym('uuid'), uid()]]
        for key, val in (('Reference', ref), ('Value', value), ('Footprint', fp), ('Datasheet', '')):
            lp = props.get(key)
            hide = key in ('Footprint', 'Datasheet') or ref.startswith('#') and key == 'Reference'
            if srot == 0 and lp is not None:
                at = get(lp, 'at')
                px, py, pa = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0
                eff = get(lp, 'effects')
                j = get(eff, 'justify') if eff else None
                e = font(justify=' '.join(j[1:]) if j else None, hide=hide)
                pos = [Sym('at'), r2(x + px), r2(y - py), r2(pa)]
            else:
                # Feldwinkel zählt relativ zur Symboldrehung -> waagrecht lesbar
                dy = {'Reference': -3.302, 'Value': 3.302}.get(key, 0)
                e = font(hide=hide)
                pos = [Sym('at'), r2(x), r2(y + dy), r2(90 if srot in (90, 270) else 0)]
            inst.append([Sym('property'), key, val, pos, e])
        for n, *_ in all_pins:
            inst.append([Sym('pin'), n, [Sym('uuid'), uid()]])
        inst.append([Sym('instances'), [Sym('project'), PROJECT,
                     [Sym('path'), '/' + root, [Sym('reference'), ref], [Sym('unit'), Sym('1')]]]])
        items.append(inst)

        for n, px, py, pa in all_pins:
            rx, ry = rot(px, py, srot)
            ax, ay = x + rx, y - ry
            if n not in nets or nets[n] is None:
                items.append([Sym('no_connect'), [Sym('at'), r2(ax), r2(ay)], [Sym('uuid'), uid()]])
                continue
            la = (pa + srot + 180) % 360
            just = 'left bottom' if la in (0, 90) else 'right bottom'
            items.append([Sym('label'), nets[n], [Sym('at'), r2(ax), r2(ay), r2(la)],
                          font(justify=just), [Sym('uuid'), uid()]])

    for x, y, size, t in TEXTS:
        items.append([Sym('text'), t, [Sym('exclude_from_sim'), Sym('no')],
                      [Sym('at'), r2(x), r2(y), r2(0)], font(size, 'left bottom'), [Sym('uuid'), uid()]])

    sch.extend(items)
    sch.append([Sym('sheet_instances'), [Sym('path'), '/', [Sym('page'), '1']]])
    sch.append([Sym('embedded_fonts'), Sym('no')])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w') as f:
        f.write(dump(sch) + '\n')
    print('geschrieben:', os.path.normpath(OUT))


if __name__ == '__main__':
    build()
