// Firmware do nó da estufa — versão principal (D29).
// Etapa 3.2: boot seguro, sensores e conexão com o broker (Wi-Fi + MQTT/TLS).
// Contrato das mensagens: docs/CONTRATO_MQTT.md

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <MQTT.h>
#include <time.h>
#include <DHT.h>   // Adafruit "DHT sensor library" (D30)

#include "config.h"
#include "segredos.h"   // Wi-Fi e MQTT (só no Wokwi; fora do Git)
#include "ca_emqx.h"    // certificado da CA do EMQX (público)

// =================================================================
// Estado do nó
// =================================================================

// Calibração raw -> theta de um canteiro (contrato, seção 5)
struct Calibracao {
    int raw_seco;
    int raw_molhado;
    float theta_seco;
    float theta_molhado;
};

Calibracao calibracao[NUM_CANTEIROS];

// Últimas leituras
int raw_atual[NUM_CANTEIROS];
float theta_atual[NUM_CANTEIROS];
float temp_c = NAN;    // NAN = "sem leitura válida" (vira null no JSON)
float umid_ar = NAN;

DHT dht(PINO_DHT, DHT22);
unsigned long ultima_leitura_dht = 0;
unsigned long ultimo_print = 0;

// Rede
WiFiClientSecure rede;                 // TCP cifrado (TLS)
MQTTClient mqtt(MQTT_TAMANHO_BUFFER);  // MQTT por dentro do TLS
bool wifi_estava_conectado = false;    // para logar só as MUDANÇAS de estado
bool mqtt_estava_conectado = false;
bool ntp_iniciado = false;
unsigned long ultima_tentativa_wifi = 0;
unsigned long ultima_tentativa_mqtt = 0;
bool servidor_online = false;          // último valor de servidor/status

// =================================================================
// Relés (válvulas)
// =================================================================

// Desliga todos os relés. É a PRIMEIRA coisa que o setup() faz:
// depois de qualquer reinício, todas as válvulas começam fechadas.
void desligar_todos_os_reles() {
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        digitalWrite(PINOS_RELE[c], RELE_DESLIGADO);  // define o nível antes...
        pinMode(PINOS_RELE[c], OUTPUT);               // ...de virar saída (sem pulso)
    }
}

void acionar_rele(int c, bool ligado) {
    digitalWrite(PINOS_RELE[c], ligado ? RELE_LIGADO : RELE_DESLIGADO);
}

// Diagnóstico da etapa 3.1: acende cada válvula por 1 s, uma de cada vez.
void testar_reles() {
    Serial.println("Teste dos reles: tudo desligado por 2 s...");
    delay(2000);
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        Serial.printf("Teste dos reles: canteiro %d LIGADO\n", c + 1);
        acionar_rele(c, true);
        delay(1000);
        acionar_rele(c, false);
    }
    Serial.println("Teste dos reles: fim (tudo desligado)");
}

// =================================================================
// Sensores
// =================================================================

// Média de várias leituras do ADC (0 a 4095): reduz o ruído elétrico
int ler_raw_medio(uint8_t pino) {
    long soma = 0;
    for (int i = 0; i < AMOSTRAS_POR_LEITURA; i++) {
        soma += analogRead(pino);
    }
    return (int)(soma / AMOSTRAS_POR_LEITURA);
}

// Reta entre (raw_seco, theta_seco) e (raw_molhado, theta_molhado),
// limitada entre 0 e 1. Funciona também para o sensor real invertido
// (raw_seco > raw_molhado).
float raw_para_theta(int raw, const Calibracao& cal) {
    if (cal.raw_molhado == cal.raw_seco) return cal.theta_seco;  // evita divisão por zero
    float theta = cal.theta_seco
                + (float)(raw - cal.raw_seco) * (cal.theta_molhado - cal.theta_seco)
                  / (float)(cal.raw_molhado - cal.raw_seco);
    if (theta < 0.0f) theta = 0.0f;
    if (theta > 1.0f) theta = 1.0f;
    return theta;
}

void ler_umidade_canteiros() {
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        raw_atual[c] = ler_raw_medio(PINOS_SENSOR[c]);
        theta_atual[c] = raw_para_theta(raw_atual[c], calibracao[c]);
    }
}

// O DHT22 só aceita uma leitura a cada 2 s; fora disso, mantém a anterior
void ler_ar_se_possivel() {
    if (millis() - ultima_leitura_dht < INTERVALO_DHT_MS) return;
    ultima_leitura_dht = millis();

    // A biblioteca devolve NAN quando o sensor não responde
    float t = dht.readTemperature();   // °C
    float h = dht.readHumidity();      // %; reaproveita a mesma leitura
    if (isnan(t) || isnan(h)) {
        temp_c = NAN;     // leitura inválida: não inventa valor
        umid_ar = NAN;
        Serial.println("DHT22: erro de leitura (sensor nao respondeu)");
        return;
    }
    temp_c = t;
    umid_ar = h;
}

// =================================================================
// Tópicos MQTT (contrato, seção 2)
// =================================================================

// Cada tópico é montado na hora, a partir do ESTUFA_ID (D26).
void topico_status(char* buf, size_t n)        { snprintf(buf, n, "estufa/%d/status", ESTUFA_ID); }
void topico_config(char* buf, size_t n)        { snprintf(buf, n, "estufa/%d/config", ESTUFA_ID); }
void topico_comandos(char* buf, size_t n)      { snprintf(buf, n, "estufa/%d/canteiro/+/valvula", ESTUFA_ID); }
const char* TOPICO_SERVIDOR_STATUS = "servidor/status";

// =================================================================
// Rede: Wi-Fi, NTP e MQTT
// =================================================================

// Chamado pela biblioteca quando chega uma mensagem (dentro do mqtt.loop()).
// REGRA: aqui só anotamos; nada de publicar (a biblioteca não permite).
void ao_receber_mensagem(String& topico, String& payload) {
    Serial.printf("MQTT: recebido em %s: %s\n", topico.c_str(), payload.c_str());

    if (topico == TOPICO_SERVIDOR_STATUS) {
        servidor_online = (payload == "online");
        Serial.printf("MQTT: servidor %s\n", servidor_online ? "ONLINE" : "OFFLINE");
    }
    // Etapas 3.4 e 3.5: config e comandos de válvula serão tratados aqui.
}

// Começa a conectar e volta na hora: quem acompanha é o loop()
void iniciar_wifi() {
    WiFi.mode(WIFI_STA);                              // "estação": cliente de uma rede
    WiFi.begin(WIFI_SSID, WIFI_SENHA, WIFI_CANAL);
    ultima_tentativa_wifi = millis();
    Serial.println("Wi-Fi: conectando (sem travar o boot)...");
}

// NTP só serve aos logs (D06/D27): pede a hora e NÃO espera a resposta
void iniciar_ntp() {
    configTime(0, 0, "pool.ntp.org", "time.nist.gov");   // UTC
    ntp_iniciado = true;
    Serial.println("NTP: pedido enviado (a hora chega em segundo plano)");
}

// Uma tentativa de conexão com o broker, com LWT, "online" e assinaturas
void conectar_mqtt() {
    char t_status[40];
    topico_status(t_status, sizeof(t_status));

    // LWT: o broker guarda "offline" (retido, QoS 1) e publica sozinho
    // se a conexão cair sem aviso. Precisa ser definido ANTES do connect.
    mqtt.setWill(t_status, "offline", true, 1);

    char client_id[32];
    snprintf(client_id, sizeof(client_id), "%s-no", MQTT_USUARIO);
    Serial.printf("MQTT: conectando a %s:%d como '%s'...\n", MQTT_HOST, MQTT_PORTA, MQTT_USUARIO);

    if (!mqtt.connect(client_id, MQTT_USUARIO, MQTT_SENHA)) {
        char erro_tls[120];
        int codigo_tls = rede.lastError(erro_tls, sizeof(erro_tls));
        Serial.printf("MQTT: FALHOU (lastError=%d returnCode=%d; TLS %d: %s). Nova tentativa em %d s\n",
                      (int)mqtt.lastError(), (int)mqtt.returnCode(), codigo_tls, erro_tls,
                      INTERVALO_RECONEXAO_MS / 1000);
        return;
    }
    Serial.println("MQTT: CONECTADO (TLS com certificado verificado)");
    mqtt_estava_conectado = true;

    // Avisa que está vivo (retido: quem chegar depois também vê)
    bool ok = mqtt.publish(t_status, "online", true, 1);
    Serial.printf("MQTT: %s = online (retido) %s\n", t_status, ok ? "ok" : "FALHOU");

    // Sessão limpa: as assinaturas precisam ser refeitas a CADA conexão
    char t_comandos[48], t_config[40];
    topico_comandos(t_comandos, sizeof(t_comandos));
    topico_config(t_config, sizeof(t_config));
    const char* assinaturas[] = {t_comandos, t_config, TOPICO_SERVIDOR_STATUS};
    for (const char* t : assinaturas) {
        ok = mqtt.subscribe(t, 1);   // QoS 1 (contrato)
        Serial.printf("MQTT: assinatura %s %s\n", t, ok ? "ok" : "NEGADA/FALHOU");
    }
}

// Chamado em toda volta do loop(): acompanha o Wi-Fi e reconecta o MQTT
// sem nunca travar (no máximo uma tentativa a cada INTERVALO_RECONEXAO_MS).
void manter_rede() {
    bool wifi_ok = (WiFi.status() == WL_CONNECTED);
    if (wifi_ok != wifi_estava_conectado) {   // mudou de estado: loga uma vez
        wifi_estava_conectado = wifi_ok;
        if (wifi_ok) {
            Serial.printf("Wi-Fi: conectado, IP %s\n", WiFi.localIP().toString().c_str());
            if (!ntp_iniciado) iniciar_ntp();
        } else {
            Serial.println("Wi-Fi: desconectado (o ESP32 tenta voltar sozinho)");
        }
    }
    if (!wifi_ok) {
        // Tentativa travada ou recusada: recomeça do zero de tempos em tempos.
        // Estado: 1 rede nao encontrada, 4 falha ao conectar, 5 perdida, 6 desconectado
        if (millis() - ultima_tentativa_wifi >= INTERVALO_REINICIO_WIFI_MS) {
            Serial.printf("Wi-Fi: ainda sem conexao (estado %d); tentando de novo\n",
                          (int)WiFi.status());
            WiFi.disconnect();
            WiFi.begin(WIFI_SSID, WIFI_SENHA, WIFI_CANAL);
            ultima_tentativa_wifi = millis();
        }
        return;   // sem Wi-Fi não adianta tentar o broker
    }

    // Conexão caiu? Mostra o motivo uma vez (códigos do lwmqtt, ex.:
    // -4 timeout de rede, -5 falha de leitura, -13 sem resposta ao ping)
    if (mqtt_estava_conectado && !mqtt.connected()) {
        mqtt_estava_conectado = false;
        char erro_tls[120];
        int codigo_tls = rede.lastError(erro_tls, sizeof(erro_tls));   // quem fechou e como
        Serial.printf("MQTT: conexao PERDIDA (lastError=%d, TLS %d: %s, uptime %lu s)\n",
                      (int)mqtt.lastError(), codigo_tls, erro_tls, millis() / 1000);
    }

    if (!mqtt.connected() && millis() - ultima_tentativa_mqtt >= INTERVALO_RECONEXAO_MS) {
        ultima_tentativa_mqtt = millis();
        servidor_online = false;   // sem broker, não sabemos do servidor
        conectar_mqtt();
    }
}

// =================================================================
// setup() e loop()
// =================================================================

void setup() {
    desligar_todos_os_reles();   // FALHA SEGURA: primeira linha, sempre

    Serial.begin(115200);
    delay(100);
    Serial.printf("\n=== No da estufa %d — etapa 3.2 (rede) ===\n", ESTUFA_ID);
    Serial.println("Boot: todos os reles DESLIGADOS (valvulas fechadas)");

    pinMode(PINO_BOTAO, INPUT_PULLUP);   // solto = HIGH, apertado = LOW
    dht.begin();

    for (int c = 0; c < NUM_CANTEIROS; c++) {
        calibracao[c] = {PADRAO_RAW_SECO, PADRAO_RAW_MOLHADO,
                         PADRAO_THETA_SECO, PADRAO_THETA_MOLHADO};
    }

#if TESTE_RELES
    testar_reles();
#endif

    rede.setCACert(CA_EMQX);                             // só aceita o certificado do EMQX
    mqtt.begin(MQTT_HOST, MQTT_PORTA, rede);
    mqtt.setOptions(MQTT_KEEP_ALIVE_S, true, MQTT_TIMEOUT_MS);   // sessão limpa
    mqtt.onMessage(ao_receber_mensagem);

    iniciar_wifi();
}

void loop() {
    mqtt.loop();     // mantém a conexão viva e entrega mensagens recebidas
    manter_rede();
    ler_ar_se_possivel();

    // Até a etapa 3.3 (telemetria), só imprime as leituras a cada 10 s
    if (millis() - ultimo_print >= PADRAO_INTERVALO_LEITURA_S * 1000UL) {
        ultimo_print = millis();
        ler_umidade_canteiros();
        for (int c = 0; c < NUM_CANTEIROS; c++) {
            Serial.printf("c%d theta=%.3f | ", c + 1, theta_atual[c]);
        }
        Serial.printf("ar %.1f C %.1f %% | mqtt %s | servidor %s\n", temp_c, umid_ar,
                      mqtt.connected() ? "on" : "off", servidor_online ? "online" : "offline");
    }
}
