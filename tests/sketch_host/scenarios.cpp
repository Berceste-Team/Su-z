// Runs the real sketch.ino on the host against a simulated clock, pins and Bridge.
//   scenarios <name>   runs one scenario; exit code 0 = passed, 1 = a CHECK failed
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <random>
#include "../../uno-q-app/sketch/sketch.ino"

// --- simulated board ---------------------------------------------------------
static uint64_t simUs = 0;
static int pins[20];
static int pinModes[20];
static void (*handlers[20])();
static int handlerModes[20];
static std::vector<Message> messages;
static uint32_t blockNextNotifyMs = 0;  // the next notify hangs for this long
static k_thread_entry_t controlEntry = nullptr;
static bool stackAvailable = true;
static bool insideControl = false;
static uint64_t nextControlUs = 0;
BridgeStub Bridge;
static uint32_t slowBeginMs = 0;  // Linux needs this long to start

struct Edge { uint64_t us; int pin; int level; };
static std::vector<Edge> edges;  // future edges on the flow pins, in time order
static size_t nextEdge = 0;

#define CHECK(condition)                                                              \
  do {                                                                                \
    if (!(condition)) {                                                               \
      std::printf("line %d at %.3f s: %s\n", __LINE__, simUs / 1e6, #condition);      \
      std::exit(1);                                                                   \
    }                                                                                 \
  } while (0)

unsigned long millis() { return (uint32_t)(simUs / 1000); }
unsigned long micros() { return (uint32_t)simUs; }
void pinMode(int pin, int mode) { pinModes[pin] = mode; }
void digitalWrite(int pin, int level) { pins[pin] = level; }
int digitalRead(int pin) { return pins[pin]; }
static int adcValue = 2100;
void (*duringAdc)() = nullptr;  // the Bridge thread can handle a request here
int analogRead(int) {
  if (duringAdc) { auto f = duringAdc; duringAdc = nullptr; f(); }
  return adcValue;
}
static bool watchdogOn = false;
static uint64_t watchdogFedUs = 0;
void sys_write32(uint32_t value, uintptr_t address) {
  if (address != 0x40003000) return;
  if (value == 0xCCCC) watchdogOn = true;
  if (value == 0xAAAA) watchdogFedUs = simUs;
}
void analogReadResolution(int) {}
int digitalPinToInterrupt(int pin) { return pin; }
void attachInterrupt(int pin, void (*handler)(), int mode) {
  handlers[pin] = handler;
  handlerModes[pin] = mode;
}
void noInterrupts() {}
void interrupts() {}

struct ControlSlept {};
k_thread_stack_t* k_thread_stack_alloc(size_t size, int) {
  return stackAvailable ? static_cast<char*>(std::malloc(size)) : nullptr;
}
k_tid_t k_thread_create(k_thread* thread, k_thread_stack_t*, size_t, k_thread_entry_t entry, void*,
                        void*, void*, int, int, int) {
  controlEntry = entry;
  nextControlUs = simUs;
  return thread;
}
static int locksHeld = 0;
int k_mutex_init(k_mutex* mutex) { mutex->locked = 0; return 0; }
int k_mutex_lock(k_mutex* mutex, int) {
  if (mutex->locked++) { std::printf("deadlock\n"); std::exit(1); }
  locksHeld++;
  return 0;
}
int k_mutex_unlock(k_mutex* mutex) { mutex->locked--; locksHeld--; return 0; }
int k_msleep(int ms) {
  CHECK(locksHeld == 0);  // sleeping with the lock would stop the loop
  nextControlUs = simUs + (uint64_t)ms * 1000;
  if (insideControl) throw ControlSlept();  // one pass of the thread's endless loop
  return 0;
}

// Interrupts and the control thread keep running while the loop is stuck, as on the board.
static void advanceTo(uint64_t target) {
  while (true) {
    uint64_t next = target;
    if (nextEdge < edges.size()) next = std::min(next, edges[nextEdge].us);
    if (controlEntry) next = std::min(next, std::max(nextControlUs, simUs));
    simUs = std::max(simUs, next);
    if (controlEntry && nextControlUs <= simUs) {
      insideControl = true;
      try { controlEntry(nullptr, nullptr, nullptr); } catch (const ControlSlept&) {}
      insideControl = false;
    }
    while (nextEdge < edges.size() && edges[nextEdge].us <= simUs) {
      const Edge edge = edges[nextEdge++];
      const bool rising = edge.level == HIGH && pins[edge.pin] == LOW;
      const bool falling = edge.level == LOW && pins[edge.pin] == HIGH;
      pins[edge.pin] = edge.level;
      const int mode = handlerModes[edge.pin];
      if (handlers[edge.pin] && ((rising && mode != FALLING) || (falling && mode != RISING))) {
        handlers[edge.pin]();
      }
    }
    if (simUs >= target && (nextEdge >= edges.size() || edges[nextEdge].us > simUs)) return;
  }
}

bool BridgeStub::begin() { advanceTo(simUs + (uint64_t)slowBeginMs * 1000); return true; }

static bool pumpOn(char bed) { return pins[bed == 'A' ? PIN_PUMP_A : PIN_PUMP_B] == HIGH; }

void deliver(const Message& message) {
  CHECK(locksHeld == 0);  // a blocked message must not stop the pump control
  messages.push_back(message);
  if (blockNextNotifyMs > 0) {
    const uint32_t blocked = blockNextNotifyMs;
    blockNextNotifyMs = 0;
    advanceTo(simUs + (uint64_t)blocked * 1000);
  }
}

// --- helpers -----------------------------------------------------------------
static int32_t beatSeq = 0;
static bool beating = false;
static uint64_t nextBeatUs = 0;

static void runFor(double seconds) {
  const uint64_t end = simUs + (uint64_t)(seconds * 1e6);
  while (simUs < end) {
    if (beating && simUs >= nextBeatUs) {
      Bridge.heartbeat(1, beatSeq++);
      nextBeatUs = simUs + 15000000ULL;
    }
    loop();
    if (simUs < end) advanceTo(simUs + 1000);
  }
}

static void boot(bool water = true) {
  pins[PIN_FLOAT_A] = pins[PIN_FLOAT_B] = water ? LOW : HIGH;
  setup();
}

static void bootWithHeartbeat() {
  boot();
  beating = true;
  runFor(1);
}

static std::string ask(const char* bed, int32_t id, int32_t pulses, int32_t maxRunS) {
  return Bridge.irrigate(1, id, String(bed), pulses, maxRunS).str();
}

static int countOf(const std::string& name, size_t argIndex = 0, const std::string& value = "") {
  return (int)std::count_if(messages.begin(), messages.end(), [&](const Message& m) {
    return m.name == name && (value.empty() || m.args.at(argIndex) == value);
  });
}
static int safety(const std::string& code) { return countOf("suiz_safety", 2, code); }
static int results(const std::string& reason) { return countOf("suiz_irrigation_result", 4, reason); }
static const Message& last(const std::string& name) {
  for (auto it = messages.rbegin(); it != messages.rend(); ++it) {
    if (it->name == name) return *it;
  }
  CHECK(!"message not found");
  std::exit(1);
}
static long resultPulses() { return std::atol(last("suiz_irrigation_result").args[6].c_str()); }
static long resultMs() { return std::atol(last("suiz_irrigation_result").args[5].c_str()); }

// A flow signal from now on: square wave plus 3-6 us spikes that invert the level.
static int addSignal(int pin, double hz, double duty, double spikesPerS, double seconds, unsigned seed) {
  std::mt19937 rng(seed);
  std::uniform_real_distribution<double> width(3, 6), unit(0, 1);
  std::vector<Edge> added;
  const double start = (double)simUs + 1, end = start + seconds * 1e6;
  int real = 0;
  std::vector<std::pair<double, double>> high;
  if (hz > 0) {
    const double period = 1e6 / hz;
    for (double t = start + unit(rng) * period * (1 - duty); t < end; t += period) {
      high.push_back({t, t + period * duty});
      real++;
    }
  }
  std::vector<double> toggles;
  for (auto& h : high) { toggles.push_back(h.first); toggles.push_back(h.second); }
  if (spikesPerS > 0) {
    std::exponential_distribution<double> gap(spikesPerS / 1e6);
    for (double t = start + gap(rng); t < end; t += gap(rng) + 10) {
      toggles.push_back(t);
      toggles.push_back(t + width(rng));
    }
  }
  std::sort(toggles.begin(), toggles.end());
  int level = pins[pin];
  for (double t : toggles) {
    level = level == HIGH ? LOW : HIGH;
    added.push_back({(uint64_t)t, pin, level});
  }
  edges.erase(edges.begin(), edges.begin() + (long)nextEdge);
  nextEdge = 0;
  edges.insert(edges.end(), added.begin(), added.end());
  std::stable_sort(edges.begin(), edges.end(), [](const Edge& a, const Edge& b) { return a.us < b.us; });
  return real;
}
static void cutSignals() { edges.clear(); nextEdge = 0; pins[PIN_FLOW_A] = pins[PIN_FLOW_B] = LOW; }

static long reportedPulses(const char* bed) {
  for (auto it = messages.rbegin(); it != messages.rend(); ++it) {
    if (it->name == "suiz_reading" && it->args[1] == bed) return std::atol(it->args[8].c_str());
  }
  CHECK(!"no reading");
  return -1;
}

// --- scenarios ---------------------------------------------------------------
static void bootKeepsPumpsOff() {
  pins[PIN_PUMP_A] = pins[PIN_PUMP_B] = HIGH;
  boot();
  CHECK(!pumpOn('A') && !pumpOn('B'));
  CHECK(safety("BOOT") == 1 && !messages[0].pumpA && !messages[0].pumpB);
}

static void nothingRunsBeforeTheFirstHeartbeat() {  // #75
  boot();
  runFor(5);
  CHECK(ask("A", 1, 300, 60) == "BUSY" && ask("B", 2, 300, 60) == "BUSY");
  runFor(70);
  CHECK(safety("HEARTBEAT_LOST") == 1);  // the safe standby is visible
  CHECK(ask("A", 3, 300, 60) == "BUSY" && !pumpOn('A') && !pumpOn('B'));
  Bridge.heartbeat(1, 0);
  CHECK(ask("A", 4, 300, 60) == "OK" && pumpOn('A'));
}

static void healthyStartHasNoFalseHeartbeatLoss() {  // #75
  // Python listens after 20 s and beats once A, B and ENV have each been stored.
  boot();
  runFor(20);
  const size_t heardFrom = messages.size();
  while (!beating) {
    runFor(1);
    bool a = false, b = false, env = false;
    for (size_t i = heardFrom; i < messages.size(); i++) {
      a |= messages[i].name == "suiz_reading" && messages[i].args[1] == "A";
      b |= messages[i].name == "suiz_reading" && messages[i].args[1] == "B";
      env |= messages[i].name == "suiz_ambient";
    }
    beating = a && b && env;
    CHECK(simUs < 45000000ULL);
  }
  runFor(300);
  CHECK(safety("HEARTBEAT_LOST") == 0);
}

static void normalSamplingAfterTheFirstHeartbeat() {
  bootWithHeartbeat();
  runFor(61);
  const int before = countOf("suiz_reading", 1, "A"), ambient = countOf("suiz_ambient");
  runFor(600);
  CHECK(countOf("suiz_reading", 1, "A") - before == 10);
  CHECK(countOf("suiz_ambient") - ambient == 10);
}

static void heartbeatLossStopsTheRunningPump() {
  bootWithHeartbeat();
  runFor(14.5);  // a beat has just been sent at 15 s
  beating = false;
  runFor(10);
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 3000, 60) == "OK");
  runFor(55);
  CHECK(!pumpOn('A') && safety("HEARTBEAT_LOST") == 1 && results("HEARTBEAT_LOST") == 1);
  CHECK(!last("suiz_safety").pumpA);
  CHECK(ask("A", 2, 300, 60) == "BUSY");
}

static void emptyTankStopsOnlyItsOwnBed() {  // #74
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 1000, 60) == "OK");
  runFor(5);
  pins[PIN_FLOAT_B] = HIGH;
  runFor(3);
  CHECK(safety("TANK_LOW") == 1 && pumpOn('A'));
  pins[PIN_FLOAT_A] = HIGH;
  runFor(1.5);
  CHECK(pumpOn('A'));  // 2 s filter
  runFor(1);
  CHECK(!pumpOn('A') && safety("TANK_LOW") == 2 && results("TANK_LOW") == 1);
  CHECK(!last("suiz_safety").pumpA && !last("suiz_irrigation_result").pumpA);
  CHECK(ask("A", 2, 100, 60) == "TANK_LOW");
}

static void missingFlowStopsAndLocksOnTheSecondTime() {  // #74
  bootWithHeartbeat();
  for (int run = 1; run <= 2; run++) {
    CHECK(ask("B", run, 300, 60) == "OK");
    runFor(2.9);
    CHECK(pumpOn('B'));
    runFor(0.2);
    CHECK(!pumpOn('B') && results("NO_FLOW") == run && safety("NO_FLOW") == run);
    CHECK(safety("LOCKED") == run - 1);
    runFor(1201);
  }
  for (const Message& m : messages) {
    if (m.name == "suiz_safety") CHECK(!m.pumpB);
  }
  CHECK(ask("B", 3, 300, 60) == "LOCKED");
  CHECK(Bridge.resetLock(1, String("B")).str() == "OK" && ask("B", 4, 300, 60) == "OK");
}

static void noiseDoesNotHideMissingFlow() {  // #88
  bootWithHeartbeat();
  addSignal(PIN_FLOW_B, 0, 0, 4700, 10, 3);
  CHECK(ask("B", 1, 322, 60) == "OK");
  runFor(3.2);
  CHECK(!pumpOn('B') && results("NO_FLOW") == 1 && resultPulses() == 0);
}

static void timeLimitStopsThePump() {  // #74
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 5, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 2000, 10) == "OK");
  runFor(9.9);
  CHECK(pumpOn('A'));
  runFor(0.2);
  CHECK(!pumpOn('A') && results("MAX_RUNTIME") == 1 && safety("MAX_RUNTIME") == 1);
  CHECK(!last("suiz_safety").pumpA);
  runFor(1201);
  addSignal(PIN_FLOW_A, 5, 0.5, 0, 100, 1);
  CHECK(ask("A", 2, 2900, 600) == "OK");  // the MCU's own 60 s limit wins
  runFor(60.1);
  CHECK(!pumpOn('A') && results("MAX_RUNTIME") == 2);
}

static void aStuckBridgeCannotKeepThePumpOn() {
  // Linux stops reading: the loop hangs inside a message while the pump runs.
  bootWithHeartbeat();
  runFor(20);
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 700, 1);
  CHECK(ask("A", 1, 2900, 30) == "OK");
  runFor(5);
  const uint64_t started = simUs - 5000000ULL;
  blockNextNotifyMs = 600000;  // 10 minutes
  uint64_t offAt = 0;
  // Find when the output went LOW by replaying the hang in small steps.
  const uint32_t whole = blockNextNotifyMs;
  blockNextNotifyMs = 0;
  for (uint32_t ms = 0; ms < whole; ms += 100) {
    advanceTo(simUs + 100000);
    if (!pumpOn('A')) { offAt = simUs; break; }
  }
  CHECK(offAt != 0 && offAt - started <= 30200000ULL && offAt - started >= 30000000ULL);
  advanceTo(simUs + 300000000ULL);
  CHECK(!pumpOn('A'));
  runFor(1);  // the loop comes back: one result, then normal rules
  CHECK(countOf("suiz_irrigation_result") == 1 && !pumpOn('A'));
}

static void aSlowBridgeDoesNotDelayASafetyStop() {  // #74
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 1000, 60) == "OK");
  runFor(5);
  pins[PIN_FLOAT_A] = HIGH;
  runFor(1.9);
  blockNextNotifyMs = 20000;
  runFor(0.5);
  CHECK(!pumpOn('A') && results("TANK_LOW") == 1 && safety("TANK_LOW") == 1);
  for (const Message& m : messages) {
    if (m.name == "suiz_safety" && m.args[2] == "TANK_LOW") CHECK(!m.pumpA);
  }
}

static void aSlowMessageForOneBedDoesNotFailTheOther() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 335, 60) == "OK");
  runFor(5);
  pins[PIN_FLOAT_B] = HIGH;
  runFor(1.9);
  blockNextNotifyMs = 5000;  // B's TANK_LOW hangs while A's water keeps flowing
  runFor(6);
  CHECK(safety("TANK_LOW") == 1 && pumpOn('A') && safety("NO_FLOW") == 0);
  runFor(20);
  CHECK(!pumpOn('A') && results("OK") == 1 && resultPulses() == 335);
}

static void missingFlowIsStillCaughtAfterASlowMessage() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 7.5, 1);  // the water stops during the hang
  CHECK(ask("A", 1, 335, 60) == "OK");
  runFor(5);
  pins[PIN_FLOAT_B] = HIGH;
  runFor(1.9);
  blockNextNotifyMs = 5000;
  runFor(5.2);
  CHECK(safety("TANK_LOW") == 1);
  runFor(3.1);
  CHECK(!pumpOn('A') && results("NO_FLOW") == 1);
}

static void bothTanksEmptyStopThePumpBeforeAnyMessage() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_B, 13, 0.5, 0, 100, 1);
  CHECK(ask("B", 1, 1000, 60) == "OK");
  runFor(5);
  pins[PIN_FLOAT_A] = pins[PIN_FLOAT_B] = HIGH;
  runFor(1.9);
  blockNextNotifyMs = 20000;  // A's message hangs; B's pump must already be off
  runFor(0.5);
  CHECK(!pumpOn('B') && safety("TANK_LOW") == 2 && results("TANK_LOW") == 1);
  for (const Message& m : messages) {
    if (m.name == "suiz_safety" && m.args[2] == "TANK_LOW") CHECK(!m.pumpB);
  }
  CHECK(resultMs() >= 6900 && resultMs() <= 7100);
}

static void aFloatBounceAfterASlowMessageIsFiltered() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_B, 13, 0.5, 0, 100, 1);
  CHECK(ask("B", 1, 1000, 60) == "OK");
  runFor(5);
  pins[PIN_FLOAT_A] = HIGH;
  runFor(1.9);
  const uint64_t about = simUs + 100000 + 5000000;  // when A's message returns
  edges.push_back({about - 30000, PIN_FLOAT_B, HIGH});
  edges.push_back({about + 30000, PIN_FLOAT_B, LOW});
  std::stable_sort(edges.begin() + (long)nextEdge, edges.end(),
                   [](const Edge& a, const Edge& b) { return a.us < b.us; });
  blockNextNotifyMs = 5000;
  runFor(6);
  CHECK(pumpOn('B') && safety("TANK_LOW") == 1);
}

static void heartbeatLossAfterASlowMessageReportsTheRealRunTime() {
  bootWithHeartbeat();
  beating = false;
  Bridge.heartbeat(1, 99);
  addSignal(PIN_FLOW_B, 13, 0.5, 0, 200, 1);
  runFor(20);
  CHECK(ask("B", 1, 2900, 60) == "OK");
  runFor(38);
  pins[PIN_FLOAT_A] = HIGH;  // its 2 s filter ends in the pass that sees 60 s without a beat
  blockNextNotifyMs = 0;
  runFor(1.9);
  blockNextNotifyMs = 10000;
  runFor(11);
  CHECK(!pumpOn('B') && results("HEARTBEAT_LOST") == 1);
  CHECK(resultMs() >= 39900 && resultMs() <= 40100);
}

static void aLongHangIsNotAHeartbeatLoss() {
  // Worst case: the beats are handled only after the hang.
  bootWithHeartbeat();
  runFor(14.5);
  pins[PIN_FLOAT_A] = HIGH;
  runFor(1.9);
  blockNextNotifyMs = 40000;
  runFor(45);
  CHECK(safety("TANK_LOW") == 1 && safety("HEARTBEAT_LOST") == 0);
  runFor(20);
  pins[PIN_FLOAT_A] = LOW;
  runFor(3);
  pins[PIN_FLOAT_A] = HIGH;
  runFor(1.9);
  blockNextNotifyMs = 70000;  // 60 s without a handled beat is a loss, and it ends by itself
  runFor(75);
  CHECK(safety("HEARTBEAT_LOST") == 1);
  CHECK(ask("B", 1, 300, 60) == "OK");
}

// Every stop condition of a running dose must work while the loop is stuck in a message.
static double secondsUntilOff(char bed, double atMost) {
  const uint64_t from = simUs;
  while (pumpOn(bed) && simUs - from < (uint64_t)(atMost * 1e6)) advanceTo(simUs + 10000);
  return (double)(simUs - from) / 1e6;
}

static void aStuckLoopStillStopsAtTheTarget() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 10, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 100, 60) == "OK");
  CHECK(std::abs(secondsUntilOff('A', 50) - 10) < 0.3);
  advanceTo(simUs + 30000000ULL);
  runFor(1);
  CHECK(results("OK") == 1 && resultMs() > 9700 && resultMs() < 10300);
}

static void aStuckLoopStillStopsWithoutFlow() {
  bootWithHeartbeat();
  CHECK(ask("A", 1, 100, 60) == "OK");
  CHECK(std::abs(secondsUntilOff('A', 50) - 3) < 0.1);
  runFor(1);
  CHECK(results("NO_FLOW") == 1 && safety("NO_FLOW") == 1);
}

static void aStuckLoopStillStopsOnAnEmptyTank() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 10, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 500, 60) == "OK");
  advanceTo(simUs + 5000000ULL);
  pins[PIN_FLOAT_A] = HIGH;
  CHECK(std::abs(secondsUntilOff('A', 50) - 2) < 0.1);
  runFor(1);
  CHECK(results("TANK_LOW") == 1 && safety("TANK_LOW") == 1);
}

static void aStuckLoopStillStopsWithoutAHeartbeat() {
  bootWithHeartbeat();
  runFor(14.5);  // the last beat was just sent
  beating = false;
  runFor(20);
  addSignal(PIN_FLOW_A, 10, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 2900, 60) == "OK");
  CHECK(std::abs(secondsUntilOff('A', 58) - 39.5) < 1);
  runFor(1);
  CHECK(results("HEARTBEAT_LOST") == 1 && safety("HEARTBEAT_LOST") == 1);
}

static void aFlappingFloatDuringALongHangLosesNoResult() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 10, 0.5, 0, 100, 1);
  CHECK(ask("A", 7, 100, 60) == "OK");
  for (int i = 0; i < 200; i++) {  // far more events than the queue can hold
    advanceTo(simUs + 2500000ULL);
    pins[PIN_FLOAT_B] = pins[PIN_FLOAT_B] == LOW ? HIGH : LOW;
  }
  runFor(1);
  CHECK(countOf("suiz_irrigation_result") == 1 && results("OK") == 1);
  CHECK(last("suiz_irrigation_result").args[1] == "7");
  CHECK(safety("TANK_LOW") > 5);
}

static void aSlowStartIsNotAHeartbeatLoss() {
  // Bridge.begin() waits for Linux; the 60 s start when setup is done.
  slowBeginMs = 90000;
  boot();
  CHECK(messages[0].args[2] == "BOOT");
  runFor(20);
  beating = true;
  runFor(5);
  CHECK(safety("HEARTBEAT_LOST") == 0 && ask("A", 1, 300, 60) == "OK");
}

static void aStuckLoopReportsWhenThePumpStopped() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 31, 1);  // the water stops with the pump
  CHECK(ask("A", 1, 2900, 30) == "OK");
  runFor(5);
  advanceTo(simUs + 600000000ULL);  // the loop is stuck for 10 minutes
  runFor(1);
  CHECK(results("MAX_RUNTIME") == 1 && safety("NO_FLOW") == 0);
  CHECK(resultMs() >= 30000 && resultMs() <= 30050);
  runFor(1201);
  cutSignals();
  addSignal(PIN_FLOW_A, 13, 0.5, 0, 100, 2);
  CHECK(ask("A", 2, 130, 60) == "OK");  // the next run reports its own time
  runFor(15);
  CHECK(results("OK") == 1 && resultMs() > 9000 && resultMs() < 11000);
}

static void aNormalRunReachesItsTarget() {
  bootWithHeartbeat();
  for (int run = 1; run <= 3; run++) {
    cutSignals();
    addSignal(PIN_FLOW_A, 13, 0.5, 0, 100, (unsigned)run);
    CHECK(ask("A", run, 335, 60) == "OK");
    runFor(20);
    CHECK(pumpOn('A'));
    runFor(8);
    CHECK(!pumpOn('A') && results("OK") == run);
    runFor(1201);
  }
}

static void withoutTheControlThreadNothingRuns() {
  stackAvailable = false;
  bootWithHeartbeat();
  CHECK(ask("A", 1, 300, 60) == "BUSY" && !pumpOn('A'));
}

static void pumpNoiseOnTheFloatPinsIsFiltered() {  // 20 Dec: spikes on D4/D5 as well
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 10, 0.5, 0, 200, 1);
  addSignal(PIN_FLOAT_A, 0, 0, 4700, 30, 2);
  CHECK(ask("A", 1, 2900, 60) == "OK");
  runFor(20);
  CHECK(pumpOn('A') && safety("TANK_LOW") == 0);  // water present: noise is no empty tank
  edges.clear();
  nextEdge = 0;
  pins[PIN_FLOAT_A] = HIGH;
  addSignal(PIN_FLOW_A, 10, 0.5, 0, 200, 3);
  addSignal(PIN_FLOAT_A, 0, 0, 4700, 30, 4);
  const double off = secondsUntilOff('A', 30);
  CHECK(off >= 1.9 && off < 3.5);
}

static void aReadingShowsAPumpThatStartedMeanwhile() {
  bootWithHeartbeat();
  runFor(50);
  duringAdc = [] { CHECK(ask("A", 1, 300, 60) == "OK"); };
  const int before = countOf("suiz_reading", 1, "A");
  while (countOf("suiz_reading", 1, "A") == before) runFor(0.01);
  for (auto it = messages.rbegin(); it != messages.rend(); ++it) {
    if (it->name == "suiz_reading" && it->args[1] == "A") { CHECK(it->args[10] == "1"); break; }
  }
}

static void anAdcErrorIsSentAsUnreadable() {
  bootWithHeartbeat();
  adcValue = -22;
  runFor(61);
  const Message& m = last("suiz_reading");
  CHECK(m.args[4] == "-1" && m.args[5] == "-1" && m.args[6] == "1" && m.args[7] == "1");
}

static void theWatchdogNeedsTheControlThread() {
  boot();
  runFor(1);
  CHECK(watchdogOn && simUs - watchdogFedUs < 10000);
  beating = true;
  runFor(5);
  advanceTo(simUs + 100000000ULL);  // a stuck loop is no reason to restart
  CHECK(simUs - watchdogFedUs < 10000);
  controlEntry = nullptr;
  runFor(1);
  CHECK(simUs - watchdogFedUs > 900000);
}

static void aLongHeartbeatLossRecoversWithoutAReset() {
  // A reset would leave the MCU in the loader until someone starts the app.
  bootWithHeartbeat();
  beating = false;
  for (int minute = 0; minute < 30; minute++) {
    runFor(60);
    CHECK(simUs - watchdogFedUs < 10000);
  }
  CHECK(safety("HEARTBEAT_LOST") == 1 && ask("A", 1, 300, 60) == "BUSY");
  beating = true;
  runFor(1);
  CHECK(ask("A", 2, 300, 60) == "OK");
}

static void aSilentControlThreadStopsNewRuns() {
  bootWithHeartbeat();
  controlEntry = nullptr;  // the thread no longer runs
  runFor(2);
  CHECK(ask("A", 1, 300, 60) == "BUSY" && !pumpOn('A'));
}

static void flowIsCountedThroughPumpNoise() {  // #88
  struct Case { double hz, duty, spikes; };
  const Case cases[] = {{4, .5, 450},  {13, .5, 0},    {13, .5, 450},  {13, .3, 125},
                        {27, .3, 450}, {49, .3, 450},  {49, .6, 450},  {68.6, .3, 450},
                        {68.6, .5, 450}, {68.6, .6, 125},
                        // 452 counts/s behind the old 2 ms dead time is up to ~4700 real spikes/s
                        {6.6, .5, 4700}, {13, .5, 4700}, {27, .3, 4700}, {68.6, .3, 4700}};
  bootWithHeartbeat();
  unsigned seed = 10;
  for (const Case& c : cases) {
    runFor(61);
    const long activeBefore = reportedPulses("A"), passiveBefore = reportedPulses("B");
    cutSignals();
    const int real = addSignal(PIN_FLOW_A, c.hz, c.duty, c.spikes, 30, seed++);
    addSignal(PIN_FLOW_B, 0, 0, c.spikes, 30, seed++);
    runFor(122);
    const long counted = reportedPulses("A") - activeBefore;
    std::printf("%.1f Hz, duty %.1f, %.0f spikes/s: real %d, counted %ld\n", c.hz, c.duty, c.spikes,
                real, counted);
    CHECK(std::labs(counted - real) <= 1 + real / 200);
    CHECK(reportedPulses("B") == passiveBefore);
  }
}

static void aConstantLevelIsNotFlow() {  // #88
  pins[PIN_FLOW_A] = HIGH;  // starts HIGH, e.g. the rotor magnet at the sensor or a cut wire
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 0, 0, 450, 120, 5);
  runFor(182);
  CHECK(reportedPulses("A") == 0);
}

static void aNoisyDoseRunsToItsRealTarget() {  // 20 Dec: 645 pulses "reached" in 1.46 s
  bootWithHeartbeat();
  addSignal(PIN_FLOW_B, 6.6, 0.5, 450, 100, 7);  // 0.21 L/min at 1896 pulses/L
  addSignal(PIN_FLOW_A, 0, 0, 450, 100, 8);
  CHECK(ask("B", 1, 322, 60) == "OK");
  runFor(55);
  CHECK(results("OK") == 1 && resultPulses() == 322);
  CHECK(resultMs() > 47000 && resultMs() < 50500);
}

static void limitsBetweenRunsAreKept() {
  bootWithHeartbeat();
  addSignal(PIN_FLOW_A, 60, 0.5, 0, 100, 1);
  CHECK(ask("A", 1, 1500, 60) == "OK" && ask("B", 2, 300, 60) == "BUSY");
  runFor(30);
  CHECK(results("OK") == 1);
  CHECK(ask("A", 3, 300, 60) == "MIN_INTERVAL");
  runFor(1201);
  CHECK(ask("A", 4, 1600, 60) == "DAILY_LIMIT");
  CHECK(ask("C", 5, 300, 60) == "BAD_ARGS" && ask("A", 6, 0, 60) == "BAD_ARGS");
}

int main(int argc, char** argv) {
  const std::map<std::string, void (*)()> scenarios = {
      {"boot_keeps_pumps_off", bootKeepsPumpsOff},
      {"nothing_runs_before_the_first_heartbeat", nothingRunsBeforeTheFirstHeartbeat},
      {"healthy_start_has_no_false_heartbeat_loss", healthyStartHasNoFalseHeartbeatLoss},
      {"normal_sampling_after_the_first_heartbeat", normalSamplingAfterTheFirstHeartbeat},
      {"heartbeat_loss_stops_the_running_pump", heartbeatLossStopsTheRunningPump},
      {"empty_tank_stops_only_its_own_bed", emptyTankStopsOnlyItsOwnBed},
      {"missing_flow_stops_and_locks_on_the_second_time", missingFlowStopsAndLocksOnTheSecondTime},
      {"noise_does_not_hide_missing_flow", noiseDoesNotHideMissingFlow},
      {"time_limit_stops_the_pump", timeLimitStopsThePump},
      {"a_stuck_bridge_cannot_keep_the_pump_on", aStuckBridgeCannotKeepThePumpOn},
      {"a_slow_bridge_does_not_delay_a_safety_stop", aSlowBridgeDoesNotDelayASafetyStop},
      {"a_slow_message_for_one_bed_does_not_fail_the_other", aSlowMessageForOneBedDoesNotFailTheOther},
      {"missing_flow_is_still_caught_after_a_slow_message", missingFlowIsStillCaughtAfterASlowMessage},
      {"both_tanks_empty_stop_the_pump_before_any_message", bothTanksEmptyStopThePumpBeforeAnyMessage},
      {"a_float_bounce_after_a_slow_message_is_filtered", aFloatBounceAfterASlowMessageIsFiltered},
      {"heartbeat_loss_after_a_slow_message_reports_the_real_run_time", heartbeatLossAfterASlowMessageReportsTheRealRunTime},
      {"a_long_hang_is_not_a_heartbeat_loss", aLongHangIsNotAHeartbeatLoss},
      {"a_stuck_loop_still_stops_at_the_target", aStuckLoopStillStopsAtTheTarget},
      {"a_stuck_loop_still_stops_without_flow", aStuckLoopStillStopsWithoutFlow},
      {"a_stuck_loop_still_stops_on_an_empty_tank", aStuckLoopStillStopsOnAnEmptyTank},
      {"a_stuck_loop_still_stops_without_a_heartbeat", aStuckLoopStillStopsWithoutAHeartbeat},
      {"a_flapping_float_during_a_long_hang_loses_no_result", aFlappingFloatDuringALongHangLosesNoResult},
      {"a_slow_start_is_not_a_heartbeat_loss", aSlowStartIsNotAHeartbeatLoss},
      {"a_stuck_loop_reports_when_the_pump_stopped", aStuckLoopReportsWhenThePumpStopped},
      {"a_normal_run_reaches_its_target", aNormalRunReachesItsTarget},
      {"without_the_control_thread_nothing_runs", withoutTheControlThreadNothingRuns},
      {"pump_noise_on_the_float_pins_is_filtered", pumpNoiseOnTheFloatPinsIsFiltered},
      {"a_reading_shows_a_pump_that_started_meanwhile", aReadingShowsAPumpThatStartedMeanwhile},
      {"an_adc_error_is_sent_as_unreadable", anAdcErrorIsSentAsUnreadable},
      {"the_watchdog_needs_the_control_thread", theWatchdogNeedsTheControlThread},
      {"a_long_heartbeat_loss_recovers_without_a_reset", aLongHeartbeatLossRecoversWithoutAReset},
      {"a_silent_control_thread_stops_new_runs", aSilentControlThreadStopsNewRuns},
      {"flow_is_counted_through_pump_noise", flowIsCountedThroughPumpNoise},
      {"a_constant_level_is_not_flow", aConstantLevelIsNotFlow},
      {"a_noisy_dose_runs_to_its_real_target", aNoisyDoseRunsToItsRealTarget},
      {"limits_between_runs_are_kept", limitsBetweenRunsAreKept},
  };
  if (argc != 2 || scenarios.count(argv[1]) == 0) {
    std::printf("usage: scenarios <name>\n");
    return 2;
  }
  scenarios.at(argv[1])();
  return 0;
}
