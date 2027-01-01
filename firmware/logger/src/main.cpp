// Bộ ghi trên bo 2: đọc INA226, gắn số thứ tự và thời gian, gửi từng dòng CSV về máy tính.
// Dòng bắt đầu bằng # là thông báo. Nhiệt độ phòng từ DS18B20 nằm trong dòng "# temp", 10 giây một lần.
#include <Arduino.h>
#include <Wire.h>
#include <esp_random.h>
#include <esp_timer.h>

#include "ds18b20.h"
#include "recorder.h"

const int SDA_PIN = 14;
const int SCL_PIN = 21;
const int TEMPERATURE_PIN = 47;  // cần điện trở kéo lên 3V3, khoảng 4,7 kΩ
const uint32_t I2C_HZ = 400000;
const uint32_t BAUD = 921600;

const uint8_t INA226_ADDRESS = 0x40;
const uint8_t REG_CONFIG = 0x00;
const uint8_t REG_SHUNT = 0x01;
const uint8_t REG_MASK = 0x06;
const uint16_t CONFIG_SHUNT_ONLY = 0x4125;  // chỉ đo shunt, 1,1 ms mỗi mẫu, không lấy trung bình

const int64_t NO_SAMPLE_US = 5 * PERIOD_US;
const int LINE_SIZE = 64;
const uint32_t TEMPERATURE_PERIOD_MS = 10000;

SampleQueue waiting;
char boot_id[9];
uint32_t next_seq = 0;
int64_t last_us = 0;
bool overflowed = false;

uint32_t i2c_errors = 0;
uint32_t late_samples = 0;
uint32_t dropped_samples = 0;
uint32_t temperature_errors = 0;

struct Temperature {
  int64_t t_us;
  float celsius;
  bool ok;
};
QueueHandle_t temperatures;
portMUX_TYPE bus_lock = portMUX_INITIALIZER_UNLOCKED;

bool write_register(uint8_t reg, uint16_t value) {
  Wire.beginTransmission(INA226_ADDRESS);
  Wire.write(reg);
  Wire.write((uint8_t)(value >> 8));
  Wire.write((uint8_t)(value & 0xFF));
  return Wire.endTransmission() == 0;
}

bool read_register(uint8_t reg, uint16_t &value) {
  Wire.beginTransmission(INA226_ADDRESS);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(INA226_ADDRESS, (size_t)2) != 2) return false;
  uint8_t high = Wire.read();
  uint8_t low = Wire.read();
  value = (uint16_t)((high << 8) | low);
  return true;
}

bool start_sensor() {
  uint16_t config = 0;
  return write_register(REG_CONFIG, CONFIG_SHUNT_ONLY) && read_register(REG_CONFIG, config) &&
         config == CONFIG_SHUNT_ONLY;
}

void store(int64_t t_us, int16_t shunt_raw, uint8_t flag) {
  if (overflowed) flag |= FLAG_OVERFLOW;
  // Cột marker giữ lại cho đúng định dạng tệp, luôn bằng 0 vì không còn dây đánh dấu.
  Sample sample = {next_seq++, t_us, shunt_raw, 0, flag};
  overflowed = !waiting.push(sample);
  if (overflowed) dropped_samples++;
  last_us = t_us;
}

void read_sensor() {
  uint16_t mask = 0;
  uint16_t raw = 0;
  bool ok = read_register(REG_MASK, mask);
  int64_t now_us = esp_timer_get_time();
  bool fresh = ok && has_new_sample(mask);
  if (fresh) ok = read_register(REG_SHUNT, raw);

  int64_t gap_us = now_us - last_us;
  if (!ok) {
    if (gap_us < PERIOD_US) return;
    i2c_errors++;
    store(now_us, 0, FLAG_I2C);
  } else if (fresh) {
    uint8_t flag = sample_flags((int16_t)raw, gap_us);
    if (flag & FLAG_LATE) late_samples++;
    store(now_us, (int16_t)raw, flag);
  } else if (gap_us > NO_SAMPLE_US) {
    store(now_us, 0, FLAG_NO_SAMPLE);
  }
}

// Các hàm bus_... nói chuyện với DS18B20 theo chuẩn 1-Wire. Mỗi bit dài khoảng 70 µs và
// không được ngắt giữa chừng. Chúng chạy trên lõi 0 nên không làm chậm việc đọc INA226 ở lõi 1.
bool IRAM_ATTR bus_reset() {
  digitalWrite(TEMPERATURE_PIN, LOW);
  delayMicroseconds(480);
  portENTER_CRITICAL(&bus_lock);
  digitalWrite(TEMPERATURE_PIN, HIGH);
  delayMicroseconds(70);
  bool present = digitalRead(TEMPERATURE_PIN) == LOW;
  portEXIT_CRITICAL(&bus_lock);
  delayMicroseconds(410);
  return present;
}

bool IRAM_ATTR bus_bit(bool value) {
  portENTER_CRITICAL(&bus_lock);
  digitalWrite(TEMPERATURE_PIN, LOW);
  delayMicroseconds(value ? 3 : 60);
  digitalWrite(TEMPERATURE_PIN, HIGH);
  delayMicroseconds(8);
  bool received = digitalRead(TEMPERATURE_PIN) == HIGH;
  delayMicroseconds(value ? 55 : 5);
  portEXIT_CRITICAL(&bus_lock);
  return received;
}

// Gửi và nhận cùng lúc: muốn nhận một byte thì gửi 0xFF.
uint8_t bus_byte(uint8_t value) {
  uint8_t received = 0;
  for (int i = 0; i < 8; i++) received |= bus_bit(value >> i & 1) << i;
  return received;
}

bool read_temperature(float &celsius) {
  if (!bus_reset()) return false;
  bus_byte(0xCC);  // trên dây chỉ có một cảm biến nên không cần địa chỉ
  bus_byte(0x44);  // bắt đầu đo
  vTaskDelay(pdMS_TO_TICKS(800));
  if (!bus_reset()) return false;
  bus_byte(0xCC);
  bus_byte(0xBE);  // đọc kết quả
  uint8_t scratchpad[SCRATCHPAD_SIZE];
  for (uint8_t &value : scratchpad) value = bus_byte(0xFF);
  return decode_temperature(scratchpad, celsius);
}

void watch_temperature(void *) {
  TickType_t wake = xTaskGetTickCount();
  for (;;) {
    Temperature item = {0, 0, false};
    item.ok = read_temperature(item.celsius);
    item.t_us = esp_timer_get_time();
    xQueueSend(temperatures, &item, 0);
    vTaskDelayUntil(&wake, pdMS_TO_TICKS(TEMPERATURE_PERIOD_MS));
  }
}

void send_temperature() {
  Temperature item;
  if (Serial.availableForWrite() < LINE_SIZE || xQueueReceive(temperatures, &item, 0) != pdTRUE) return;
  if (item.ok) {
    Serial.printf("# temp t_us=%lld c=%.2f\n", (long long)item.t_us, item.celsius);
  } else {
    temperature_errors++;
    Serial.printf("# temp_error t_us=%lld\n", (long long)item.t_us);
  }
}

void send_waiting() {
  Sample sample;
  char line[LINE_SIZE];
  while (Serial.availableForWrite() >= LINE_SIZE && waiting.pop(sample)) {
    Serial.write((const uint8_t *)line, format_line(line, LINE_SIZE, boot_id, sample));
  }
}

void print_totals() {
  Serial.printf("# i2c_errors=%lu late=%lu dropped=%lu temp_errors=%lu\n",
                (unsigned long)i2c_errors, (unsigned long)late_samples,
                (unsigned long)dropped_samples, (unsigned long)temperature_errors);
}

void setup() {
  Serial.setTxBufferSize(4096);
  Serial.begin(BAUD);
  snprintf(boot_id, sizeof(boot_id), "%08lx", (unsigned long)esp_random());

  pinMode(TEMPERATURE_PIN, OUTPUT_OPEN_DRAIN);
  digitalWrite(TEMPERATURE_PIN, HIGH);
  temperatures = xQueueCreate(4, sizeof(Temperature));

  Wire.begin(SDA_PIN, SCL_PIN, I2C_HZ);
  while (!start_sensor()) {
    Serial.println("# khong thay INA226, kiem tra day noi");
    delay(1000);
  }
  Serial.printf("# logger boot_id=%s config=%04X\n", boot_id, CONFIG_SHUNT_ONLY);
  Serial.println("boot_id,seq,t_us,shunt_raw,marker,flag");
  last_us = esp_timer_get_time();
  xTaskCreatePinnedToCore(watch_temperature, "nhiet_do", 4096, nullptr, 1, nullptr, 0);
}

void loop() {
  read_sensor();
  send_waiting();
  send_temperature();
  if (Serial.read() == 's') print_totals();
}
