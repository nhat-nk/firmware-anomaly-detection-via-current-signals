// Đổi 9 byte đọc từ DS18B20 sang độ C. Không phụ thuộc bo mạch nên kiểm thử được trên máy tính.
#pragma once

#include <stdint.h>

const int SCRATCHPAD_SIZE = 9;

// Mã kiểm tra CRC-8 của chuẩn 1-Wire. Cảm biến gửi kèm mã này ở byte cuối.
inline uint8_t crc8(const uint8_t *data, int size) {
  uint8_t crc = 0;
  for (int i = 0; i < size; i++) {
    crc ^= data[i];
    for (int bit = 0; bit < 8; bit++) crc = crc & 1 ? (crc >> 1) ^ 0x8C : crc >> 1;
  }
  return crc;
}

// Trả về false khi dữ liệu sai hoặc dây bị chập xuống GND (mọi byte bằng 0).
inline bool decode_temperature(const uint8_t *scratchpad, float &celsius) {
  if (scratchpad[4] == 0 || crc8(scratchpad, 8) != scratchpad[8]) return false;
  int16_t raw = (int16_t)((scratchpad[1] << 8) | scratchpad[0]);
  celsius = raw / 16.0f;
  return true;
}
