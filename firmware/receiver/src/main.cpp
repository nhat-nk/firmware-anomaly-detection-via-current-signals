// Trạm thu: nhận gói tin của nút IoT và in từng dòng về máy tính.
//   N,...  gói số liệu của nút, thứ tự cột xem format_packet trong packet.h
//   X,...  gói lạ, không phải số liệu. Chỉ in thời điểm và độ mạnh của sóng.
// Trạm thu không dùng để phát hiện firmware lạ. Việc đó chỉ dựa vào dòng điện.
#include <Arduino.h>
#include <WiFi.h>
#include <esp_mac.h>
#include <esp_now.h>
#include <esp_wifi.h>

#include "../../common/packet.h"

struct Received {
  uint32_t received_ms;
  int rssi;
  bool reading;
  Packet packet;
};

QueueHandle_t waiting;

void on_received(const esp_now_recv_info_t *info, const uint8_t *data, int size) {
  Received item = {};
  item.received_ms = millis();
  item.rssi = info->rx_ctrl->rssi;
  item.reading = is_reading(data, size);
  if (item.reading) memcpy(&item.packet, data, sizeof(Packet));
  xQueueSend(waiting, &item, 0);
}

void setup() {
  Serial.begin(115200);
  waiting = xQueueCreate(16, sizeof(Received));
  esp_base_mac_addr_set(RECEIVER_MAC);

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE);
  bool ready = esp_now_init() == ESP_OK && esp_now_register_recv_cb(on_received) == ESP_OK;
  Serial.printf("# tram thu %s, dia chi %s, kenh %u\n", ready ? "san sang" : "LOI",
                WiFi.macAddress().c_str(), RADIO_CHANNEL);
}

void loop() {
  Received item;
  char line[160];
  if (xQueueReceive(waiting, &item, portMAX_DELAY) != pdTRUE) return;
  if (item.reading) {
    format_packet(line, sizeof(line), item.received_ms, item.rssi, item.packet);
    Serial.print(line);
  } else {
    Serial.printf("X,%lu,%d\n", (unsigned long)item.received_ms, item.rssi);
  }
}
