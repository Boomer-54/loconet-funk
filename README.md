# LocoNet-Funkbrücke (ESP-NOW)

Verbindet zwei LocoNet-Abschnitte drahtlos. Zwei identische Boards mit
Seeed XIAO ESP32-C3 oder ESP32-C6 (gesockelt, gleiche Pinbelegung) sprechen per
ESP-NOW miteinander – ohne Router. C3 und C6 lassen sich auch mischen.
Das KiCad-Projekt liegt in [`loconet-funk/`](loconet-funk/).

![Bestückte Funkbrücke Rev. 0.2 mit XIAO ESP32-C6](bilder/funkbruecke.jpg)

*Bestückte Platine Rev. 0.2 mit XIAO ESP32-C6.*

Stand: Rev. 0.2 gefertigt, aufgebaut und mit zwei XIAO ESP32-C6 in Betrieb
an einer YaMoRC YD7001 mit Rocrail. LocoNet läuft in beide Richtungen über Funk:
Rückmelder am entfernten Abschnitt werden erkannt, ihre Belegtmeldungen kommen
an der Zentrale an. Die Platinen hat [Fischer Leiterplatten](https://www.pcb-supermarkt.de)
(pcb-supermarkt.de) ohne Probleme gefertigt. Die Fertigungsdaten liegen in
[`loconet-funk/production/`](loconet-funk/production/): `loconet-funk.zip` mit
Gerber und Bohrdaten, dazu Stückliste und Bestückungsliste vom Fabrication Toolkit.

Vorher wurde die Firmware mit einem [Servoboard](https://github.com/Boomer-54/loconet-pico)
ohne Pico als LocoNet-Stufe getestet. Pinübersicht des XIAO mit den Funktionen:
[`xiao_esp32-c3-c6_pinout`](xiao_esp32-c3-c6_pinout).

## Prinzip

- Jedes Board ist ein vollwertiger LocoNet-Teilnehmer: Paket empfangen,
  per Funk weitergeben, auf der anderen Seite mit Backoff/Kollisionserkennung neu senden.
- Dasselbe Board erkennt beim Start, ob es an der Zentrale hängt oder am entfernten Abschnitt.
  Nur am entfernten Abschnitt schaltet es per MOSFET die Bus-Versorgung zu.

## Versorgung

12 V DC über Hohlbuchse J1 (5,5/2,1) oder Klemme J2 (MKDS 5,08), Netzteil 1 A.
D1 Verpolschutz, F1 PTC-Sicherung PFRA.050 (0,5 A), D2 TVS. TRACO TSR 1-2450 macht 5 V für den XIAO
(über D3, damit USB nicht zurückspeist). Die LocoNet-Stufe hängt am 3V3-Ausgang des XIAO.

## LocoNet-Anbindung

Gleiche Stufe wie beim [Servoboard](../loconet-pico): 3,3-V-Logik, nicht invertiert,
Last am Bus ≥ 47 kΩ.

## Bus-Master (entfernter Abschnitt)

| RJ12 | Signal | Quelle bei RELAIS = high |
|---|---|---|
| 6 | RailSync + | 12 V über Q6 (IRF9540N), D9 und F2 (PFRA.050, 0,5 A) |
| 1 | RailSync − | GND über D14 und Q7 (IRLZ34N) |
| 3, 4 | LocoNet | 15-mA-Stromquelle LM317L + 82 Ω über D10 |

Q5 zieht das Gate von Q6 über R18/R19 auf ca. −8 V (Vgs), 12V_SW schaltet über R20/R21 Q7 mit.
D9 und D14 sperren die Body-Dioden der MOSFETs, D10 sperrt Rückspeisung in U2,
wenn das Board an der Zentrale hängt. R13 hält beim Booten alles aus.
Gelbe LED D11 zeigt den Master-Betrieb an.

## RailSync-Erkennung

D12/D13 + R16/R17 + C6 an GPIO3 (ADC). Liegt beim Start (Q6 aus) Spannung auf RailSync
oder ist LOCONET schon hochgezogen, bleiben Q6/Q7 aus.

## XIAO-Belegung

| Pin | GPIO | Funktion |
|---|---|---|
| D1 | 3 | RS_SENSE (ADC1) |
| D2 | 4 | LN_TX |
| D3 | 5 | LN_RX |
| D4 | 6 | RELAIS (Bus-Master über Q5/Q6/Q7) |
| D5 | 7 | LED_STATUS (blau) |
| D10 | 10 | TASTER „Koppeln“ |

Frei: D0/GPIO2, D8/GPIO8, D9/GPIO9 (Strapping-Pins) und D6/D7 (UART0, Boot-Ausgabe).

## Firmware

[`firmware/LocoNetBruecke/`](firmware/LocoNetBruecke/), Arduino-IDE mit esp32-Core 3.x,
Board „XIAO_ESP32C3“ bzw. „XIAO_ESP32C6“. Beide Boards bekommen dieselbe Firmware.
Beim C6 schaltet `EXTERNE_ANTENNE` zwischen u.FL-Buchse (1) und Keramikantenne (0).

- `LnEsp32.*`: LocoNet-Schicht, portiert von [PicoLocoNet](https://github.com/Boomer-54/PicoLocoNet)
  (UART1 auf GPIO4/5, Busruhe, Echo-Kollisionserkennung, BREAK, Wiederholungen).
  Frames bis 48 Byte, damit die Brücke alles weiterreicht.
- Eigene Frames liest `service()` als Echo, sie gehen nicht zurück in den Funk.
- Funk: ESP-NOW auf Kanal 1, ein Paket nach dem anderen (Reihenfolge bleibt), bis zu
  3 Wiederholungen, doppelte Pakete werden über eine Sequenznummer aussortiert.
- **Koppeln:** Taster an beiden Boards 2 s halten (blaue LED blinkt schnell).
  Der Partner wird im Flash gespeichert.
- **Bus-Master:** Ein Board schaltet RailSync und Stromquelle nur ein, wenn bei ihm keine
  Zentrale zu sehen ist **und** der Partner meldet, dass er an einer Zentrale hängt.
  Wird die Zentrale erst nach der Brücke eingeschaltet, speist deshalb keine Seite in sie ein.
- Diagnose alle 10 s auf der USB-Konsole (115200 Baud).

| Blaue LED | Bedeutung |
|---|---|
| kurzer Blitz alle 2 s | nicht gekoppelt |
| langsam blinkend | gekoppelt, Partner nicht erreichbar |
| an, flackert bei Verkehr | Verbindung steht |
| schnell blinkend | Koppeln läuft |

Gelbe LED: Board ist Bus-Master (direkt von 12V_SW).

## Layout

100 × 70 mm, 2 Lagen, nur THT, vier M3-Löcher. Leiterbahnen 0,4 mm, Versorgung
und RailSync 1,0 mm, GND-Fläche auf der Unterseite (wie beim Servoboard).

- Links: Hohlbuchse J1 und Klemme J2, Versorgung
- Unten: LocoNet-Buchsen J5/J6, LocoNet-Stufe
- Oben rechts: XIAO, USB-C an der Oberkante (zum Flashen im eingebauten Zustand)
- Rechts Mitte: Bus-Master (Q5–Q7, LM317L), daneben RailSync-Erkennung

Transistoren und LM317L im Footprint TO-92L_HandSolder (größere Pads zum Löten),
Q6/Q7 im TO-220. Footprint der PTC-Sicherungen (Schurter PFRA, Raster 5,1 mm) in der
Projektbibliothek `loconet-funk/loconet-funk.pretty`.

Prüfen:

```bash
kicad-cli pcb drc --schematic-parity --refill-zones loconet-funk/loconet-funk.kicad_pcb
```

## Skripte in `tools/`

`gen_sch.py` und `gen_pcb.py` haben den ersten Entwurf von Schaltplan und Layout erzeugt.
Seitdem wird in KiCad weitergearbeitet. **Nicht mehr ausführen**, sie würden die
Änderungen überschreiben.
