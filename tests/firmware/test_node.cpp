// Kiểm thử node_logic.h, packet.h và ds18b20.h trên máy tính.
#include <string>

#include "common/packet.h"
#include "logger/src/ds18b20.h"
#include "node/src/node_logic.h"

#define CHECK(condition)                              \
  if (!(condition)) {                                 \
    printf("Sai o dong %d: %s\n", __LINE__, #condition); \
    return 1;                                         \
  }

static int busy_time_follows_percent() {
  CHECK(busy_ms(READ_MS, work_percent(1)) == 100);
  CHECK(busy_ms(READ_MS, work_percent(2)) == 400);
  CHECK(busy_ms(500, 2) == 10);
  CHECK(busy_ms(500, 50) == 250);
  CHECK(busy_ms(500, 0) == 0);
  return 0;
}

static int send_delay_stays_between_8_and_12_seconds() {
  CHECK(next_send_delay(0) == 8000);
  CHECK(next_send_delay(4000) == 12000);
  CHECK(next_send_delay(4001) == 8000);
  for (uint32_t value = 0; value < 4000000000u; value += 99999989u) {
    CHECK(next_send_delay(value) >= 8000 && next_send_delay(value) <= 12000);
  }
  return 0;
}

static int due_time_survives_clock_wrap() {
  CHECK(!is_due(999, 1000) && is_due(1000, 1000) && is_due(1001, 1000));
  CHECK(!is_due(0xFFFFFFF0u, 5));  // giờ hẹn nằm sau lúc đồng hồ quay về 0
  CHECK(is_due(6, 5));
  return 0;
}

static int bouncing_button_counts_once() {
  Button button;
  int presses = 0;
  // Rung 5 ms, nhấn giữ 200 ms, rung khi thả.
  for (uint32_t t = 0; t < 500; t++) {
    bool down = t >= 100 && t < 300;
    if ((t >= 100 && t < 105) || (t >= 300 && t < 305)) down = t % 2;
    presses += button.pressed(down, t);
  }
  CHECK(presses == 1);
  return 0;
}

static int short_noise_is_not_a_press() {
  Button button;
  for (uint32_t t = 0; t < 200; t++) CHECK(!button.pressed(t >= 100 && t < 110, t));
  return 0;
}

static int only_reading_packets_are_accepted() {
  Packet packet = {};
  packet.magic = READING_MAGIC;
  CHECK(is_reading((const uint8_t *)&packet, sizeof(packet)));
  CHECK(!is_reading((const uint8_t *)&packet, sizeof(packet) - 1));
  packet.magic = ~READING_MAGIC;
  CHECK(!is_reading((const uint8_t *)&packet, sizeof(packet)));
  return 0;
}

static int packet_line_has_fourteen_columns() {
  Packet packet = {};
  packet.magic = READING_MAGIC;
  memcpy(packet.version, "1.0.0", 5);
  packet.mode = 2;
  packet.reset_reason = 9;
  packet.brownouts = 1;
  packet.boot_count = 12;
  packet.seq = 3;
  packet.uptime_ms = 31000;
  packet.temp_x10 = 284;
  packet.humidity_x10 = 610;
  char line[160];
  int size = format_packet(line, sizeof(line), 5000, -40, packet);
  CHECK(size == (int)strlen(line));
  CHECK(strcmp(line, "N,5000,1.0.0,2,12,9,1,3,31000,284,610,0,0,-40\n") == 0);
  return 0;
}

static int version_may_fill_all_eight_bytes() {
  Packet packet = {};
  memcpy(packet.version, "12345678", 8);
  char line[160];
  format_packet(line, sizeof(line), 0, 0, packet);
  CHECK(strncmp(line, "N,0,12345678,0,", 15) == 0);
  return 0;
}

static int datasheet_temperatures_are_decoded() {
  uint8_t pad[9] = {0x91, 0x01, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10, 0};
  float celsius = 0;
  pad[8] = crc8(pad, 8);
  CHECK(decode_temperature(pad, celsius) && celsius == 25.0625f);
  pad[0] = 0x5E;  // -10,125 độ C
  pad[1] = 0xFF;
  pad[8] = crc8(pad, 8);
  CHECK(decode_temperature(pad, celsius) && celsius == -10.125f);
  return 0;
}

static int crc_matches_published_example() {
  // Ví dụ trong tài liệu AN27 của Maxim: mã ROM 02 1C B8 01 00 00 00 có CRC là A2.
  const uint8_t rom[] = {0x02, 0x1C, 0xB8, 0x01, 0x00, 0x00, 0x00};
  CHECK(crc8(rom, 7) == 0xA2);
  return 0;
}

static int broken_wire_gives_no_temperature() {
  float celsius = 0;
  const uint8_t all_zero[9] = {};
  const uint8_t all_one[9] = {255, 255, 255, 255, 255, 255, 255, 255, 255};
  CHECK(!decode_temperature(all_zero, celsius));
  CHECK(!decode_temperature(all_one, celsius));
  return 0;
}

#define RUN(name) \
  if (std::string(argv[1]) == #name) return name();

int main(int argc, char **argv) {
  if (argc != 2) return 2;
  RUN(busy_time_follows_percent)
  RUN(send_delay_stays_between_8_and_12_seconds)
  RUN(due_time_survives_clock_wrap)
  RUN(bouncing_button_counts_once)
  RUN(short_noise_is_not_a_press)
  RUN(only_reading_packets_are_accepted)
  RUN(packet_line_has_fourteen_columns)
  RUN(version_may_fill_all_eight_bytes)
  RUN(datasheet_temperatures_are_decoded)
  RUN(crc_matches_published_example)
  RUN(broken_wire_gives_no_temperature)
  return 2;
}
