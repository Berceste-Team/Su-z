#pragma once
#include <functional>
#include <map>
#include <sstream>
#include <string>
#include <vector>
#include "Arduino.h"

struct Message {
  std::string name;
  std::vector<std::string> args;
  uint32_t atMs;
  bool pumpA, pumpB;  // pump outputs at the moment the sketch called notify
};

void deliver(const Message& message);  // scenarios.cpp: records it and models a slow Bridge

class BridgeStub {
 public:
  bool begin() { return true; }
  template <typename... Args>
  void notify(const char* name, Args... args) {
    Message message{name, {}, (uint32_t)millis(), digitalRead(10) == HIGH, digitalRead(11) == HIGH};
    (message.args.push_back(text(args)), ...);
    deliver(message);
  }
  bool provide_safe(const char*, String (*f)(int, int32_t, String, int32_t, int32_t)) {
    irrigate = f;
    return true;
  }
  bool provide_safe(const char*, void (*f)(int, int32_t)) { heartbeat = f; return true; }
  bool provide_safe(const char*, String (*f)(int, String)) { resetLock = f; return true; }

  String (*irrigate)(int, int32_t, String, int32_t, int32_t) = nullptr;
  void (*heartbeat)(int, int32_t) = nullptr;
  String (*resetLock)(int, String) = nullptr;

 private:
  template <typename T>
  static std::string text(T value) {
    std::ostringstream out;
    out << value;
    return out.str();
  }
};
extern BridgeStub Bridge;
