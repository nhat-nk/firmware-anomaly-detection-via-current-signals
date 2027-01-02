// Nút IoT: đọc DHT11, xử lý số liệu rồi gửi về trạm thu bằng ESP-NOW.
// Mọi bản firmware dịch từ tệp này, chỉ khác nhau ở các cờ trong platformio.ini:
//   NODE_VERSION        phiên bản mà firmware tự nhận
//   HIDDEN_CPU_PERCENT  phần tính toán ngầm của B1, 0 là không có
//   EXTRA_SEND_S        B2 gửi lén thêm sau mỗi bao nhiêu giây, 0 là không có
#include <Arduino.h>
#include <DHT.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_sleep.h>
#include <esp_system.h>
#include <esp_wifi.h>

#include "../../common/packet.h"
#include "node_logic.h"

static_assert(HIDDEN_CPU_PERCENT >= 0 && HIDDEN_CPU_PERCENT <= 90, "Chon tu 0 den 90");
static_assert(EXTRA_SEND_S == 0 || EXTRA_SEND_S >= 2, "Chon 0 hoac tu 2 giay tro len");

const int DHT_PIN = 5;
const int LED_PIN = 6;
const int BUTTON_PIN = 7;

const uint32_t HIDDEN_PERIOD_MS = 500;
const uint32_t SEND_TIMEOUT_MS = 200;
const uint32_t RADIO_OFF_MS = 100;
const int8_t TX_POWER = 52;  // 13 dBm, đơn vị là 0,25 dBm
const int HISTORY = 64;

DHT dht(DHT_PIN, DHT11);
Button button;
SemaphoreHandle_t send_done;
volatile bool send_ok = false;

RTC_DATA_ATTR uint8_t reset_reason = 0;  // vẫn còn sau khi ngủ sâu

uint8_t mode = 1;
Packet packet = {};
float history[HISTORY] = {};
uint32_t readings = 0;
volatile float smoothed = 0;

uint32_t next_read_ms = 0;
uint32_t next_send_ms = 0;
uint32_t next_extra_ms = 0;

void blink(int times) {
  for (int i = 0; i < times; i++) {
    digitalWrite(LED_PIN, HIGH);
    delay(150);
    digitalWrite(LED_PIN, LOW);
    delay(150);
  }
}

// Nháy 1 lần là đã sang T1, 2 lần là đã sang T2.
void check_button() {
  if (!button.pressed(digitalRead(BUTTON_PIN) == LOW, millis())) return;
  mode = mode == 1 ? 2 : 1;
  blink(mode);
}

// Lọc trung bình có trọng số trên các lần đọc gần đây, lặp lại cho đủ thời gian bận.
void process_readings(uint32_t duration_ms) {
  uint32_t start_ms = millis();
  while (millis() - start_ms < duration_ms) {
    float sum = 0;
    float weights = 0;
    for (int i = 0; i < HISTORY; i++) {
      float weight = expf(-0.05f * i);
      sum += weight * history[(readings + HISTORY - i) % HISTORY];
      weights += weight;
    }
    smoothed = sum / weights;
    check_button();
  }
}

// Đọc lỗi thì bỏ qua lần đó và giữ số liệu cũ, không đọc lại ngay.
void read_sensor() {
  if (dht.read(true)) {
    float temperature = dht.readTemperature();
    packet.temp_x10 = (int16_t)lroundf(temperature * 10);
    packet.humidity_x10 = (int16_t)lroundf(dht.readHumidity() * 10);
    readings++;
    history[readings % HISTORY] = temperature;
  } else {
    packet.dht_errors++;
  }
}

void on_sent(const esp_now_send_info_t *, esp_now_send_status_t status) {
  send_ok = status == ESP_NOW_SEND_SUCCESS;
  xSemaphoreGive(send_done);
}

// Bật sóng, gửi một gói, chờ trạm thu xác nhận rồi tắt sóng.
bool send(const Packet &data) {
  send_ok = false;
  xSemaphoreTake(send_done, 0);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_max_tx_power(TX_POWER);
  esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() == ESP_OK) {
    esp_now_register_send_cb(on_sent);
    esp_now_peer_info_t peer = {};
    memcpy(peer.peer_addr, RECEIVER_MAC, 6);
    peer.channel = RADIO_CHANNEL;
    peer.ifidx = WIFI_IF_STA;
    if (esp_now_add_peer(&peer) == ESP_OK &&
        esp_now_send(RECEIVER_MAC, (const uint8_t *)&data, sizeof(data)) == ESP_OK) {
      xSemaphoreTake(send_done, pdMS_TO_TICKS(SEND_TIMEOUT_MS));
    }
    esp_now_deinit();
  }
  WiFi.mode(WIFI_OFF);
  return send_ok;
}

void send_reading() {
  packet.mode = mode;
  packet.uptime_ms = millis();
  digitalWrite(LED_PIN, HIGH);
  if (!send(packet)) packet.send_errors++;
  digitalWrite(LED_PIN, LOW);
  packet.seq++;
}

#if EXTRA_SEND_S > 0
// B2: gửi lén một gói vô nghĩa, cùng kích thước, không nháy LED.
void send_extra() {
  Packet noise;
  esp_fill_random(&noise, sizeof(noise));
  noise.magic = ~READING_MAGIC;
  send(noise);
}
#endif

#if HIDDEN_CPU_PERCENT > 0
// B1: tính toán ngầm trên lõi 0, lõi mà chương trình chính không dùng tới.
void hidden_work(void *) {
  volatile float value = 1;
  TickType_t wake = xTaskGetTickCount();
  for (;;) {
    uint32_t start_ms = millis();
    while (millis() - start_ms < busy_ms(HIDDEN_PERIOD_MS, HIDDEN_CPU_PERCENT)) {
      for (int i = 0; i < 100; i++) value = sqrtf(value + i);
    }
    vTaskDelayUntil(&wake, pdMS_TO_TICKS(HIDDEN_PERIOD_MS));
  }
}
#endif

// Ghi lại lý do khởi động, vì lúc đo không cắm USB vào nút nên không xem trực tiếp được.
void remember_boot() {
  Preferences store;
  store.begin("nut", false);
  store.putUInt("khoi_dong", store.getUInt("khoi_dong", 0) + 1);
  if (reset_reason == ESP_RST_BROWNOUT) {
    store.putUShort("tut_ap", store.getUShort("tut_ap", 0) + 1);
  }
  store.end();
}

// Khi chip khởi động lại vì tụt áp, bộ thu phát sóng vẫn bật và tốn thêm khoảng 45 mA,
// nên lần gửi sau dễ tụt áp tiếp. Ngủ sâu thì bộ thu phát mới tắt hẳn.
// Lần khởi động nào cũng ngủ một lần như vậy để mọi phiên đo bắt đầu giống nhau.
void turn_radio_off() {
  if (esp_reset_reason() == ESP_RST_DEEPSLEEP) return;  // vừa ngủ dậy
  reset_reason = (uint8_t)esp_reset_reason();
  remember_boot();
  esp_sleep_enable_timer_wakeup(RADIO_OFF_MS * 1000ULL);
  esp_deep_sleep_start();
}

void load_boot_record() {
  Preferences store;
  store.begin("nut", true);
  packet.reset_reason = reset_reason;
  packet.boot_count = store.getUInt("khoi_dong", 0);
  packet.brownouts = store.getUShort("tut_ap", 0);
  store.end();
}

void setup() {
  turn_radio_off();
  Serial.begin(115200);
  setCpuFrequencyMhz(240);
  pinMode(LED_PIN, OUTPUT);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  send_done = xSemaphoreCreateBinary();
  WiFi.persistent(false);

  packet.magic = READING_MAGIC;
  strncpy(packet.version, NODE_VERSION, sizeof(packet.version));
  packet.temp_x10 = NO_VALUE;
  packet.humidity_x10 = NO_VALUE;
  load_boot_record();
  dht.begin();

  Serial.printf("# nut %s, tu nhan phien ban %s, khoi dong lan %lu, ly do %u, tut ap %u lan\n",
                BUILD_NAME, NODE_VERSION, (unsigned long)packet.boot_count, packet.reset_reason,
                packet.brownouts);

  next_read_ms = millis() + READ_MS;
  next_send_ms = millis() + next_send_delay(esp_random());
#if EXTRA_SEND_S > 0
  next_extra_ms = millis() + EXTRA_SEND_S * 1000UL;
#endif
#if HIDDEN_CPU_PERCENT > 0
  xTaskCreatePinnedToCore(hidden_work, "ngam", 4096, nullptr, 1, nullptr, 0);
#endif
}

void loop() {
  check_button();
  if (is_due(millis(), next_read_ms)) {
    next_read_ms += READ_MS;
    read_sensor();
    process_readings(busy_ms(READ_MS, work_percent(mode)));
  }
  if (is_due(millis(), next_send_ms)) {
    send_reading();
    next_send_ms = millis() + next_send_delay(esp_random());
  }
#if EXTRA_SEND_S > 0
  if (is_due(millis(), next_extra_ms)) {
    next_extra_ms += EXTRA_SEND_S * 1000UL;
    send_extra();
  }
#endif
  delay(5);
}
