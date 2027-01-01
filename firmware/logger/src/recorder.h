// Phần xử lý của bộ ghi, không phụ thuộc bo mạch nên kiểm thử được trên máy tính.
#pragma once

#include <stdint.h>
#include <stdio.h>

// Mỗi lỗi một bit, nên một mẫu có thể mang nhiều lỗi cùng lúc.
const uint8_t FLAG_I2C = 1;        // đọc cảm biến thất bại
const uint8_t FLAG_RANGE = 2;      // vượt thang đo
const uint8_t FLAG_NO_SAMPLE = 4;  // cảm biến không có mẫu mới
const uint8_t FLAG_LATE = 8;       // lấy mẫu trễ
const uint8_t FLAG_OVERFLOW = 16;  // hàng đợi đầy, có mẫu bị bỏ ngay trước mẫu này

const int64_t PERIOD_US = 1100;            // chu kỳ đo của INA226
const int64_t LATE_US = PERIOD_US * 3 / 2;  // xa hơn mức này là lấy mẫu trễ

struct Sample {
  uint32_t seq;
  int64_t t_us;
  int16_t shunt_raw;
  uint8_t marker;
  uint8_t flag;
};

// Bit 3 của thanh ghi 06h bằng 1 khi INA226 vừa đo xong một mẫu.
bool has_new_sample(uint16_t mask_register) {
  return (mask_register & (1 << 3)) != 0;
}

// Lỗi của một mẫu đọc được, gộp bằng phép OR. 0 là không có lỗi.
uint8_t sample_flags(int16_t shunt_raw, int64_t gap_us) {
  uint8_t flag = 0;
  if (shunt_raw == INT16_MAX || shunt_raw == INT16_MIN) flag |= FLAG_RANGE;
  if (gap_us > LATE_US) flag |= FLAG_LATE;
  return flag;
}

// Hàng đợi: mẫu vào trước ra trước. Đầy thì từ chối mẫu mới, không ghi đè mẫu cũ.
class SampleQueue {
 public:
  static const int SIZE = 2048;

  bool push(const Sample &sample) {
    if (count_ == SIZE) return false;
    items_[(first_ + count_) % SIZE] = sample;
    count_++;
    return true;
  }

  bool pop(Sample &sample) {
    if (count_ == 0) return false;
    sample = items_[first_];
    first_ = (first_ + 1) % SIZE;
    count_--;
    return true;
  }

 private:
  Sample items_[SIZE];
  int first_ = 0;
  int count_ = 0;
};

// Viết một mẫu thành một dòng CSV, trả về số ký tự.
int format_line(char *line, size_t size, const char *boot_id, const Sample &s) {
  return snprintf(line, size, "%s,%lu,%lld,%d,%u,%u\n", boot_id, (unsigned long)s.seq,
                  (long long)s.t_us, s.shunt_raw, s.marker, s.flag);
}
