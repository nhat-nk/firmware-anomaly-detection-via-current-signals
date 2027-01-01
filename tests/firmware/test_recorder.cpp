// Kiểm thử recorder.h trên máy tính. test_firmware_logger.py dịch tệp này và chạy từng phần.
#include "recorder.h"

#include <string.h>

#include <string>

#define CHECK(condition)                              \
  if (!(condition)) {                                 \
    printf("Sai o dong %d: %s\n", __LINE__, #condition); \
    return 1;                                         \
  }

static Sample numbered(uint32_t seq) {
  Sample sample = {seq, 0, 0, 0, 0};
  return sample;
}

static SampleQueue queue;

static int new_sample_is_bit_3() {
  CHECK(has_new_sample(0x0008));
  CHECK(!has_new_sample(0xFFF7));
  return 0;
}

static int normal_sample_has_no_flag() {
  CHECK(sample_flags(2400, 1100) == 0);
  CHECK(sample_flags(-2400, 1100) == 0);
  return 0;
}

static int both_limits_are_out_of_range() {
  CHECK(sample_flags(32767, 1100) == FLAG_RANGE);
  CHECK(sample_flags(-32768, 1100) == FLAG_RANGE);
  CHECK(sample_flags(32766, 1100) == 0);
  return 0;
}

static int one_sample_can_have_two_flags() {
  CHECK(sample_flags(2400, 5000) == FLAG_LATE);
  CHECK(sample_flags(32767, 5000) == (FLAG_RANGE | FLAG_LATE));
  return 0;
}

static int each_flag_has_its_own_bit() {
  const uint8_t flags[] = {FLAG_I2C, FLAG_RANGE, FLAG_NO_SAMPLE, FLAG_LATE, FLAG_OVERFLOW};
  uint8_t seen = 0;
  for (uint8_t flag : flags) {
    CHECK(flag != 0 && (seen & flag) == 0);
    seen |= flag;
  }
  return 0;
}

static int queue_keeps_order() {
  Sample out;
  CHECK(queue.push(numbered(1)) && queue.push(numbered(2)));
  CHECK(queue.pop(out) && out.seq == 1);
  CHECK(queue.pop(out) && out.seq == 2);
  CHECK(!queue.pop(out));
  return 0;
}

static int full_queue_keeps_old_samples() {
  Sample out;
  for (uint32_t i = 0; i < SampleQueue::SIZE; i++) CHECK(queue.push(numbered(i)));
  CHECK(!queue.push(numbered(9999)));
  for (uint32_t i = 0; i < SampleQueue::SIZE; i++) CHECK(queue.pop(out) && out.seq == i);
  CHECK(!queue.pop(out));
  return 0;
}

static int queue_reuses_free_slots() {
  Sample out;
  // Đẩy vị trí đầu hàng tới sát cuối mảng, rồi thêm vài mẫu để hàng đợi phải quay vòng.
  for (uint32_t i = 0; i < SampleQueue::SIZE - 1; i++) CHECK(queue.push(numbered(i)) && queue.pop(out));
  for (uint32_t i = 100; i < 105; i++) CHECK(queue.push(numbered(i)));
  for (uint32_t i = 100; i < 105; i++) CHECK(queue.pop(out) && out.seq == i);
  return 0;
}

static int line_has_six_columns() {
  char line[64];
  Sample sample = {7, 1000000, -2400, 1, 8};
  CHECK(format_line(line, sizeof(line), "00ab12cd", sample) == (int)strlen(line));
  CHECK(strcmp(line, "00ab12cd,7,1000000,-2400,1,8\n") == 0);
  return 0;
}

static int time_does_not_wrap_after_71_minutes() {
  char line[64];
  Sample sample = {4000000, 4400000000LL, 2400, 0, 0};
  format_line(line, sizeof(line), "a1", sample);
  CHECK(strcmp(line, "a1,4000000,4400000000,2400,0,0\n") == 0);
  return 0;
}

#define RUN(name) \
  if (std::string(argv[1]) == #name) return name();

int main(int argc, char **argv) {
  if (argc != 2) return 2;
  RUN(new_sample_is_bit_3)
  RUN(normal_sample_has_no_flag)
  RUN(both_limits_are_out_of_range)
  RUN(one_sample_can_have_two_flags)
  RUN(each_flag_has_its_own_bit)
  RUN(queue_keeps_order)
  RUN(full_queue_keeps_old_samples)
  RUN(queue_reuses_free_slots)
  RUN(line_has_six_columns)
  RUN(time_does_not_wrap_after_71_minutes)
  return 2;
}
