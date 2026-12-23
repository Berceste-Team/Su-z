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
 *     CHANGE interrupt; a level counts only after 200 us without an edge, so
 *     the 3-6 us pump noise spikes seen on 20 Dec are ignored (#88).
 *   - Pumps (LR7843 opto-isolated MOSFETs + 1N4007): D10 (A), D11 (B),
 *     galvanically isolated from 5 V pump adapter (no shared GND).
 *   - Float switches (reversed): D4 (A), D5 (B), INPUT_PULLUP;
 *     LOW = water present (tank_ok=1), HIGH = empty/broken wire (tank_ok=0).
 *   - Soil moisture (4x v1.2): A0/A1 (Bed A 5/10 cm), A2/A3 (Bed B 5/10 cm),
 *     12-bit ADC, 9-sample median, out-of-range <50 or >4000 -> st=1 + raw ADC.
 *   - Ambient (DHT22): D12, deferred while any pump is running.
 *   - The control thread alone decides when a pump stops. loop() only samples,
 *     answers requests and sends messages, so a stuck Bridge cannot delay a stop.
 *   - Calibrated DAILY_LIMIT: 3000 pulses/24h per bed (~1.5 L; A=1971, B=1896 p/L).
 */

#include <Arduino_RouterBridge.h>
#include <DHT.h>
#include <zephyr/kernel.h>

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

static constexpr uint32_t STARTUP_PERIOD_MS    = 10000UL;     // until the first heartbeat (#75)

static constexpr int      ADC_NORMAL_MIN       = 50;
static constexpr int      ADC_NORMAL_MAX       = 4000;
static constexpr uint8_t  ADC_MEDIAN_SAMPLES   = 9;

static constexpr uint32_t FLOW_STABLE_US       = 200UL;       // spikes 3-6 us, real levels > 4 ms
static constexpr uint32_t FLOAT_DEBOUNCE_MS    = 2000UL;      // 2 s tank_ok filter
static constexpr uint32_t NO_FLOW_TIMEOUT_MS   = 3000UL;      // 3 s no-flow abort
static constexpr uint8_t  NO_FLOW_LOCK_COUNT   = 2;           // 2 consecutive -> LOCKED
static constexpr uint32_t MCU_MAX_RUN_S        = 60UL;        // hard 60 s cap
static constexpr uint32_t MIN_INTERVAL_MS      = 1200000UL;   // 20 min per bed
static constexpr uint32_t DAILY_WINDOW_MS      = 86400000UL;  // 24 h rolling window
static constexpr uint32_t DAILY_LIMIT_PULSES   = 3000UL;      // ~1.5 L (10 Dec cal)
static constexpr uint32_t HEARTBEAT_TIMEOUT_MS = 60000UL;     // 60 s safe standby

static constexpr int      CONTROL_PERIOD_MS    = 5;           // how often every stop condition is checked
static constexpr uint32_t CONTROL_STALE_MS     = 1000UL;      // no new run if the thread is silent this long
static constexpr size_t   CONTROL_STACK_SIZE   = 2048;
static constexpr int      CONTROL_PRIORITY     = 1;           // above loop() and the Bridge thread

// Hardware watchdog (IWDG): restarts the MCU, with the pumps off, if the control
// thread stops, e.g. after a crash. Uploads are safe: they start with a reset.
static constexpr uintptr_t WATCHDOG_BASE       = 0x40003000UL;
static constexpr uint32_t WATCHDOG_DIVIDER     = 4;           // 32 kHz / 64
static constexpr uint32_t WATCHDOG_RELOAD      = 0xFFF;       // 4096 steps = about 8 s
static constexpr uint32_t RESTART_AFTER_LOSS_MS = 600000UL;   // heartbeat lost for 10 min

static constexpr uint8_t  EVENT_CAPACITY       = 32;          // messages waiting for loop()

static constexpr uint8_t  DAILY_LOG_CAPACITY   = 80;          // >72 max runs in 24 h

// ---------------------------------------------------------------------------
// Hardware objects & ISR state
// ---------------------------------------------------------------------------
DHT dht(PIN_DHT, DHT22);

// Messages from the control thread, sent later by loop() in the same order.
struct Event {
  bool        isResult;
  const char* bed;
  const char* code;    // safety code, or the reason of a result
  const char* result;  // results only, like the fields below
  int32_t     reqId;
  uint32_t    runMs;
  uint32_t    pulses;
  uint32_t    upMs;    // safety only
};

// A flow line: how long each level lasts decides whether it is real (#88).
struct FlowChannel {
  uint8_t           pin;
  volatile uint32_t pulses;
  uint32_t          edgeUs;  // time of the last edge
  bool              level;   // level since that edge
  bool              stable;  // last level that lasted FLOW_STABLE_US
};

static FlowChannel g_flow[2] = {
  {PIN_FLOW_A, 0, 0, false, false},
  {PIN_FLOW_B, 0, 0, false, false}
};

// On every edge, judge the level that just ended. Nothing waits in the ISR.
static void onFlowEdge(FlowChannel& f) {
  uint32_t now = micros();
  if (f.level != f.stable && (uint32_t)(now - f.edgeUs) >= FLOW_STABLE_US) {
    f.stable = f.level;
    if (f.stable) f.pulses = f.pulses + 1;
  }
  f.level  = (digitalRead(f.pin) == HIGH);
  f.edgeUs = now;
}

void isrFlowA() { onFlowEdge(g_flow[0]); }
void isrFlowB() { onFlowEdge(g_flow[1]); }

static uint32_t readFlowPulses(uint8_t bedIdx) {
  return g_flow[bedIdx].pulses;  // aligned 32-bit read, atomic on Cortex-M
}

// ---------------------------------------------------------------------------
// Shared state lock
// ---------------------------------------------------------------------------
// The control thread and loop() share the state below. Hold the lock only for
// short work and never during a Bridge call, ADC or DHT read: those can block.
static struct k_mutex g_stateMutex;

struct StateLock {
  StateLock()  { k_mutex_lock(&g_stateMutex, K_FOREVER); }
  ~StateLock() { k_mutex_unlock(&g_stateMutex); }
  StateLock(const StateLock&) = delete;
  StateLock& operator=(const StateLock&) = delete;
};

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
  uint32_t    floatOtherMs;  // how long the pin has disagreed with tankOk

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
  {"A", PIN_SOIL_A5, PIN_SOIL_A10, PIN_FLOAT_A, PIN_PUMP_A, 0, 0, 0, false, false, 0, false, 0, false, 0, {}, 0, 0},
  {"B", PIN_SOIL_B5, PIN_SOIL_B10, PIN_FLOAT_B, PIN_PUMP_B, 0, 0, 0, false, false, 0, false, 0, false, 0, {}, 0, 0}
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
static bool     g_ambientDue        = false;
static uint32_t g_lastHeartbeatMs   = 0;
static bool     g_heartbeatLost     = false;
static bool     g_heartbeatSeen     = false;  // no pump before the first one (#75)

// Control thread state
static bool     g_setupDone         = false;  // the 60 s heartbeat limit starts here
static bool     g_controlRunning    = false;
static uint32_t g_controlTickMs     = 0;
static struct k_thread g_controlThread;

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
    if (samples[i] < 0) return -1;  // driver error: "not readable" in the contract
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

// Event queue
static Event   g_events[EVENT_CAPACITY];
static uint8_t g_eventHead  = 0;
static uint8_t g_eventCount = 0;

// Call with the lock. If loop() is stuck for so long that the queue fills, extra
// safety events are dropped; the last places are kept for irrigation results.
static void queueEvent(const Event& event) {
  const uint8_t limit = event.isResult ? EVENT_CAPACITY : (uint8_t)(EVENT_CAPACITY - 4);
  if (g_eventCount >= limit) return;
  g_events[(g_eventHead + g_eventCount) % EVENT_CAPACITY] = event;
  g_eventCount++;
}

static void queueSafety(const char* bed, const char* code, uint32_t nowMs) {
  queueEvent({false, bed, code, "", 0, 0, 0, nowMs});
}

static bool takeEvent(Event& event) {
  StateLock lock;
  if (g_eventCount == 0) return false;
  event = g_events[g_eventHead];
  g_eventHead = (uint8_t)((g_eventHead + 1) % EVENT_CAPACITY);
  g_eventCount--;
  return true;
}

static void sendEvents() {
  Event e;
  while (takeEvent(e)) {
    if (e.isResult) {
      Bridge.notify("suiz_irrigation_result",
                    CONTRACT_VERSION, e.reqId, e.bed, e.result, e.code, e.runMs, e.pulses);
    } else {
      Bridge.notify("suiz_safety", CONTRACT_VERSION, e.bed, e.code, e.upMs);
    }
  }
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

  queueEvent({true, b.name, reason, result, reqId, runMs, pulses, nowMs});
}

// ---------------------------------------------------------------------------
// Telemetry emitters: suiz_reading & suiz_ambient
// ---------------------------------------------------------------------------
static void sendBedReading(uint8_t bedIdx) {
  BedState& b = g_beds[bedIdx];
  bool pumpOn;
  {
    StateLock lock;
    pumpOn = g_run.running && g_run.bedIdx == bedIdx;
  }
  int s5  = readSoilMedian(b.pinSoil5);
  int s10 = readSoilMedian(b.pinSoil10);
  int st5  = (s5  < ADC_NORMAL_MIN || s5  > ADC_NORMAL_MAX) ? 1 : 0;
  int st10 = (s10 < ADC_NORMAL_MIN || s10 > ADC_NORMAL_MAX) ? 1 : 0;

  // pump_on is 1 if the pump ran at the start or the end of the ADC reads. The
  // Bridge thread can also handle a request, so a run can start meanwhile.
  uint32_t pulses, upMs;
  int tankOk;
  {
    StateLock lock;
    pumpOn = pumpOn || (g_run.running && g_run.bedIdx == bedIdx);
    pulses = readFlowPulses(bedIdx);
    tankOk = b.tankOk ? 1 : 0;
    upMs   = millis();
  }

  Bridge.notify("suiz_reading",
                CONTRACT_VERSION,
                b.name,
                b.readingSeq,
                upMs,
                s5,
                s10,
                st5,
                st10,
                pulses,
                tankOk,
                pumpOn ? 1 : 0);
  b.readingSeq++;
}

static void sendAmbient() {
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
                (uint32_t)millis(),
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

  StateLock lock;
  const uint32_t nowMs = millis();
  BedState& b = g_beds[bedIdx];

  // Safe standby: no pump before the first heartbeat, while it is lost, or
  // without a working control thread
  if (!g_heartbeatSeen || g_heartbeatLost || !g_controlRunning ||
      (uint32_t)(nowMs - g_controlTickMs) >= CONTROL_STALE_MS) {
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
  {
    StateLock lock;
    g_lastHeartbeatMs = millis();
    g_heartbeatLost = false;
    g_heartbeatSeen = true;
  }
  digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));
}

String onResetLock(int v, String bedStr) {
  int bedIdx = parseBedIndex(bedStr);
  if (v != CONTRACT_VERSION || bedIdx < 0) {
    return "BAD_ARGS";
  }
  StateLock lock;
  g_beds[bedIdx].locked = false;
  g_beds[bedIdx].consecNoFlow = 0;
  return "OK";
}

// ---------------------------------------------------------------------------
// Control thread: every stop condition, independent of loop() and the Bridge
// ---------------------------------------------------------------------------
// The pin must disagree for 2 s. A sample that agrees takes back four steps, not
// the whole time, so a pump noise spike cannot keep an empty tank hidden.
static void updateFloatSwitches(uint32_t nowMs) {
  uint32_t stepMs = (uint32_t)(nowMs - g_controlTickMs);
  if (stepMs > 10 * CONTROL_PERIOD_MS) stepMs = 10 * CONTROL_PERIOD_MS;
  for (uint8_t i = 0; i < 2; i++) {
    BedState& b = g_beds[i];
    bool rawOk = (digitalRead(b.pinFloat) == LOW);

    if (rawOk == b.tankOk) {
      b.floatOtherMs = (b.floatOtherMs > 4 * stepMs) ? b.floatOtherMs - 4 * stepMs : 0;
      continue;
    }
    b.floatOtherMs += stepMs;
    if (b.floatOtherMs >= FLOAT_DEBOUNCE_MS) {
      b.tankOk = rawOk;
      b.floatOtherMs = 0;
      if (!b.tankOk) {
        queueSafety(b.name, "TANK_LOW", nowMs);
        if (g_run.running && g_run.bedIdx == i) {
          stopActiveRun("aborted", "TANK_LOW", nowMs, true);
        }
      }
    }
  }
}

static void updateHeartbeat(uint32_t nowMs) {
  if (g_setupDone && !g_heartbeatLost &&
      (uint32_t)(nowMs - g_lastHeartbeatMs) >= HEARTBEAT_TIMEOUT_MS) {
    g_heartbeatLost = true;
    queueSafety("-", "HEARTBEAT_LOST", nowMs);
    stopActiveRun("aborted", "HEARTBEAT_LOST", nowMs, true);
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
    queueSafety(b.name, "NO_FLOW", nowMs);
    if (b.consecNoFlow >= NO_FLOW_LOCK_COUNT) {
      b.locked = true;
      queueSafety(b.name, "LOCKED", nowMs);
    }
    stopActiveRun("aborted", "NO_FLOW", nowMs, false);
    return;
  }

  // 3. Max runtime reached before target pulses -> abort
  if (elapsedMs >= g_run.maxRunMs) {
    queueSafety(b.name, "MAX_RUNTIME", nowMs);
    stopActiveRun("aborted", "MAX_RUNTIME", nowMs, true);
  }
}

// Started after setup. It is no longer fed when the heartbeat, once seen, has been
// lost for 10 minutes: a restart registers the Bridge functions again, which is
// needed if only the Linux router restarted. The pumps are off in that state.
static void feedWatchdog(uint32_t nowMs) {
  static bool started = false;
  if (!g_setupDone) return;
  if (!started) {
    started = true;
    sys_write32(0xCCCC, WATCHDOG_BASE);                 // KR: start
    sys_write32(0x5555, WATCHDOG_BASE);                 // KR: unlock PR and RLR
    sys_write32(WATCHDOG_DIVIDER, WATCHDOG_BASE + 0x04);
    sys_write32(WATCHDOG_RELOAD, WATCHDOG_BASE + 0x08);
  }
  if (g_heartbeatSeen && g_heartbeatLost &&
      (uint32_t)(nowMs - g_lastHeartbeatMs) >= RESTART_AFTER_LOSS_MS) return;
  sys_write32(0xAAAA, WATCHDOG_BASE);                   // KR: feed
}

static void controlStep() {
  StateLock lock;
  const uint32_t nowMs = millis();  // read under the lock: never older than stored times
  updateFloatSwitches(nowMs);
  updateHeartbeat(nowMs);
  updateActiveRun(nowMs);
  g_controlTickMs  = nowMs;
  g_controlRunning = true;
  feedWatchdog(nowMs);
}

static void controlThread(void*, void*, void*) {
  while (true) {
    controlStep();
    k_msleep(CONTROL_PERIOD_MS);
  }
}

static void startControlThread() {
  k_thread_stack_t* stack = k_thread_stack_alloc(CONTROL_STACK_SIZE, 0);
  if (stack == nullptr) return;  // g_controlRunning stays false: every request is refused
  k_thread_create(&g_controlThread, stack, CONTROL_STACK_SIZE, controlThread,
                  nullptr, nullptr, nullptr, CONTROL_PRIORITY, 0, K_NO_WAIT);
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

  // Pull-ups fit the 3.3 V sensor supply. A 5 V supply with a divider needs INPUT.
  for (FlowChannel& f : g_flow) {
    pinMode(f.pin, INPUT_PULLUP);
    f.level = f.stable = (digitalRead(f.pin) == HIGH);
    f.edgeUs = micros();
  }
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW_A), isrFlowA, CHANGE);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW_B), isrFlowB, CHANGE);

  dht.begin();

  // Initialize float switch states directly from pins at boot
  uint32_t nowMs = millis();
  for (uint8_t i = 0; i < 2; i++) {
    g_beds[i].tankOk = (digitalRead(g_beds[i].pinFloat) == LOW);
    g_beds[i].lastSampleMs = nowMs;
  }
  g_lastAmbientMs   = nowMs;

  k_mutex_init(&g_stateMutex);
  startControlThread();

  Bridge.begin();
  Bridge.provide_safe("suiz_irrigate", onIrrigate);
  Bridge.provide_safe("suiz_heartbeat", onHeartbeat);
  Bridge.provide_safe("suiz_reset_lock", onResetLock);

  Bridge.notify("suiz_safety", CONTRACT_VERSION, "-", "BOOT", (uint32_t)millis());

  StateLock lock;
  g_lastHeartbeatMs = millis();
  g_setupDone = true;
}

void loop() {
  // 1. Results and safety events from the control thread
  sendEvents();

  // 2. Per-bed telemetry (60 s normal, 30 s for 15 min after irrigation, 10 s
  // until the first heartbeat, which Python sends only after fresh readings)
  const uint32_t nowMs = millis();
  const uint32_t normalMs = g_heartbeatSeen ? SAMPLE_PERIOD_MS : STARTUP_PERIOD_MS;
  for (uint8_t i = 0; i < 2; i++) {
    BedState& b = g_beds[i];
    bool fast;
    {
      StateLock lock;
      if (b.postIrrigActive && (int32_t)(millis() - b.postIrrigUntilMs) >= 0) {
        b.postIrrigActive = false;
      }
      fast = b.postIrrigActive;
    }
    if ((uint32_t)(nowMs - b.lastSampleMs) >= (fast ? POST_IRRIG_PERIOD_MS : normalMs)) {
      b.lastSampleMs = nowMs;
      sendBedReading(i);
    }
  }

  // 3. Ambient DHT22 (deferred while any pump is running to protect flow ISRs).
  // A pump that starts during the read can lose a few ms of pulses at most.
  if ((uint32_t)(nowMs - g_lastAmbientMs) >= normalMs) {
    g_lastAmbientMs = nowMs;
    g_ambientDue = true;
  }
  if (g_ambientDue) {
    bool running;
    {
      StateLock lock;
      running = g_run.running;
    }
    if (!running) {
      g_ambientDue = false;
      sendAmbient();
    }
  }
}
