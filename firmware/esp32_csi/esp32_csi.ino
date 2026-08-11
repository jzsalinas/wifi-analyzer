#include <WiFi.h>
#include <esp_wifi.h>

// Wi-Fi Channel to listen on
#define CSI_CHANNEL 2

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
    if (Serial.available()) {
        String cmd = Serial.readStringUntil('\n');
        cmd.trim();
        if (cmd == "CMD:SCAN") {
            // Pausar radar CSI
            esp_wifi_set_csi(false);
            esp_wifi_set_promiscuous(false);
            
            // Ejecutar escaneo activo (bloqueante)
            int n = WiFi.scanNetworks();
            
            for (int i = 0; i < n; ++i) {
                // Formato: AP_DATA,SSID,RSSI,Canal
                Serial.print("AP_DATA,");
                Serial.print(WiFi.SSID(i));
                Serial.print(",");
                Serial.print(WiFi.RSSI(i));
                Serial.print(",");
                Serial.println(WiFi.channel(i));
            }
            Serial.println("SCAN_END");
            
            // Reanudar radar CSI
            esp_wifi_set_promiscuous(true);
            esp_wifi_set_csi(true);
        } else if (cmd.startsWith("CMD:CH:")) {
            int new_chan = cmd.substring(7).toInt();
            if (new_chan >= 1 && new_chan <= 14) {
                esp_wifi_set_csi(false);
                esp_wifi_set_promiscuous(false);
                
                esp_wifi_set_channel(new_chan, WIFI_SECOND_CHAN_NONE);
                
                esp_wifi_set_promiscuous(true);
                esp_wifi_set_csi(true);
                
                Serial.print("CHANNEL_CHANGED,");
                Serial.println(new_chan);
            }
        }
    }
    delay(10);
}
