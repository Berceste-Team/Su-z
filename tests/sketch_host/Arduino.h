// Host stand-in for the parts of the Arduino and Zephyr API that sketch.ino uses.
// Time, pins and the Bridge are simulated in scenarios.cpp; nothing here is shipped.
#pragma once
#include <cmath>
#include <cstdint>
#include <string>

using std::isnan;  // global in the Arduino core; GCC on Linux needs this

enum { LOW = 0, HIGH = 1 };
enum { INPUT = 0, OUTPUT = 1, INPUT_PULLUP = 2 };
enum { CHANGE = 2, FALLING = 3, RISING = 4 };
enum { LED_BUILTIN = 13, A0 = 14, A1 = 15, A2 = 16, A3 = 17 };

class String {
 public:
  String(const char* text = "") : text_(text) {}
  bool operator==(const char* other) const { return text_ == other; }
  const std::string& str() const { return text_; }

 private:
  std::string text_;
};

unsigned long millis();
unsigned long micros();
void pinMode(int pin, int mode);
void digitalWrite(int pin, int level);
int digitalRead(int pin);
int analogRead(int pin);
void analogReadResolution(int bits);
int digitalPinToInterrupt(int pin);
void attachInterrupt(int pin, void (*handler)(), int mode);
void noInterrupts();
void interrupts();
