// Phần xử lý của nút IoT không phụ thuộc bo mạch, nên kiểm thử được trên máy tính.
#pragma once

#include <stdint.h>

const uint32_t READ_MS = 2000;       // đọc DHT11 và xử lý số liệu mỗi 2 giây
const uint32_t SEND_MIN_MS = 8000;   // hai lần gửi cách nhau ngẫu nhiên từ 8 đến 12 giây
const uint32_t SEND_MAX_MS = 12000;
const uint32_t BUTTON_STABLE_MS = 30;  // nút nhấn phải giữ yên bao lâu mới được tính

// Thời gian bận tính theo phần trăm của một lõi CPU.
inline uint32_t busy_ms(uint32_t period_ms, uint32_t cpu_percent) {
  return period_ms * cpu_percent / 100;
}

inline uint32_t work_percent(uint8_t mode) { return mode == 2 ? 20 : 5; }

inline uint32_t next_send_delay(uint32_t random_value) {
  return SEND_MIN_MS + random_value % (SEND_MAX_MS - SEND_MIN_MS + 1);
}

// Đã tới giờ hẹn chưa. Viết bằng phép trừ để vẫn đúng khi millis() quay về 0 sau 49 ngày.
inline bool is_due(uint32_t now_ms, uint32_t due_ms) { return (int32_t)(now_ms - due_ms) >= 0; }

// Nút nhấn cơ khí bị rung khi nhấn và thả. Lớp này chỉ tính một lần cho mỗi lần nhấn.
class Button {
 public:
  bool pressed(bool is_down, uint32_t now_ms) {
    if (is_down != last_down_) {
      last_down_ = is_down;
      changed_ms_ = now_ms;
    }
    if (is_down == stable_down_ || now_ms - changed_ms_ < BUTTON_STABLE_MS) return false;
    stable_down_ = is_down;
    return stable_down_;
  }

 private:
  bool last_down_ = false;
  bool stable_down_ = false;
  uint32_t changed_ms_ = 0;
};
