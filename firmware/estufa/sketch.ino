// Firmware do nó da estufa — versão principal (D29).
// Etapa 3.6: + contingência (decide sozinho sem broker/servidor) e botão de reinício.
// Contrato das mensagens: docs/CONTRATO_MQTT.md

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <MQTT.h>
#include <time.h>
#include <DHT.h>   // Adafruit "DHT sensor library" (D30)
#include <ArduinoJson.h>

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
unsigned long ultimo_ciclo = 0;

// Config em uso. Começa com os padrões (D18); na etapa 3.4 a config
// retida do servidor sobrescreve estes valores.
// Campos = contrato 4.6 (os de "leituras rápidas após irrigar" são extras
// da D29 e ainda não são lidos).
struct ConfigNo {
    int versao;                       // 0 = padrão do firmware
    int intervalo_leitura_s;
    int reenvio_demanda_s;
    int espera_pos_irrigacao_s;
    int duracao_max_s;                // comando acima disso é recusado (3.5)
    int offline_para_contingencia_s;  // usado na contingência (3.6)
    float theta_liga[NUM_CANTEIROS];
    float theta_emerg[NUM_CANTEIROS]; // contingência (3.6)
    int tempo_irrigacao_s[NUM_CANTEIROS];
    Calibracao cal[NUM_CANTEIROS];
};
ConfigNo cfg;

// Config recebida: o callback só GUARDA o texto; o loop() processa
char config_recebida[MQTT_TAMANHO_BUFFER + 1];
bool config_pendente = false;

// Estado de cada válvula (relé)
struct Valvula {
    bool aberta;
    unsigned long abriu_ms;
    unsigned long duracao_ms;
    char id_cmd[TAMANHO_ID_CMD + 1];
    bool por_contingencia;            // quem abriu: o servidor ou o próprio nó
};
Valvula valvula[NUM_CANTEIROS];

// Contingência: o nó decide sozinho quando perde o broker ou o servidor
bool em_contingencia = false;
unsigned long ultimo_contato_ok_ms = 0;   // última vez com broker E servidor online

// Comandos recebidos: mesma ideia da config, mas numa fila pequena,
// porque podem chegar vários (um por canteiro) na mesma volta do loop()
struct RecadoComando {
    int c;                 // 0..2
    char texto[200];
};
RecadoComando fila_comandos[FILA_COMANDOS];
int comandos_na_fila = 0;

// Últimos id_cmd vistos (memória circular): QoS 1 pode entregar 2 vezes
char ids_vistos[IDS_LEMBRADOS][TAMANHO_ID_CMD + 1];
int proximo_id = 0;

// Estado da demanda de cada canteiro (histerese + espera)
struct EstadoDemanda {
    bool pedindo;                     // já cruzou o limiar e ainda não rearmou
    unsigned long ultima_demanda_ms;  // para limitar o reenvio
    bool em_espera;                   // logo depois de irrigar (ativado na 3.5)
    unsigned long inicio_espera_ms;
};
EstadoDemanda demanda[NUM_CANTEIROS];

unsigned long seq = 0;                // contador de mensagens de dados (contrato)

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
void topico_telemetria(char* buf, size_t n)    { snprintf(buf, n, "estufa/%d/telemetria", ESTUFA_ID); }
// c = 0..2 no código, 1..3 no tópico; sufixo = "umidade" ou "demanda"
void topico_canteiro(char* buf, size_t n, int c, const char* sufixo) {
    snprintf(buf, n, "estufa/%d/canteiro/%d/%s", ESTUFA_ID, c + 1, sufixo);
}
const char* TOPICO_SERVIDOR_STATUS = "servidor/status";

// =================================================================
// Rede: Wi-Fi, NTP e MQTT
// =================================================================

// Chamado pela biblioteca quando chega uma mensagem (dentro do mqtt.loop()).
// REGRA: aqui só anotamos; nada de publicar (a biblioteca não permite).
void ao_receber_mensagem(String& topico, String& payload) {
    Serial.printf("MQTT: recebido em %s: %s\n", topico.c_str(), payload.c_str());

    if (topico == TOPICO_SERVIDOR_STATUS) {
        // Ignora espaços/quebras de linha nas pontas ("online\n" visto nos testes).
        // Qualquer outro texto conta como offline: o lado seguro.
        String estado = payload;
        estado.trim();
        servidor_online = (estado == "online");
        Serial.printf("MQTT: servidor %s (texto \"%s\": %u bytes recebidos, %u apos limpar)\n",
                      servidor_online ? "ONLINE" : "OFFLINE", estado.c_str(),
                      payload.length(), estado.length());
        return;
    }

    char t_config[40];
    topico_config(t_config, sizeof(t_config));
    if (topico == t_config) {
        // Só anota o recado: validar e aplicar fica para o loop()
        strncpy(config_recebida, payload.c_str(), sizeof(config_recebida) - 1);
        config_recebida[sizeof(config_recebida) - 1] = '\0';
        config_pendente = true;
        return;
    }

    // Comando de válvula: estufa/{e}/canteiro/{c}/valvula
    int e = 0, numero = 0;
    if (topico.endsWith("/valvula") &&
        sscanf(topico.c_str(), "estufa/%d/canteiro/%d/", &e, &numero) == 2 &&
        e == ESTUFA_ID && numero >= 1 && numero <= NUM_CANTEIROS) {
        if (comandos_na_fila >= FILA_COMANDOS) {
            Serial.println("Comando: fila cheia, DESCARTADO (o servidor reenvia)");
            return;
        }
        RecadoComando& r = fila_comandos[comandos_na_fila++];
        r.c = numero - 1;
        strncpy(r.texto, payload.c_str(), sizeof(r.texto) - 1);
        r.texto[sizeof(r.texto) - 1] = '\0';
    }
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
// Publicação de dados (contrato 4.1, 4.2 e 4.3)
// =================================================================

// Número com casas fixas no JSON (0.274 em vez de 0.273999989).
// NAN vira null: o servidor sabe que não houve leitura válida.
void definir_numero(JsonDocument& doc, const char* campo, float valor, int casas) {
    if (isnan(valor)) doc[campo] = nullptr;
    else              doc[campo] = serialized(String(valor, casas));
}

// Carimba o seq, serializa e publica (nunca retido). Devolve true se saiu.
bool publicar(const char* topico, JsonDocument& doc, int qos) {
    seq++;
    doc["seq"] = seq;
    char payload[200];
    serializeJson(doc, payload, sizeof(payload));
    bool ok = mqtt.publish(topico, payload, false, qos);
    if (!ok) Serial.printf("MQTT: FALHOU ao publicar em %s\n", topico);
    return ok;
}

void publicar_telemetria() {
    JsonDocument doc;
    definir_numero(doc, "temp_c", temp_c, 1);
    definir_numero(doc, "umid_ar", umid_ar, 1);
    doc["modo"] = em_contingencia ? "contingencia" : "normal";
    doc["uptime_s"] = millis() / 1000;
    doc["versao_config"] = cfg.versao;
    char t[40];
    topico_telemetria(t, sizeof(t));
    publicar(t, doc, 0);                 // QoS 0: a próxima substitui
}

void publicar_umidade(int c) {
    JsonDocument doc;
    definir_numero(doc, "theta", theta_atual[c], 3);
    doc["raw"] = raw_atual[c];
    char t[48];
    topico_canteiro(t, sizeof(t), c, "umidade");
    publicar(t, doc, 0);
}

void publicar_demanda(int c) {
    float liga = cfg.theta_liga[c];
    JsonDocument doc;
    definir_numero(doc, "theta", theta_atual[c], 3);
    definir_numero(doc, "theta_liga", liga, 3);
    definir_numero(doc, "deficit", max(0.0f, liga - theta_atual[c]), 3);
    char t[48];
    topico_canteiro(t, sizeof(t), c, "demanda");
    bool ok = publicar(t, doc, 1);       // QoS 1: o pedido precisa chegar
    Serial.printf("Demanda c%d: theta %.3f < liga %.3f -> publicada %s\n",
                  c + 1, theta_atual[c], liga, ok ? "ok" : "FALHOU");
}

// Decide se o canteiro c pede água agora (histerese + reenvio + espera)
void avaliar_demanda(int c) {
    EstadoDemanda& d = demanda[c];
    float liga = cfg.theta_liga[c];

    if (valvula[c].aberta) return;   // já está irrigando: não pede de novo

    // Logo depois de irrigar a água ainda está infiltrando: não pede
    if (d.em_espera) {
        if (millis() - d.inicio_espera_ms < cfg.espera_pos_irrigacao_s * 1000UL) return;
        d.em_espera = false;
        d.pedindo = false;   // recomeça do zero depois da espera
    }

    if (theta_atual[c] < liga) {
        bool cruzou_agora = !d.pedindo;
        bool hora_de_reenviar = d.pedindo &&
            millis() - d.ultima_demanda_ms >= cfg.reenvio_demanda_s * 1000UL;
        if (cruzou_agora || hora_de_reenviar) {
            publicar_demanda(c);
            d.pedindo = true;
            // Horário do INÍCIO do ciclo: com millis() aqui (alguns ms depois),
            // o reenvio de 60 s escorregava para o ciclo seguinte (70 s).
            d.ultima_demanda_ms = ultimo_ciclo;
        }
    } else if (d.pedindo && theta_atual[c] >= liga + HISTERESE_THETA) {
        d.pedindo = false;   // subiu com folga: rearma para o próximo cruzamento
        Serial.printf("Demanda c%d: theta %.3f acima de liga + histerese -> rearmado\n",
                      c + 1, theta_atual[c]);
    }
}

void irrigar_em_contingencia();   // definida mais abaixo (seção Contingência)

// Um ciclo a cada intervalo_leitura_s: lê, publica e avalia as demandas
void ciclo_de_leitura() {
    ler_umidade_canteiros();

    Serial.printf("Leitura: c1 %.3f | c2 %.3f | c3 %.3f | ar %.1f C %.1f %% | servidor %s",
                  theta_atual[0], theta_atual[1], theta_atual[2], temp_c, umid_ar,
                  servidor_online ? "online" : "offline");

    if (mqtt.connected()) {
        unsigned long seq_inicio = seq + 1;
        publicar_telemetria();
        for (int c = 0; c < NUM_CANTEIROS; c++) publicar_umidade(c);
        Serial.printf(" | publicado seq %lu-%lu%s\n", seq_inicio, seq,
                      em_contingencia ? " | CONTINGENCIA" : "");
    } else {
        Serial.printf(" | mqtt off, nada publicado%s\n", em_contingencia ? " | CONTINGENCIA" : "");
    }

    if (em_contingencia) {
        irrigar_em_contingencia();   // decide sozinho (sem demanda: contrato 4.3)
    } else if (mqtt.connected()) {
        for (int c = 0; c < NUM_CANTEIROS; c++) avaliar_demanda(c);
    }
}

// =================================================================
// Válvulas: comando, confirmação e fechamento (contrato 4.4 e 4.5)
// =================================================================

// Confirma o estado ao servidor. aberta_s < 0 e motivo nulo = campo omitido.
void publicar_status_valvula(int c, const char* id_cmd, const char* estado,
                             const char* motivo, long aberta_s, bool contingencia) {
    JsonDocument doc;
    doc["id_cmd"] = id_cmd;
    doc["estado"] = estado;
    doc["origem"] = contingencia ? "contingencia" : "comando";
    if (aberta_s >= 0) doc["aberta_s"] = aberta_s;
    if (motivo) doc["motivo"] = motivo;
    char t[56];
    topico_canteiro(t, sizeof(t), c, "valvula/status");
    bool ok = mqtt.connected() && publicar(t, doc, 1);   // QoS 1
    Serial.printf("Valvula c%d: %s%s%s (id %s) -> status %s\n", c + 1, estado,
                  motivo ? " / " : "", motivo ? motivo : "", id_cmd,
                  ok ? "publicado" : "NAO publicado (sem broker)");
}

bool id_ja_visto(const char* id) {
    for (int i = 0; i < IDS_LEMBRADOS; i++) {
        if (strcmp(ids_vistos[i], id) == 0) return true;
    }
    return false;
}

void lembrar_id(const char* id) {
    strncpy(ids_vistos[proximo_id], id, TAMANHO_ID_CMD);
    ids_vistos[proximo_id][TAMANHO_ID_CMD] = '\0';
    proximo_id = (proximo_id + 1) % IDS_LEMBRADOS;   // circular: o 11º apaga o 1º
}

void abrir_valvula(int c, const char* id_cmd, int duracao_s, bool por_contingencia) {
    Valvula& v = valvula[c];
    acionar_rele(c, true);
    v.aberta = true;
    v.por_contingencia = por_contingencia;
    v.abriu_ms = millis();
    v.duracao_ms = duracao_s * 1000UL;
    strncpy(v.id_cmd, id_cmd, TAMANHO_ID_CMD);
    v.id_cmd[TAMANHO_ID_CMD] = '\0';
    publicar_status_valvula(c, v.id_cmd, "aberta", nullptr, -1, por_contingencia);
}

// Regras do contrato 4.4, NESTA ordem
void processar_comando(int c, const char* texto) {
    JsonDocument doc;
    DeserializationError erro = deserializeJson(doc, texto);

    // 1. JSON inválido ou campo ausente -> rejeitado / mensagem_invalida
    const char* id = (!erro && doc["id_cmd"].is<const char*>()) ? doc["id_cmd"].as<const char*>() : nullptr;
    bool valido = id && strlen(id) > 0 && strlen(id) <= TAMANHO_ID_CMD &&
                  doc["acao"].is<const char*>() && strcmp(doc["acao"].as<const char*>(), "abrir") == 0 &&
                  doc["duracao_s"].is<int>();
    if (!valido) {
        publicar_status_valvula(c, id ? id : "invalido", "rejeitado", "mensagem_invalida", -1, false);
        return;
    }

    // 2. id_cmd repetido -> ignora em silêncio (o primeiro já foi confirmado)
    if (id_ja_visto(id)) {
        Serial.printf("Valvula c%d: id %s REPETIDO -> ignorado em silencio\n", c + 1, id);
        return;
    }
    lembrar_id(id);

    // 3. duração fora de 1..duracao_max_s -> rejeitado / duracao_invalida
    int duracao = doc["duracao_s"].as<int>();
    if (duracao < 1 || duracao > cfg.duracao_max_s) {
        publicar_status_valvula(c, id, "rejeitado", "duracao_invalida", -1, false);
        return;
    }

    // 4. válvula já aberta -> rejeitado / valvula_ocupada
    if (valvula[c].aberta) {
        // (ocupada por comando OU por contingência; a resposta é a um comando)
        publicar_status_valvula(c, id, "rejeitado", "valvula_ocupada", -1, false);
        return;
    }

    // 5. abre; o fechamento é do próprio nó, em atualizar_valvulas()
    Serial.printf("Valvula c%d: ABRINDO por %d s (id %s)\n", c + 1, duracao, id);
    abrir_valvula(c, id, duracao, false);
}

// =================================================================
// Contingência (plano 3g, versão simples da D29)
// =================================================================

// Entra se faltar broker OU servidor por offline_para_contingencia_s;
// sai assim que os dois voltarem.
void atualizar_modo() {
    bool contato_ok = mqtt.connected() && servidor_online;
    if (contato_ok) {
        ultimo_contato_ok_ms = millis();
        if (em_contingencia) {
            em_contingencia = false;
            Serial.println("Modo: NORMAL (broker e servidor de volta)");
            // O servidor pode ter perdido o estado: as demandas recomeçam do zero
            for (int c = 0; c < NUM_CANTEIROS; c++) demanda[c].pedindo = false;
        }
        return;
    }
    if (!em_contingencia &&
        millis() - ultimo_contato_ok_ms >= cfg.offline_para_contingencia_s * 1000UL) {
        em_contingencia = true;
        Serial.printf("Modo: CONTINGENCIA (%s ha %d s): irrigo sozinho abaixo de theta_emerg\n",
                      mqtt.connected() ? "servidor offline" : "sem broker",
                      cfg.offline_para_contingencia_s);
    }
}

// Uma válvula por vez (protege a bomba): se nenhuma está aberta, abre o
// primeiro canteiro abaixo de theta_emerg que não esteja em espera.
void irrigar_em_contingencia() {
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        if (valvula[c].aberta) return;   // já tem uma irrigando: espera a vez
    }
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        EstadoDemanda& d = demanda[c];
        if (d.em_espera &&
            millis() - d.inicio_espera_ms < cfg.espera_pos_irrigacao_s * 1000UL) continue;
        if (theta_atual[c] >= cfg.theta_emerg[c]) continue;

        char id[TAMANHO_ID_CMD + 1];
        snprintf(id, sizeof(id), "ct-%lu-c%d", millis() / 1000, c + 1);   // contrato 4.5
        Serial.printf("Contingencia c%d: theta %.3f < emerg %.3f -> ABRINDO por %d s (id %s)\n",
                      c + 1, theta_atual[c], cfg.theta_emerg[c], cfg.tempo_irrigacao_s[c], id);
        abrir_valvula(c, id, cfg.tempo_irrigacao_s[c], true);
        return;   // só uma por vez
    }
}

// Botão: segurado por BOTAO_SEGURAR_MS reinicia o nó. O boot desliga todos
// os relés na primeira linha, então reiniciar = fechar tudo (falha segura).
void verificar_botao() {
    static unsigned long apertado_desde = 0;
    if (digitalRead(PINO_BOTAO) == HIGH) { apertado_desde = 0; return; }   // solto
    if (apertado_desde == 0) { apertado_desde = millis(); return; }
    if (millis() - apertado_desde < BOTAO_SEGURAR_MS) return;

    Serial.println("Botao: REINICIANDO o no (as valvulas fecham no boot)");
    desligar_todos_os_reles();
    Serial.flush();
    ESP.restart();
}

void processar_fila_de_comandos() {
    for (int i = 0; i < comandos_na_fila; i++) {
        processar_comando(fila_comandos[i].c, fila_comandos[i].texto);
    }
    comandos_na_fila = 0;
}

// Chamada em TODA volta do loop(), com ou sem rede: o tempo de abertura é
// garantido pelo próprio nó (falha segura), não depende do servidor.
void atualizar_valvulas() {
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        Valvula& v = valvula[c];
        if (!v.aberta || millis() - v.abriu_ms < v.duracao_ms) continue;

        acionar_rele(c, false);
        v.aberta = false;
        long aberta_s = (millis() - v.abriu_ms + 500) / 1000;   // arredondado
        publicar_status_valvula(c, v.id_cmd, "fechada", nullptr, aberta_s, v.por_contingencia);

        // Água infiltrando: o canteiro não pede de novo durante a espera
        demanda[c].em_espera = true;
        demanda[c].inicio_espera_ms = millis();
        Serial.printf("Valvula c%d: espera de %d s antes de nova demanda\n",
                      c + 1, cfg.espera_pos_irrigacao_s);
    }
}

// =================================================================
// Config do servidor (contrato 4.6)
// =================================================================

// Lê um inteiro obrigatório dentro de [minimo, maximo]. Se faltar, vier com
// tipo errado ou fora da faixa, anota o motivo e devolve false.
bool ler_int(JsonVariantConst v, const char* nome, int minimo, int maximo,
             int& destino, String& motivo) {
    if (!v.is<int>()) { motivo = String(nome) + " ausente ou nao inteiro"; return false; }
    int x = v.as<int>();
    if (x < minimo || x > maximo) { motivo = String(nome) + " fora da faixa"; return false; }
    destino = x;
    return true;
}

bool ler_float(JsonVariantConst v, const char* nome, float minimo, float maximo,
               float& destino, String& motivo) {
    if (!v.is<float>()) { motivo = String(nome) + " ausente ou nao numerico"; return false; }
    float x = v.as<float>();
    if (x < minimo || x > maximo) { motivo = String(nome) + " fora da faixa"; return false; }
    destino = x;
    return true;
}

// Monta a config NOVA numa cópia. Só se TUDO for válido ela substitui a
// atual: nunca fica "meio aplicada" (metade nova, metade velha).
bool validar_config(JsonDocument& doc, ConfigNo& nova, String& motivo) {
    // versao = horário Unix da subida do servidor (D35): cresce sozinha
    if (!ler_int(doc["versao"], "versao", 1, 2147483647, nova.versao, motivo)) return false;
    if (!ler_int(doc["intervalo_leitura_s"], "intervalo_leitura_s", 1, 3600, nova.intervalo_leitura_s, motivo)) return false;
    if (!ler_int(doc["reenvio_demanda_s"], "reenvio_demanda_s", 1, 86400, nova.reenvio_demanda_s, motivo)) return false;
    if (!ler_int(doc["espera_pos_irrigacao_s"], "espera_pos_irrigacao_s", 0, 86400, nova.espera_pos_irrigacao_s, motivo)) return false;
    if (!ler_int(doc["duracao_max_s"], "duracao_max_s", 1, 3600, nova.duracao_max_s, motivo)) return false;
    if (!ler_int(doc["offline_para_contingencia_s"], "offline_para_contingencia_s", 1, 86400, nova.offline_para_contingencia_s, motivo)) return false;

    JsonArrayConst lista = doc["canteiros"].as<JsonArrayConst>();
    if (lista.isNull() || lista.size() != NUM_CANTEIROS) {
        motivo = "canteiros ausente ou sem 3 itens";
        return false;
    }
    bool visto[NUM_CANTEIROS] = {false, false, false};
    for (JsonObjectConst item : lista) {
        int numero;
        if (!ler_int(item["c"], "c", 1, NUM_CANTEIROS, numero, motivo)) return false;
        int c = numero - 1;
        if (visto[c]) { motivo = "canteiro repetido"; return false; }
        visto[c] = true;

        if (!ler_float(item["theta_liga"], "theta_liga", 0, 1, nova.theta_liga[c], motivo)) return false;
        if (!ler_float(item["theta_emerg"], "theta_emerg", 0, 1, nova.theta_emerg[c], motivo)) return false;
        if (nova.theta_emerg[c] >= nova.theta_liga[c]) { motivo = "theta_emerg >= theta_liga"; return false; }
        if (!ler_int(item["tempo_irrigacao_s"], "tempo_irrigacao_s", 1, nova.duracao_max_s, nova.tempo_irrigacao_s[c], motivo)) return false;

        Calibracao& cal = nova.cal[c];
        if (!ler_int(item["raw_seco"], "raw_seco", 0, 4095, cal.raw_seco, motivo)) return false;
        if (!ler_int(item["raw_molhado"], "raw_molhado", 0, 4095, cal.raw_molhado, motivo)) return false;
        if (cal.raw_seco == cal.raw_molhado) { motivo = "raw_seco == raw_molhado"; return false; }
        if (!ler_float(item["theta_seco"], "theta_seco", 0, 1, cal.theta_seco, motivo)) return false;
        if (!ler_float(item["theta_molhado"], "theta_molhado", 0, 1, cal.theta_molhado, motivo)) return false;
    }
    return true;   // 3 itens, nenhum repetido => c = 1, 2 e 3 presentes
}

void processar_config(const char* texto) {
    JsonDocument doc;
    DeserializationError erro = deserializeJson(doc, texto);
    if (erro) {
        Serial.printf("Config: IGNORADA (JSON invalido: %s). Mantida a versao %d\n",
                      erro.c_str(), cfg.versao);
        return;
    }

    ConfigNo nova = cfg;   // cópia; só vira a oficial se tudo passar
    String motivo;
    if (!validar_config(doc, nova, motivo)) {
        Serial.printf("Config: IGNORADA (%s). Mantida a versao %d\n", motivo.c_str(), cfg.versao);
        return;
    }
    if (nova.versao <= cfg.versao) {
        Serial.printf("Config: IGNORADA (versao %d nao e maior que a atual %d)\n",
                      nova.versao, cfg.versao);
        return;
    }

    cfg = nova;   // aplica tudo de uma vez
    for (int c = 0; c < NUM_CANTEIROS; c++) calibracao[c] = cfg.cal[c];
    // (Preferences/gravação na flash é um extra da D29: após reiniciar, o nó
    //  recebe de novo a config RETIDA assim que assina o tópico.)

    Serial.printf("Config: APLICADA versao %d | leitura %d s, reenvio %d s, espera %d s, "
                  "duracao max %d s, contingencia apos %d s\n",
                  cfg.versao, cfg.intervalo_leitura_s, cfg.reenvio_demanda_s,
                  cfg.espera_pos_irrigacao_s, cfg.duracao_max_s, cfg.offline_para_contingencia_s);
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        Serial.printf("  c%d: liga %.3f | emerg %.3f | irrigacao %d s | raw %d..%d -> theta %.2f..%.2f\n",
                      c + 1, cfg.theta_liga[c], cfg.theta_emerg[c], cfg.tempo_irrigacao_s[c],
                      cfg.cal[c].raw_seco, cfg.cal[c].raw_molhado,
                      cfg.cal[c].theta_seco, cfg.cal[c].theta_molhado);
    }
}

// Diagnóstico dos testes: o controle deslizante do Wokwi não mostra número.
// A cada 1 s, imprime os theta só se algum mudou (parado = silêncio).
#if THETA_AO_VIVO
void mostrar_theta_ao_vivo() {
    static unsigned long ultimo = 0;
    static float mostrado[NUM_CANTEIROS] = {-1, -1, -1};
    if (millis() - ultimo < 1000) return;
    ultimo = millis();

    bool mudou = false;
    float agora[NUM_CANTEIROS];
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        agora[c] = raw_para_theta(ler_raw_medio(PINOS_SENSOR[c]), calibracao[c]);
        if (fabsf(agora[c] - mostrado[c]) >= 0.002f) mudou = true;
    }
    if (!mudou) return;
    Serial.printf("  ao vivo: c1 %.3f | c2 %.3f | c3 %.3f   (liga %.3f, rearma >= %.3f)\n",
                  agora[0], agora[1], agora[2],
                  cfg.theta_liga[1], cfg.theta_liga[1] + HISTERESE_THETA);
    for (int c = 0; c < NUM_CANTEIROS; c++) mostrado[c] = agora[c];
}
#endif

// =================================================================
// setup() e loop()
// =================================================================

void setup() {
    desligar_todos_os_reles();   // FALHA SEGURA: primeira linha, sempre

    Serial.begin(115200);
    delay(100);
    Serial.printf("\n=== No da estufa %d — etapa 3.6 (contingencia e botao) ===\n", ESTUFA_ID);
    Serial.println("Boot: todos os reles DESLIGADOS (valvulas fechadas)");

    pinMode(PINO_BOTAO, INPUT_PULLUP);   // solto = HIGH, apertado = LOW
    dht.begin();

    // Config padrão (D18) até chegar a do servidor (etapa 3.4)
    cfg.versao = 0;
    cfg.intervalo_leitura_s = PADRAO_INTERVALO_LEITURA_S;
    cfg.reenvio_demanda_s = PADRAO_REENVIO_DEMANDA_S;
    cfg.espera_pos_irrigacao_s = PADRAO_ESPERA_POS_IRRIGACAO_S;
    cfg.duracao_max_s = PADRAO_DURACAO_MAX_S;
    cfg.offline_para_contingencia_s = PADRAO_OFFLINE_PARA_CONTINGENCIA_S;
    for (int c = 0; c < NUM_CANTEIROS; c++) {
        cfg.cal[c] = {PADRAO_RAW_SECO, PADRAO_RAW_MOLHADO,
                      PADRAO_THETA_SECO, PADRAO_THETA_MOLHADO};
        cfg.theta_liga[c] = PADRAO_THETA_LIGA;
        cfg.theta_emerg[c] = PADRAO_THETA_EMERG;
        cfg.tempo_irrigacao_s[c] = PADRAO_TEMPO_IRRIGACAO_S;
        calibracao[c] = cfg.cal[c];
        demanda[c] = {false, 0, false, 0};
        valvula[c].aberta = false;   // coerente com os relés já desligados
        valvula[c].por_contingencia = false;
        valvula[c].id_cmd[0] = '\0';
    }
    for (int i = 0; i < IDS_LEMBRADOS; i++) ids_vistos[i][0] = '\0';

    // Os 30 s até a contingência contam a partir do BOOT. Não supor millis() = 0:
    // no Wokwi o ESP.restart() não zera o relógio (visto no teste da 3.6).
    ultimo_contato_ok_ms = millis();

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

    if (config_pendente) {   // recado deixado pelo callback
        config_pendente = false;
        processar_config(config_recebida);
    }
    processar_fila_de_comandos();
    atualizar_valvulas();   // fecha no tempo certo, mesmo sem rede
    atualizar_modo();
    verificar_botao();
    ler_ar_se_possivel();

#if THETA_AO_VIVO
    mostrar_theta_ao_vivo();
#endif

    if (millis() - ultimo_ciclo >= cfg.intervalo_leitura_s * 1000UL) {
        ultimo_ciclo = millis();
        ciclo_de_leitura();
    }
}
