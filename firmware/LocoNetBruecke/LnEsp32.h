// SPDX-License-Identifier: MIT
// LocoNet für den ESP32-C3/C6 (arduino-esp32 3.x), ohne LocoNet.h.
// Portierung von PicoLocoNet (https://github.com/Boomer-54/PicoLocoNet):
// Die Bits macht der Hardware-UART, die Klasse kümmert sich um Frames,
// Prüfsumme, Busruhe, Kollisionserkennung über das Echo und Wiederholungen.
//
// Hardware: Pegelwandler, der den Pegel NICHT invertiert (wie Servoboard):
//   RX: LocoNet High -> GPIO High
//   TX: GPIO Low     -> LocoNet wird auf Masse gezogen
#pragma once
#include <Arduino.h>

#ifndef LN_RX_MAX
#define LN_RX_MAX 48  // längster Frame, der empfangen wird
#endif
#ifndef LN_TX_MAX
#define LN_TX_MAX 48  // längster Frame, der gesendet wird (Brücke: alles weiterreichen)
#endif
#ifndef LN_TXQ_SIZE
#define LN_TXQ_SIZE 24  // Plätze in der Sendewarteschlange
#endif

class LnEsp32 {
public:
  // uart = Serial1 (UART1 des ESP32-C3/C6), Pins frei wählbar über die GPIO-Matrix
  void begin(HardwareSerial &uart, uint8_t txPin, uint8_t rxPin);

  // Liest empfangene Bytes. true, wenn ein kompletter Frame mit gültiger
  // Prüfsumme bereitsteht, dann gelten frame() und length() bis zum nächsten Aufruf.
  // Eigene gesendete Frames tauchen hier nicht auf, das Echo liest service().
  bool receive();
  const uint8_t *frame() const { return _frame; }
  uint8_t length() const { return _frameLen; }

  // Stellt einen Frame in die Warteschlange. len zählt das Prüfsummenbyte mit,
  // die Prüfsumme wird hier eingesetzt. false = Warteschlange voll oder zu lang.
  bool send(const uint8_t *msg, uint8_t len);

  // Sendet höchstens einen Frame, wenn der Bus lange genug still war.
  // Muss wie receive() in jedem loop()-Durchlauf aufgerufen werden.
  void service();

  // Länge eines Frames aus Opcode und zweitem Byte, 0 = ungültig
  static uint8_t frameLength(const uint8_t *m);
  static uint8_t checksum(const uint8_t *m, uint8_t n);

  bool txPending() const { return _txHead != _txTail; }
  void clearTx() { _txTail = _txHead; }
  // Zähler für die Diagnose
  uint32_t txGivenUp() const { return _txGivenUp; }
  uint32_t txRetries() const { return _txRetries; }
  uint32_t txFull() const { return _txFull; }

private:
  struct TxMsg {
    uint8_t len;
    uint8_t tries;
    uint16_t waitUs;  // Busruhe vor dem nächsten Sendeversuch
    uint8_t b[LN_TX_MAX];
  };

  uint16_t backoffUs(uint8_t tries);
  void sendBreak();

  HardwareSerial *_uart = nullptr;
  uint8_t _uartNum = 1;
  uint8_t _rxPin = 0;
  uint32_t _rand = 1;  // Zustand des Zufallsgenerators für den Backoff
  uint32_t _lastRxUs = 0;
  uint8_t _frame[LN_RX_MAX];
  uint8_t _frameLen = 0;
  uint8_t _rxBuf[LN_RX_MAX];
  uint8_t _rxLen = 0, _rxNeed = 0;
  TxMsg _txq[LN_TXQ_SIZE];
  uint8_t _txHead = 0, _txTail = 0;
  uint32_t _txGivenUp = 0, _txRetries = 0, _txFull = 0;
};
