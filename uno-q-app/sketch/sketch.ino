/*
 * SuIz — Arduino UNO Q (STM32U585) MCU Safety & Telemetry Sketch
 *
 * Implements the v1 MCU <-> Python contract defined in:
 *   - docs/yazilim-plani.md §4
 *   - app/ingest/contract.py
 *
 * Verified hardware configuration (7–10 Dec 2026):
 *   - Core: arduino:zephyr 1.1.0, DHT sensor library 1.4.7
 *   - Flow sensors (YF-S401 A/B): D2/D3, direct UNO Q 3.3 V supply,
 *     RISING interrupt with 2 ms (2000 us) debounce filter.
 *   - Pumps (LR7843 opto-isolated MOSFETs + 1N4007): D10 (A), D11 (B),
 *     galvanically isolated from 5 V pump adapter (no shared GND).
 *   - Float switches (reversed): D4 (A), D5 (B), INPUT_PULLUP;
 *     LOW = water present (tank_ok=1), HIGH = empty/broken wire (tank_ok=0).
 *   - Soil moisture (4x v1.2): A0/A1 (Bed A 5/10 cm), A2/A3 (Bed B 5/10 cm),
 *     12-bit ADC, 9-sample median, out-of-range <50 or >4000 -> st=1 + raw ADC.
 *   - Ambient (DHT22): D12, deferred while any pump is running.
 *   - Calibrated DAILY_LIMIT: 3000 pulses/24h per bed (~1.5 L; A=1971, B=1896 p/L).
 */

#include <Arduino_RouterBridge.h>
#include <DHT.h>

// ---------------------------------------------------------------------------
// Pin definitions (docs/donanim-plani.md §6)
// ---------------------------------------------------------------------------
static constexpr uint8_t PIN_SOIL_A5  = A0;
static constexpr uint8_t PIN_SOIL_A10 = A1;
static constexpr uint8_t PIN_SOIL_B5  = A2;
static constexpr uint8_t PIN_SOIL_B10 = A3;

static constexpr uint8_t PIN_FLOW_A   = 2;
static constexpr uint8_t PIN_FLOW_B   = 3;
static constexpr uint8_t PIN_FLOAT_A  = 4;
static constexpr uint8_t PIN_FLOAT_B  = 5;
static constexpr uint8_t PIN_PUMP_A   = 10;
static constexpr uint8_t PIN_PUMP_B   = 11;
static constexpr uint8_t PIN_DHT      = 12;

// ---------------------------------------------------------------------------
// Contract & safety constants (docs/yazilim-plani.md §4 & README §8)
// ---------------------------------------------------------------------------
static constexpr int      CONTRACT_VERSION     = 1;
static constexpr uint32_t SAMPLE_PERIOD_MS     = 60000UL;     // 60 s normal
static constexpr uint32_t POST_IRRIG_PERIOD_MS = 30000UL;     // 30 s after irrigation
static constexpr uint32_t POST_IRRIG_WINDOW_MS = 900000UL;    // 15 min fast sampling

static constexpr int      ADC_NORMAL_MIN       = 50;
static constexpr int      ADC_NORMAL_MAX       = 4000;
static constexpr uint8_t  ADC_MEDIAN_SAMPLES   = 9;

static constexpr uint32_t FLOW_MIN_GAP_US      = 2000UL;      // 2 ms ISR debounce
static constexpr uint32_t FLOAT_DEBOUNCE_MS    = 2000UL;      // 2 s tank_ok filter
static constexpr uint32_t NO_FLOW_TIMEOUT_MS   = 3000UL;      // 3 s no-flow abort
static constexpr uint8_t  NO_FLOW_LOCK_COUNT   = 2;           // 2 consecutive -> LOCKED
static constexpr uint32_t MCU_MAX_RUN_S        = 60UL;        // hard 60 s cap
static constexpr uint32_t MIN_INTERVAL_MS      = 1200000UL;   // 20 min per bed
static constexpr uint32_t DAILY_WINDOW_MS      = 86400000UL;  // 24 h rolling window
static constexpr uint32_t DAILY_LIMIT_PULSES   = 3000UL;      // ~1.5 L (10 Dec cal)
static constexpr uint32_t HEARTBEAT_TIMEOUT_MS = 60000UL;     // 60 s safe standby

static constexpr uint8_t  DAILY_LOG_CAPACITY   = 80;          // >72 max runs in 24 h

// ---------------------------------------------------------------------------
// Hardware objects & ISR state
// ---------------------------------------------------------------------------
DHT dht(PIN_DHT, DHT22);

volatile uint32_t g_flowPulsesA = 0;
volatile uint32_t g_flowPulsesB = 0;
volatile uint32_t g_lastFlowUsA = 0;
volatile uint32_t g_lastFlowUsB = 0;

void isrFlowA() {
  uint32_t now = micros();
  if ((uint32_t)(now - g_lastFlowUsA) >= FLOW_MIN_GAP_US) {
    g_lastFlowUsA = now;
    g_flowPulsesA++;
  }
}

void isrFlowB() {
  uint32_t now = micros();
  if ((uint32_t)(now - g_lastFlowUsB) >= FLOW_MIN_GAP_US) {
    g_lastFlowUsB = now;
    g_flowPulsesB++;
  }
}

static uint32_t readFlowPulses(uint8_t bedIdx) {
  noInterrupts();
  uint32_t val = (bedIdx == 0) ? g_flowPulsesA : g_flowPulsesB;
  interrupts();
  return val;
}

// ---------------------------------------------------------------------------
// Per-bed state & rolling 24h pulse log
// ---------------------------------------------------------------------------
struct PulseRecord {
  uint32_t stopMs;
  uint32_t pulses;
};

struct BedState {
  const char* name;
  uint8_t     pinSoil5;
  uint8_t     pinSoil10;
  uint8_t     pinFloat;
  uint8_t     pinPump;

  uint32_t    readingSeq;
  uint32_t    lastSampleMs;
  uint32_t    postIrrigUntilMs;
  bool        postIrrigActive;

  // Float switch 2 s debounce
  bool        tankOk;
  bool        floatPending;
  bool        floatCandidate;
  uint32_t    floatChangeStartMs;

  // Safety state
  bool        locked;
  uint8_t     consecNoFlow;
  bool        hasRunOnce;
  uint32_t    lastStopMs;

  // Rolling 24 h pulse log
  PulseRecord dailyLog[DAILY_LOG_CAPACITY];
  uint8_t     dailyHead;
  uint8_t     dailyCount;
};

static BedState g_beds[2] = {
  {"A", PIN_SOIL_A5, PIN_SOIL_A10, PIN_FLOAT_A, PIN_PUMP_A, 0, 0, 0, false, false, false, false, 0, false, 0, false, 0, {}, 0, 0},
  {"B", PIN_SOIL_B5, PIN_SOIL_B10, PIN_FLOAT_B, PIN_PUMP_B, 0, 0, 0, false, false, false, false, 0, false, 0, false, 0, {}, 0, 0}
};

// Active single-pump irrigation state (only 1 pump can run at a time)
struct ActiveRun {
  bool     running;
  uint8_t  bedIdx;
  int32_t  reqId;
  uint32_t targetPulses;
  uint32_t maxRunMs;
  uint32_t startMs;
  uint32_t startPulses;
  uint32_t lastPulses;
  uint32_t lastPulseMs;
};

static ActiveRun g_run = {false, 0, 0, 0, 0, 0, 0, 0, 0};

// Ambient & heartbeat state
static uint32_t g_ambientSeq        = 0;
static uint32_t g_lastAmbientMs     = 0;
static bool     g_ambientDeferred   = false;
static uint32_t g_lastHeartbeatMs   = 0;
static bool     g_heartbeatLost     = false;

// ---------------------------------------------------------------------------
// Helpers: 24h rolling pulse budget, median ADC, safety emitters
// ---------------------------------------------------------------------------
static void pruneDailyLog(uint8_t bedIdx, uint32_t nowMs) {
  BedState& b = g_beds[bedIdx];
  while (b.dailyCount > 0) {
    uint32_t age = (uint32_t)(nowMs - b.dailyLog[b.dailyHead].stopMs);
    if (age >= DAILY_WINDOW_MS) {
      b.dailyHead = (uint8_t)((b.dailyHead + 1) % DAILY_LOG_CAPACITY);
      b.dailyCount--;
    } else {
      break;
    }
  }
}

static uint32_t getDailyPulses(uint8_t bedIdx, uint32_t nowMs) {
  pruneDailyLog(bedIdx, nowMs);
  BedState& b = g_beds[bedIdx];
  uint32_t total = 0;
  for (uint8_t i = 0; i < b.dailyCount; i++) {
    uint8_t idx = (uint8_t)((b.dailyHead + i) % DAILY_LOG_CAPACITY);
    total += b.dailyLog[idx].pulses;
  }
  return total;
}

static void recordDailyPulses(uint8_t bedIdx, uint32_t stopMs, uint32_t pulses) {
  if (pulses == 0) return;
  pruneDailyLog(bedIdx, stopMs);
  BedState& b = g_beds[bedIdx];
  if (b.dailyCount >= DAILY_LOG_CAPACITY) {
    b.dailyHead = (uint8_t)((b.dailyHead + 1) % DAILY_LOG_CAPACITY);
    b.dailyCount--;
  }
  uint8_t tail = (uint8_t)((b.dailyHead + b.dailyCount) % DAILY_LOG_CAPACITY);
  b.dailyLog[tail].stopMs = stopMs;
  b.dailyLog[tail].pulses = pulses;
  b.dailyCount++;
}

static int readSoilMedian(uint8_t pin) {
  int samples[ADC_MEDIAN_SAMPLES];
  for (uint8_t i = 0; i < ADC_MEDIAN_SAMPLES; i++) {
    samples[i] = analogRead(pin);
  }
  // Simple insertion sort for 9 elements
  for (uint8_t i = 1; i < ADC_MEDIAN_SAMPLES; i++) {
    int key = samples[i];
    int j = i - 1;
    while (j >= 0 && samples[j] > key) {
      samples[j + 1] = samples[j];
      j--;
    }
    samples[j + 1] = key;
  }
  return samples[ADC_MEDIAN_SAMPLES / 2];
}

static void emitSafety(const char* bed, const char* code, uint32_t nowMs) {
  Bridge.notify("suiz_safety", CONTRACT_VERSION, bed, code, nowMs);
}

static void emitIrrigationResult(int32_t reqId, const char* bed,
                                 const char* result, const char* reason,
                                 uint32_t runMs, uint32_t pulses) {
  Bridge.notify("suiz_irrigation_result",
                CONTRACT_VERSION, reqId, bed, result, reason, runMs, pulses);
}

static void stopActiveRun(const char* result, const char* reason,
                          uint32_t nowMs, bool resetNoFlowOnPulses) {
  if (!g_run.running) return;

  BedState& b = g_beds[g_run.bedIdx];
  digitalWrite(b.pinPump, LOW);

  uint32_t runMs  = (uint32_t)(nowMs - g_run.startMs);
  uint32_t pulses = (uint32_t)(readFlowPulses(g_run.bedIdx) - g_run.startPulses);
  int32_t  reqId  = g_run.reqId;

  g_run.running = false;
  b.hasRunOnce = true;
  b.lastStopMs = nowMs;
  b.postIrrigActive = true;
  b.postIrrigUntilMs = nowMs + POST_IRRIG_WINDOW_MS;

  if (pulses > 0) {
    if (resetNoFlowOnPulses) {
      b.consecNoFlow = 0;
    }
    recordDailyPulses(g_run.bedIdx, nowMs, pulses);
  }

  emitIrrigationResult(reqId, b.name, result, reason, runMs, pulses);
}

// ---------------------------------------------------------------------------
// Telemetry emitters: suiz_reading & suiz_ambient
// ---------------------------------------------------------------------------
static void sendBedReading(uint8_t bedIdx, uint32_t nowMs) {
  BedState& b = g_beds[bedIdx];
  int s5  = readSoilMedian(b.pinSoil5);
  int s10 = readSoilMedian(b.pinSoil10);
  int st5  = (s5  < ADC_NORMAL_MIN || s5  > ADC_NORMAL_MAX) ? 1 : 0;
  int st10 = (s10 < ADC_NORMAL_MIN || s10 > ADC_NORMAL_MAX) ? 1 : 0;
  uint32_t pulses = readFlowPulses(bedIdx);
  int tankOk = b.tankOk ? 1 : 0;
  int pumpOn = (g_run.running && g_run.bedIdx == bedIdx) ? 1 : 0;

  Bridge.notify("suiz_reading",
                CONTRACT_VERSION,
                b.name,
                b.readingSeq,
                nowMs,
                s5,
                s10,
                st5,
                st10,
                pulses,
                tankOk,
                pumpOn);
  b.readingSeq++;
}

static void sendAmbient(uint32_t nowMs) {
  float tempC = dht.readTemperature();
  float rhPct = dht.readHumidity();
  int dhtSt = 0;

  if (isnan(tempC) || isnan(rhPct) || rhPct < 0.0f || rhPct > 100.0f) {
    tempC = -1.0f;
    rhPct = -1.0f;
    dhtSt = 1;
  }

  Bridge.notify("suiz_ambient",
                CONTRACT_VERSION,
                g_ambientSeq,
                nowMs,
                tempC,
                rhPct,
                dhtSt);
  g_ambientSeq++;
}

// ---------------------------------------------------------------------------
// Bridge RPC handlers (Python -> MCU)
// ---------------------------------------------------------------------------
static int parseBedIndex(const String& bedStr) {
  if (bedStr == "A") return 0;
  if (bedStr == "B") return 1;
  return -1;
}

String onIrrigate(int v, int32_t reqId, String bedStr,
                  int32_t targetPulses, int32_t maxRunS) {
  int bedIdx = parseBedIndex(bedStr);
  if (v != CONTRACT_VERSION || bedIdx < 0 || reqId <= 0 ||
      targetPulses <= 0 || maxRunS <= 0) {
    return "BAD_ARGS";
  }

  uint32_t nowMs = millis();
  BedState& b = g_beds[bedIdx];

  // Safe standby: no pump runs while heartbeat is lost
  if (g_heartbeatLost) {
    return "BUSY";
  }
  if (b.locked) {
    return "LOCKED";
  }
  if (g_run.running) {
    return "BUSY";
  }
  if (!b.tankOk) {
    return "TANK_LOW";
  }
  if (b.hasRunOnce && (uint32_t)(nowMs - b.lastStopMs) < MIN_INTERVAL_MS) {
    return "MIN_INTERVAL";
  }

  uint32_t used24h = getDailyPulses((uint8_t)bedIdx, nowMs);
  if (used24h + (uint32_t)targetPulses > DAILY_LIMIT_PULSES) {
    return "DAILY_LIMIT";
  }

  // Accepted: start pump immediately
  uint32_t clampedRunS = ((uint32_t)maxRunS < MCU_MAX_RUN_S)
                           ? (uint32_t)maxRunS
                           : MCU_MAX_RUN_S;

  g_run.running      = true;
  g_run.bedIdx       = (uint8_t)bedIdx;
  g_run.reqId        = reqId;
  g_run.targetPulses = (uint32_t)targetPulses;
  g_run.maxRunMs     = clampedRunS * 1000UL;
  g_run.startMs      = nowMs;
  g_run.startPulses  = readFlowPulses((uint8_t)bedIdx);
  g_run.lastPulses   = 0;
  g_run.lastPulseMs  = nowMs;

  digitalWrite(b.pinPump, HIGH);
  return "OK";
}

void onHeartbeat(int v, int32_t seq) {
  (void)seq;
  if (v != CONTRACT_VERSION) return;
  g_lastHeartbeatMs = millis();
  g_heartbeatLost = false;
  digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));
}

String onResetLock(int v, String bedStr) {
  int bedIdx = parseBedIndex(bedStr);
  if (v != CONTRACT_VERSION || bedIdx < 0) {
    return "BAD_ARGS";
  }
  g_beds[bedIdx].locked = false;
  g_beds[bedIdx].consecNoFlow = 0;
  return "OK";
}

// ---------------------------------------------------------------------------
// Continuous safety monitors (non-blocking)
// ---------------------------------------------------------------------------
static void updateFloatSwitches(uint32_t nowMs) {
  for (uint8_t i = 0; i < 2; i++) {
    BedState& b = g_beds[i];
    bool rawOk = (digitalRead(b.pinFloat) == LOW);

    if (rawOk == b.tankOk) {
      b.floatPending = false;
    } else if (!b.floatPending || b.floatCandidate != rawOk) {
      b.floatPending = true;
      b.floatCandidate = rawOk;
      b.floatChangeStartMs = nowMs;
    } else if ((uint32_t)(nowMs - b.floatChangeStartMs) >= FLOAT_DEBOUNCE_MS) {
      b.tankOk = rawOk;
      b.floatPending = false;
      if (!b.tankOk) {
        emitSafety(b.name, "TANK_LOW", nowMs);
        if (g_run.running && g_run.bedIdx == i) {
          stopActiveRun("aborted", "TANK_LOW", nowMs, true);
        }
      }
    }
  }
}

static void updateHeartbeat(uint32_t nowMs) {
  if (!g_heartbeatLost &&
      (uint32_t)(nowMs - g_lastHeartbeatMs) >= HEARTBEAT_TIMEOUT_MS) {
    g_heartbeatLost = true;
    emitSafety("-", "HEARTBEAT_LOST", nowMs);
    if (g_run.running) {
      stopActiveRun("aborted", "HEARTBEAT_LOST", nowMs, true);
    }
  }
}

static void updateActiveRun(uint32_t nowMs) {
  if (!g_run.running) return;

  BedState& b = g_beds[g_run.bedIdx];
  uint32_t elapsedMs = (uint32_t)(nowMs - g_run.startMs);
  uint32_t pulses    = (uint32_t)(readFlowPulses(g_run.bedIdx) - g_run.startPulses);

  // Track latest pulse timestamp to catch both startup and mid-run flow loss
  if (pulses > g_run.lastPulses) {
    g_run.lastPulses  = pulses;
    g_run.lastPulseMs = nowMs;
  }

  // 1. Target pulses reached -> normal completion
  if (pulses >= g_run.targetPulses) {
    stopActiveRun("done", "OK", nowMs, true);
    return;
  }

  // 2. No flow detected for 3 s (at start or mid-run) -> abort (+ LOCKED on 2nd)
  if ((uint32_t)(nowMs - g_run.lastPulseMs) >= NO_FLOW_TIMEOUT_MS) {
    b.consecNoFlow++;
    emitSafety(b.name, "NO_FLOW", nowMs);
    if (b.consecNoFlow >= NO_FLOW_LOCK_COUNT) {
      b.locked = true;
      emitSafety(b.name, "LOCKED", nowMs);
    }
    stopActiveRun("aborted", "NO_FLOW", nowMs, false);
    return;
  }

  // 3. Max runtime reached before target pulses -> abort
  if (elapsedMs >= g_run.maxRunMs) {
    emitSafety(b.name, "MAX_RUNTIME", nowMs);
    stopActiveRun("aborted", "MAX_RUNTIME", nowMs, true);
    return;
  }
}

// ---------------------------------------------------------------------------
// Setup & Loop
// ---------------------------------------------------------------------------
void setup() {
  // FIRST: ensure both pumps start OFF (§4.1 rule 8)
  pinMode(PIN_PUMP_A, OUTPUT);
  digitalWrite(PIN_PUMP_A, LOW);
  pinMode(PIN_PUMP_B, OUTPUT);
  digitalWrite(PIN_PUMP_B, LOW);

  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);

  analogReadResolution(12);

  pinMode(PIN_FLOAT_A, INPUT_PULLUP);
  pinMode(PIN_FLOAT_B, INPUT_PULLUP);

  pinMode(PIN_FLOW_A, INPUT);
  pinMode(PIN_FLOW_B, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW_A), isrFlowA, RISING);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW_B), isrFlowB, RISING);

  dht.begin();

  // Initialize float switch states directly from pins at boot
  uint32_t nowMs = millis();
  for (uint8_t i = 0; i < 2; i++) {
    g_beds[i].tankOk = (digitalRead(g_beds[i].pinFloat) == LOW);
    g_beds[i].lastSampleMs = nowMs;
  }
  g_lastAmbientMs   = nowMs;
  g_lastHeartbeatMs = nowMs;

  Bridge.begin();
  Bridge.provide_safe("suiz_irrigate", onIrrigate);
  Bridge.provide_safe("suiz_heartbeat", onHeartbeat);
  Bridge.provide_safe("suiz_reset_lock", onResetLock);

  emitSafety("-", "BOOT", millis());
}

void loop() {
  uint32_t nowMs = millis();

  // 1. Continuous safety checks
  updateFloatSwitches(nowMs);
  updateHeartbeat(nowMs);
  updateActiveRun(nowMs);

  // 2. Per-bed telemetry (60 s normal, 30 s for 15 min after irrigation)
  for (uint8_t i = 0; i < 2; i++) {
    BedState& b = g_beds[i];
    if (b.postIrrigActive && (int32_t)(nowMs - b.postIrrigUntilMs) >= 0) {
      b.postIrrigActive = false;
    }
    uint32_t periodMs = b.postIrrigActive ? POST_IRRIG_PERIOD_MS : SAMPLE_PERIOD_MS;
    if ((uint32_t)(nowMs - b.lastSampleMs) >= periodMs) {
      b.lastSampleMs = nowMs;
      sendBedReading(i, nowMs);
    }
  }

  // 3. Ambient DHT22 (deferred while any pump is running to protect flow ISRs)
  if ((uint32_t)(nowMs - g_lastAmbientMs) >= SAMPLE_PERIOD_MS) {
    g_lastAmbientMs = nowMs;
    if (g_run.running) {
      g_ambientDeferred = true;
    } else {
      sendAmbient(nowMs);
    }
  }
  if (g_ambientDeferred && !g_run.running) {
    g_ambientDeferred = false;
    sendAmbient(nowMs);
  }
}
