// SPDX-License-Identifier: MIT
// LocoNet-Funkbrücke: verbindet zwei LocoNet-Abschnitte per ESP-NOW.
// Board: Seeed XIAO ESP32-C3 oder ESP32-C6 auf der Platine loconet-funk
// (beide Seiten gleich). In der Arduino-IDE das passende Board wählen,
// die Pins laufen über D1..D10 und stimmen damit für beide.
//
// - Jeder Frame vom eigenen Bus geht per Funk an das Partnerboard und wird dort
//   mit Busruhe, Kollisionserkennung und Wiederholung neu gesendet.
//   Frames, die wir selbst gesendet haben, liest LnEsp32::service() als Echo,
//   sie kommen also nicht zurück in den Funk (keine Schleifen).
// - Koppeln: Taster an beiden Boards 2 s halten. Der Partner wird im Flash gespeichert.
// - Bus-Master: Ein Board speist RailSync und die 15-mA-Stromquelle nur, wenn
//   bei ihm keine Zentrale zu sehen ist UND das Partnerboard meldet, dass es an
//   einer Zentrale hängt. So kann nie eine Zentrale gespeist werden, auch wenn
//   sie nach der Brücke eingeschaltet wird.
//
// Blaue LED: aus = nicht gekoppelt (kurzer Blitz alle 2 s), langsames Blinken =
// gekoppelt, aber keine Verbindung, an = Verbindung steht (flackert bei Verkehr),
// schnelles Blinken = Koppeln läuft. Gelbe LED (Hardware) = Board ist Bus-Master.
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <Preferences.h>
#include "LnEsp32.h"

// ---------- Pins (Schaltplan loconet-funk) ----------
//                                   C3 / C6
const uint8_t PIN_RS_SENSE = D1;  // GPIO3 / GPIO1, ADC: RailSync-Erkennung
const uint8_t PIN_LN_TX = D2;     // GPIO4 / GPIO2
const uint8_t PIN_LN_RX = D3;     // GPIO5 / GPIO21
const uint8_t PIN_MASTER = D4;    // GPIO6 / GPIO22, Netz RELAIS: Q5 -> Q6/Q7
const uint8_t PIN_LED = D5;       // GPIO7 / GPIO23, blaue LED
const uint8_t PIN_TASTER = D10;   // GPIO10 / GPIO18, „Koppeln“ gegen GND

// ---------- Einstellungen ----------
#define FUNK_KANAL 1            // muss auf beiden Boards gleich sein
#define RS_SCHWELLE_MV 300      // am ADC, entspricht ca. 3 V auf RailSync
#define KOPPELN_HALTEN_MS 2000
#define KOPPELN_DAUER_MS 30000
#define STATUS_INTERVALL_MS 500
#define VERBINDUNG_TIMEOUT_MS 2000
#define FUNK_VERSUCHE 3
#define EXTERNE_ANTENNE 1       // nur XIAO ESP32-C6: 1 = u.FL-Buchse, 0 = Keramikantenne
#define DEBUG 1

// ---------- Funkprotokoll ----------
// Paket: 'L' 'B' Typ Seq Daten...
enum : uint8_t { TYP_LN = 1, TYP_STATUS = 2, TYP_KOPPELN = 3 };
enum Rolle : uint8_t { SUCHE = 0, PASSIV = 1, MASTER = 2 };
const char *rolleName[] = { "Suche", "Passiv (Zentrale erkannt)", "Bus-Master" };

struct FunkPaket {
  uint8_t mac[6];
  uint8_t len;
  uint8_t d[4 + LN_RX_MAX];
};

const uint8_t BROADCAST[6] = { 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF };

LnEsp32 ln;
Preferences prefs;
QueueHandle_t funkRx;  // vom WiFi-Task an loop()

uint8_t partner[6];
bool gekoppelt = false;
bool koppeln = false;
uint32_t koppelnBis = 0;

Rolle rolle = SUCHE;
volatile Rolle partnerRolle = SUCHE;
uint32_t letzterStatusMs = 0;  // zuletzt Status vom Partner empfangen
uint8_t rxSeq = 0;
bool rxSeqGueltig = false;

// Sendewarteschlange für den Funk, immer nur ein Paket unterwegs
#define FUNK_TXQ 16
struct { uint8_t len; uint8_t d[4 + LN_RX_MAX]; } funkTxq[FUNK_TXQ];
uint8_t funkHead = 0, funkTail = 0, funkVersuche = 0;
uint8_t txSeq;
volatile bool funkUnterwegs = false;
volatile int8_t funkErgebnis = -1;  // -1 offen, 0 Fehler, 1 ok
uint32_t verkehrMs = 0;
uint32_t zFunkVerloren = 0, zLnZuFunk = 0, zFunkZuLn = 0;

// ===================== ESP-NOW =====================
void onSent(const esp_now_send_info_t *, esp_now_send_status_t status) {
  funkErgebnis = (status == ESP_NOW_SEND_SUCCESS) ? 1 : 0;
}

void onRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  if (len < 4 || len > (int)sizeof(FunkPaket::d) || data[0] != 'L' || data[1] != 'B') return;
  FunkPaket p;
  memcpy(p.mac, info->src_addr, 6);
  p.len = len;
  memcpy(p.d, data, len);
  xQueueSend(funkRx, &p, 0);
}

bool partnerHinzufuegen(const uint8_t *mac) {
  if (esp_now_is_peer_exist(mac)) return true;
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, mac, 6);
  peer.channel = FUNK_KANAL;
  peer.ifidx = WIFI_IF_STA;
  return esp_now_add_peer(&peer) == ESP_OK;
}

bool funkInQueue(uint8_t typ, const uint8_t *daten, uint8_t n) {
  uint8_t next = (funkHead + 1) % FUNK_TXQ;
  if (next == funkTail) return false;
  auto &e = funkTxq[funkHead];
  e.d[0] = 'L';
  e.d[1] = 'B';
  e.d[2] = typ;
  e.d[3] = (typ == TYP_LN) ? txSeq++ : 0;
  memcpy(e.d + 4, daten, n);
  e.len = 4 + n;
  funkHead = next;
  return true;
}

// Ein Paket nach dem anderen, damit die Reihenfolge auch bei Wiederholungen stimmt.
// Verluste zählen nur bei bestehender Verbindung, sonst zählt jeder Status,
// den wir schicken, während der Partner aus ist oder neu startet.
void funkService() {
  if (funkUnterwegs) {
    if (funkErgebnis < 0) return;
    funkUnterwegs = false;
    if (funkErgebnis == 1 || ++funkVersuche >= FUNK_VERSUCHE) {
      if (funkErgebnis != 1 && verbunden()) zFunkVerloren++;
      funkTail = (funkTail + 1) % FUNK_TXQ;
      funkVersuche = 0;
    }
  }
  if (funkTail == funkHead || !gekoppelt) return;
  auto &e = funkTxq[funkTail];
  funkErgebnis = -1;
  funkUnterwegs = true;
  if (esp_now_send(partner, e.d, e.len) != ESP_OK) {
    funkUnterwegs = false;
    funkTail = (funkTail + 1) % FUNK_TXQ;
    if (verbunden()) zFunkVerloren++;
  }
}

void sendeStatus() {
  uint8_t r = rolle;
  funkInQueue(TYP_STATUS, &r, 1);
}

// ===================== Koppeln =====================
void koppelnStarten() {
  koppeln = true;
  koppelnBis = millis() + KOPPELN_DAUER_MS;
  if (DEBUG) Serial.println("Koppeln: Partner gesucht ...");
}

void koppelnService() {
  static uint32_t letzt = 0;
  if (!koppeln) return;
  if ((int32_t)(millis() - koppelnBis) > 0) {
    koppeln = false;
    if (DEBUG) Serial.println("Koppeln beendet");
    return;
  }
  if (millis() - letzt >= 300) {  // Broadcast, nicht über die Queue
    letzt = millis();
    uint8_t p[4] = { 'L', 'B', TYP_KOPPELN, 0 };
    esp_now_send(BROADCAST, p, sizeof(p));
  }
}

void partnerSpeichern(const uint8_t *mac) {
  if (gekoppelt && memcmp(mac, partner, 6) == 0) return;
  if (gekoppelt && esp_now_is_peer_exist(partner)) esp_now_del_peer(partner);
  memcpy(partner, mac, 6);
  prefs.putBytes("partner", partner, 6);
  gekoppelt = partnerHinzufuegen(partner);
  rxSeqGueltig = false;
  // Noch 3 s weiter senden, damit auch der Partner unsere Anfrage hört
  koppelnBis = millis() + 3000;
  if (DEBUG) Serial.printf("Gekoppelt mit %02X:%02X:%02X:%02X:%02X:%02X\n",
                           mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
}

void tasterService() {
  static uint32_t gedruecktSeit = 0;
  static bool erledigt = false;
  if (digitalRead(PIN_TASTER) == LOW) {
    if (!gedruecktSeit) gedruecktSeit = millis() | 1;
    if (!erledigt && millis() - gedruecktSeit >= KOPPELN_HALTEN_MS) {
      erledigt = true;
      koppelnStarten();
    }
  } else {
    gedruecktSeit = 0;
    erledigt = false;
  }
}

// ===================== Empfangene Funkpakete =====================
void funkEmpfang() {
  FunkPaket p;
  while (xQueueReceive(funkRx, &p, 0) == pdTRUE) {
    uint8_t typ = p.d[2];
    if (typ == TYP_KOPPELN) {
      if (koppeln) partnerSpeichern(p.mac);
      continue;
    }
    if (!gekoppelt || memcmp(p.mac, partner, 6) != 0) continue;  // fremdes Board
    if (typ == TYP_STATUS && p.len >= 5) {
      partnerRolle = (Rolle)p.d[4];
      letzterStatusMs = millis();
    } else if (typ == TYP_LN) {
      // Doppelte Pakete (ACK verloren, Funk wiederholt) aussortieren
      if (rxSeqGueltig && p.d[3] == rxSeq) continue;
      rxSeq = p.d[3];
      rxSeqGueltig = true;
      uint8_t n = p.len - 4;
      if (n >= 2 && LnEsp32::frameLength(p.d + 4) == n) {
        if (ln.send(p.d + 4, n)) zFunkZuLn++;
        verkehrMs = millis();
      }
    }
  }
}

bool verbunden() {
  return gekoppelt && letzterStatusMs && millis() - letzterStatusMs < VERBINDUNG_TIMEOUT_MS;
}

// ===================== Bus-Master =====================
// Zentrale vor Ort: Spannung auf RailSync oder LOCONET wird hochgezogen
uint32_t lnHoch = 0, lnProben = 0;

void rolleService() {
  static uint32_t letzt = 0;
  if (gpio_get_level((gpio_num_t)PIN_LN_RX)) lnHoch++;
  lnProben++;
  if (millis() - letzt < 1000) return;
  letzt = millis();
  if (rolle == MASTER) return;  // bleibt bis zum Neustart

  uint32_t rsMv = analogReadMilliVolts(PIN_RS_SENSE);
  bool zentrale = rsMv > RS_SCHWELLE_MV || lnHoch * 2 > lnProben;
  lnHoch = lnProben = 0;

  Rolle neu = SUCHE;
  if (zentrale) neu = PASSIV;
  else if (verbunden() && partnerRolle == PASSIV) neu = MASTER;

  if (neu != rolle) {
    rolle = neu;
    digitalWrite(PIN_MASTER, rolle == MASTER ? HIGH : LOW);
    if (rolle == MASTER) ln.clearTx();  // alte Frames vom toten Bus verwerfen
    if (DEBUG) Serial.printf("Rolle: %s (RailSync %u mV)\n", rolleName[rolle], (unsigned)rsMv);
    sendeStatus();
  }
}

// ===================== LED =====================
void ledService() {
  uint32_t t = millis();
  bool an;
  if (koppeln) an = (t / 100) & 1;
  else if (!gekoppelt) an = (t % 2000) < 50;
  else if (!verbunden()) an = (t / 500) & 1;
  else an = !(t - verkehrMs < 30);
  digitalWrite(PIN_LED, an);
}

// ===================== Setup / Loop =====================
void setup() {
  pinMode(PIN_MASTER, OUTPUT);
  digitalWrite(PIN_MASTER, LOW);  // nie als Master starten
#ifdef WIFI_ANT_CONFIG
  // XIAO ESP32-C6: HF-Schalter zwischen Keramikantenne und u.FL-Buchse.
  // WIFI_ENABLE hat die Board-Variante schon auf LOW (HF-Schalter an) gesetzt.
  digitalWrite(WIFI_ANT_CONFIG, EXTERNE_ANTENNE ? HIGH : LOW);
#endif
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_TASTER, INPUT_PULLUP);
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_RS_SENSE, ADC_11db);
  Serial.begin(115200);

  ln.begin(Serial1, PIN_LN_TX, PIN_LN_RX);
  txSeq = esp_random();

  funkRx = xQueueCreate(16, sizeof(FunkPaket));
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_channel(FUNK_KANAL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW startet nicht");
    for (;;) delay(1000);
  }
  esp_now_register_send_cb(onSent);
  esp_now_register_recv_cb(onRecv);
  partnerHinzufuegen(BROADCAST);

  prefs.begin("lnfunk", false);
  if (prefs.getBytes("partner", partner, 6) == 6) gekoppelt = partnerHinzufuegen(partner);
  if (DEBUG) {
    Serial.printf("LocoNet-Funkbrücke, eigene MAC %s, %s\n", WiFi.macAddress().c_str(),
                  gekoppelt ? "gekoppelt" : "nicht gekoppelt (Taster 2 s halten)");
  }
}

void loop() {
  if (ln.receive()) {
    // Ohne Verbindung nichts sammeln, sonst kommen später alte Befehle an
    if (verbunden() && funkInQueue(TYP_LN, ln.frame(), ln.length())) zLnZuFunk++;
    verkehrMs = millis();
  }
  ln.service();
  funkEmpfang();
  funkService();
  tasterService();
  koppelnService();
  rolleService();
  ledService();

  static uint32_t letzterStatus = 0;
  if (gekoppelt && millis() - letzterStatus >= STATUS_INTERVALL_MS) {
    letzterStatus = millis();
    sendeStatus();
  }
  static uint32_t letzteDiag = 0;
  if (DEBUG && millis() - letzteDiag >= 10000) {
    letzteDiag = millis();
    Serial.printf("%s, Partner %s | LN->Funk %u, Funk->LN %u, Funk verloren %u, "
                  "LN aufgegeben %u, LN voll %u\n",
                  rolleName[rolle], verbunden() ? rolleName[partnerRolle] : "nicht erreichbar",
                  (unsigned)zLnZuFunk, (unsigned)zFunkZuLn, (unsigned)zFunkVerloren,
                  (unsigned)ln.txGivenUp(), (unsigned)ln.txFull());
  }
}
