#pragma once
enum { DHT22 = 22 };
class DHT {
 public:
  DHT(int, int) {}
  void begin() {}
  float readTemperature() { return 17.5f; }
  float readHumidity() { return 40.0f; }
};
