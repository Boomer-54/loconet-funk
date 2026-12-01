// SPDX-License-Identifier: MIT
#include "LnEsp32.h"
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_random.h"

// 1 Bit = 60 us bei 16666 Baud
#define LN_BAUD 16666
#define LN_BIT_US 60
#define LN_IDLE_US 1560     // CD-Backoff 20 Bit + Prioritätsverzögerung 6 Bit
#define LN_ECHO_TIMEOUT_US 3000
#define LN_TX_TRIES 8
#define LN_BREAK_US 900     // BREAK nach einer Kollision: 15 Bit LOW

void LnEsp32::begin(HardwareSerial &uart, uint8_t txPin, uint8_t rxPin) {
  _uart = &uart;
  _uartNum = (&uart == &Serial1) ? UART_NUM_1 : UART_NUM_0;
  _rxPin = rxPin;
  _rand = esp_random() | 1;
  _uart->begin(LN_BAUD, SERIAL_8N1, rxPin, txPin);
  // Jedes Byte sofort in den Ringpuffer, sonst kommt das Echo zu spät
  _uart->setRxFIFOFull(1);
  _lastRxUs = micros();
}

uint8_t LnEsp32::checksum(const uint8_t *m, uint8_t n) {
  uint8_t c = 0xFF;
  for (uint8_t i = 0; i < n; i++) c ^= m[i];
  return c;
}

uint8_t LnEsp32::frameLength(const uint8_t *m) {
  switch ((m[0] >> 5) & 3) {
    case 0: return 2;
    case 1: return 4;
    case 2: return 6;
    default: return (m[1] >= 3 && m[1] <= LN_RX_MAX) ? m[1] : 0;
  }
}

// ===================== Empfangen =====================
bool LnEsp32::receive() {
  while (_uart->available()) {
    uint8_t b = _uart->read();
    _lastRxUs = micros();
    if (b & 0x80) {
      _rxLen = 0;
      _rxNeed = 0;
    }  // Opcode: neuer Frame
    else if (_rxLen == 0)
      continue;  // Datenbyte ohne Opcode
    if (_rxLen >= sizeof(_rxBuf)) {
      _rxLen = 0;
      continue;
    }
    _rxBuf[_rxLen++] = b;
    if (_rxLen == 1) {
      switch ((b >> 5) & 3) {
        case 0: _rxNeed = 2; break;
        case 1: _rxNeed = 4; break;
        case 2: _rxNeed = 6; break;
        default: _rxNeed = 0;  // variable Länge, steht in Byte 2
      }
    } else if (_rxLen == 2 && _rxNeed == 0) {
      _rxNeed = b;
      if (_rxNeed < 3 || _rxNeed > sizeof(_rxBuf)) {
        _rxLen = 0;
        continue;
      }
    }
    if (_rxNeed && _rxLen == _rxNeed) {
      uint8_t n = _rxNeed;
      _rxLen = 0;
      if (checksum(_rxBuf, n - 1) == _rxBuf[n - 1]) {
        memcpy(_frame, _rxBuf, n);
        _frameLen = n;
        return true;
      }
    }
  }
  return false;
}

// ===================== Senden (Warteschlange) =====================
// Busruhe vor dem Senden: LN_IDLE_US plus eine zufällige Zahl Bitzeiten, damit
// zwei Module, die auf denselben Broadcast antworten, nicht dauernd kollidieren.
uint16_t LnEsp32::backoffUs(uint8_t tries) {
  _rand ^= _rand << 13;  // xorshift32
  _rand ^= _rand >> 17;
  _rand ^= _rand << 5;
  return LN_IDLE_US + LN_BIT_US * (_rand % (tries ? 64 : 16));
}

// BREAK: TX kurz invertieren, damit die Leitung 15 Bit lang LOW ist
void LnEsp32::sendBreak() {
  uart_set_line_inverse((uart_port_t)_uartNum, UART_SIGNAL_TXD_INV);
  delayMicroseconds(LN_BREAK_US);
  uart_set_line_inverse((uart_port_t)_uartNum, UART_SIGNAL_INV_DISABLE);
  delayMicroseconds(200);
}

bool LnEsp32::send(const uint8_t *msg, uint8_t len) {
  uint8_t next = (_txHead + 1) % LN_TXQ_SIZE;
  if (len < 2 || len > LN_TX_MAX) return false;
  if (next == _txTail) {
    _txFull++;
    return false;
  }
  TxMsg &m = _txq[_txHead];
  memcpy(m.b, msg, len - 1);
  m.b[len - 1] = checksum(m.b, len - 1);
  m.len = len;
  m.tries = 0;
  m.waitUs = backoffUs(0);
  _txHead = next;
  return true;
}

void LnEsp32::service() {
  if (_txHead == _txTail) return;
  TxMsg &m = _txq[_txTail];
  // Der UART meldet ein Byte erst nach dem Stoppbit. Ein Startbit, das gerade
  // läuft (Leitung LOW), zählt deshalb auch schon als Busbelegung.
  if (!gpio_get_level((gpio_num_t)_rxPin)) _lastRxUs = micros();
  if (micros() - _lastRxUs < m.waitUs) return;

  bool ok = true;
  for (uint8_t i = 0; i < m.len && ok; i++) {
    _uart->write(m.b[i]);
    uint32_t t = micros();
    while (!_uart->available()) {
      if (micros() - t > LN_ECHO_TIMEOUT_US) {
        ok = false;
        break;
      }  // kein Echo
    }
    if (ok) {
      if (_uart->read() != m.b[i]) ok = false;  // Echo falsch: Kollision
      _lastRxUs = micros();
    }
  }
  if (!ok) sendBreak();  // damit auch der andere Sender abbricht
  if (ok || ++m.tries >= LN_TX_TRIES) {
    if (!ok) _txGivenUp++;
    _txTail = (_txTail + 1) % LN_TXQ_SIZE;
  } else {
    _txRetries++;
    m.waitUs = backoffUs(m.tries);
    while (_uart->available()) _uart->read();  // Reste verwerfen
    _rxLen = 0;
    _lastRxUs = micros();
  }
}
