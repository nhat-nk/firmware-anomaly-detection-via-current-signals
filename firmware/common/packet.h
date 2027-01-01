// Gói tin nút IoT gửi cho trạm thu. Nút và trạm thu dùng chung tệp này để hiểu đúng cùng một gói.
#pragma once

#include <stdint.h>
#include <stdio.h>
#include <string.h>

// Địa chỉ cố định của trạm thu. Bo nào làm trạm thu cũng nhận địa chỉ này,
// nên nút không cần biết trạm thu đang là bo 1 hay bo 3.
const uint8_t RECEIVER_MAC[6] = {0x02, 0x4E, 0x55, 0x54, 0x00, 0x01};
const uint8_t RADIO_CHANNEL = 1;

const uint32_t READING_MAGIC = 0x4E555431;  // gói số liệu bình thường
const int16_t NO_VALUE = -32768;            // DHT11 chưa đọc được lần nào

struct __attribute__((packed)) Packet {
  uint32_t magic;
  char version[8];        // phiên bản mà firmware tự nhận
  uint8_t mode;           // 1 là T1, 2 là T2
  uint8_t reset_reason;   // lý do khởi động lần này, 9 là tụt áp
  uint16_t brownouts;     // tổng số lần tụt áp, lưu trong flash của nút
  uint32_t boot_count;    // tổng số lần khởi động, lưu trong flash của nút
  uint32_t seq;           // số thứ tự gói, đếm lại từ 0 sau mỗi lần khởi động
  uint32_t uptime_ms;     // đã chạy bao lâu từ lần khởi động này
  int16_t temp_x10;       // nhiệt độ nhân 10
  int16_t humidity_x10;   // độ ẩm nhân 10
  uint16_t dht_errors;    // số lần đọc DHT11 bị lỗi
  uint16_t send_errors;   // số lần gửi không được trạm thu xác nhận
};

inline bool is_reading(const uint8_t *data, int size) {
  uint32_t magic = 0;
  if (size != (int)sizeof(Packet)) return false;
  memcpy(&magic, data, sizeof(magic));
  return magic == READING_MAGIC;
}

// Viết một gói thành một dòng cho máy tính đọc. Trả về số ký tự.
inline int format_packet(char *line, size_t size, uint32_t received_ms, int rssi, const Packet &p) {
  char version[sizeof(p.version) + 1] = {};
  memcpy(version, p.version, sizeof(p.version));
  return snprintf(line, size, "N,%lu,%s,%u,%lu,%u,%u,%lu,%lu,%d,%d,%u,%u,%d\n",
                  (unsigned long)received_ms, version, p.mode, (unsigned long)p.boot_count,
                  p.reset_reason, p.brownouts, (unsigned long)p.seq, (unsigned long)p.uptime_ms,
                  p.temp_x10, p.humidity_x10, p.dht_errors, p.send_errors, rssi);
}
