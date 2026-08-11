#include <WiFi.h>
#include <esp_wifi.h>

// Wi-Fi Channel to listen on
#define CSI_CHANNEL 7

void _csi_rx_cb(void *ctx, wifi_csi_info_t *data) {
    // We only care about the CSI buffer
    int8_t *csi_buf = (int8_t *)data->buf;
    uint16_t len = data->len;
    
    // Print the header exactly as Python expects
    Serial.print("CSI_DATA,");
    
    for (int i = 0; i < len; i++) {
        Serial.print(csi_buf[i]);
        if (i < len - 1) {
            Serial.print(",");
        }
    }
    Serial.println();
}

void setup() {
    // High baud rate to prevent serial buffer bottleneck with high packet rate
    Serial.begin(921600);
    
    // Set WiFi to Station mode but disconnect to act passively
    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    
    // Enable promiscuous mode to intercept all packets
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous(true));
    ESP_ERROR_CHECK(esp_wifi_set_channel(CSI_CHANNEL, WIFI_SECOND_CHAN_NONE));
    
    // Configure CSI parameters
    wifi_csi_config_t csi_config = {
        .lltf_en           = true,
        .htltf_en          = true,
        .stbc_htltf2_en    = true,
        .ltf_merge_en      = true,
        .channel_filter_en = true,
        .manu_scale        = false,
        .shift             = false,
    };
    
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi_config));
    
    // Register callback for every CSI packet received
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(_csi_rx_cb, NULL));
    
    // Finally, enable CSI collection
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));
    
    Serial.println("ESP32-S3 Passive CSI Radar initialized at 921600 baud!");
}

void loop() {
    // The CPU is free; all work is done in the hardware Wi-Fi interrupt callback.
    delay(1000);
}
