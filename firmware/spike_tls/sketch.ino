// Spike da Fase 2: ESP32 no Wokwi -> EMQX Cloud com MQTT sobre TLS.
// Objetivo único: provar que conecta COM verificação de certificado.
// Código descartável — o firmware real fica em firmware/estufa/.

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <MQTT.h>
#include <time.h>
#include "ca_errada.h"  // CA de outra autoridade, só para o teste 6a

#include "segredos.h"   // Wi-Fi e MQTT (só no Wokwi; fora do Git)
#include "ca_emqx.h"    // certificado da CA (público)

#define ESTUFA_ID 1     // estufa 2: troque para 2 (e o usuário no segredos.h)
#define USAR_NTP 1         // experimento do passo 6b: troque para 0
#define USAR_CA_ERRADA 0   // teste 6a: 1 = CA errada; volte para 0 depois

const unsigned long INTERVALO_ENVIO_MS = 5000;
const unsigned long INTERVALO_RECONEXAO_MS = 5000;

WiFiClientSecure rede;  // conexão TCP cifrada (TLS)
MQTTClient mqtt(256);   // cliente MQTT, buffer de 256 bytes

char topico[40];        // montado no setup() a partir de ESTUFA_ID
unsigned long ultimo_envio = 0;
unsigned long ultima_tentativa = 0;
unsigned long contador = 0;

void conectar_wifi() {
    Serial.print("Wi-Fi: conectando");
    WiFi.mode(WIFI_STA);                     // modo "estação" (cliente de uma rede)
    WiFi.begin(WIFI_SSID, WIFI_SENHA, 6);    // canal 6: pula a busca de redes

    while (WiFi.status() != WL_CONNECTED) {  // no setup() pode esperar
        delay(250);
        Serial.print(".");
    }
    Serial.printf("\nWi-Fi: conectado, IP %s\n",
                  WiFi.localIP().toString().c_str());
}

void sincronizar_hora() {
    configTime(0, 0, "pool.ntp.org", "time.nist.gov");   // hora em UTC
    Serial.print("NTP: sincronizando");
    time_t agora = time(nullptr);
    while (agora < 1700000000) {   // antes de nov/2023 = ainda em 1970
        delay(250);
        Serial.print(".");
        agora = time(nullptr);
    }
    struct tm utc;
    gmtime_r(&agora, &utc);
    Serial.printf("\nNTP: %04d-%02d-%02d %02d:%02d:%02d UTC\n",
                  utc.tm_year + 1900, utc.tm_mon + 1, utc.tm_mday,
                  utc.tm_hour, utc.tm_min, utc.tm_sec);
}

void conectar_mqtt() {
    char client_id[32];
    snprintf(client_id, sizeof(client_id), "%s-spike", MQTT_USUARIO);

    Serial.printf("MQTT: conectando a %s:%d como '%s'...\n",
                  MQTT_HOST, MQTT_PORTA, MQTT_USUARIO);

    if (mqtt.connect(client_id, MQTT_USUARIO, MQTT_SENHA)) {
        Serial.println("MQTT: CONECTADO (TLS com certificado verificado)");
        return;
    }

    // Falhou: mostra o erro de cada camada para saber onde parou
    Serial.printf("MQTT: FALHOU. lastError=%d returnCode=%d\n",
                  (int)mqtt.lastError(), (int)mqtt.returnCode());

    char erro_tls[120];
    int codigo_tls = rede.lastError(erro_tls, sizeof(erro_tls));
    Serial.printf("TLS: codigo %d: %s\n", codigo_tls, erro_tls);
}

void setup() {
    Serial.begin(115200);
    delay(100);
    Serial.println("\n=== Spike TLS — Fase 2 ===");

    snprintf(topico, sizeof(topico), "estufa/%d/telemetria", ESTUFA_ID);

    conectar_wifi();
#if USAR_NTP
    sincronizar_hora();
#else
    Serial.println("NTP: DESLIGADO (experimento) — relogio em 1970");
#endif

    rede.setCACert(USAR_CA_ERRADA ? CA_ERRADA : CA_EMQX);   // 6a: deve ser recusada
    mqtt.begin(MQTT_HOST, MQTT_PORTA, rede);   // MQTT por dentro do TLS
    mqtt.setOptions(30, true, 5000);           // keep alive 30 s, sessão limpa, timeout 5 s
    conectar_mqtt();
}

void loop() {
    mqtt.loop();   // mantém a conexão viva; chamar em TODA volta

    if (!mqtt.connected()) {
        if (millis() - ultima_tentativa >= INTERVALO_RECONEXAO_MS) {
            ultima_tentativa = millis();
            conectar_mqtt();
        }
        return;   // sem conexão, não tenta publicar
    }

    if (millis() - ultimo_envio >= INTERVALO_ENVIO_MS) {
        ultimo_envio = millis();
        contador++;
        char mensagem[64];
        snprintf(mensagem, sizeof(mensagem), "{\"ola\": %lu, \"uptime_s\": %lu}",
                 contador, millis() / 1000);
        bool ok = mqtt.publish(topico, mensagem, false, 0);   // não retido, QoS 0
        Serial.printf("Publicado em %s: %s (%s)\n", topico, mensagem, ok ? "ok" : "FALHOU");
    }
}
