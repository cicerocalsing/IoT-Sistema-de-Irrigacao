// Configuração fixa do nó da estufa: pinos, identificação e valores padrão.
// SEM segredos (eles ficam no segredos.h, fora do Git).
// Os valores "padrão" valem só até chegar a config do servidor (D18).

#pragma once

#include <Arduino.h>

// ---------------------------------------------------------------
// Identificação
// ---------------------------------------------------------------
#define ESTUFA_ID 1            // estufa 2: troque para 2 (e o usuário no segredos.h)
#define NUM_CANTEIROS 3

// ---------------------------------------------------------------
// Pinos (CLAUDE.md): sensores no ADC1, que funciona junto com o Wi-Fi
// ---------------------------------------------------------------
const uint8_t PINOS_SENSOR[NUM_CANTEIROS] = {34, 35, 32};   // potenciômetros
const uint8_t PINOS_RELE[NUM_CANTEIROS]   = {25, 26, 27};   // relés das válvulas
const uint8_t PINO_DHT = 4;                                 // DHT22 (ar)
const uint8_t PINO_BOTAO = 13;                              // botão de reinício

// Polaridade do relé. No Wokwi o módulo é ativo em nível ALTO;
// muitos módulos reais são ativos em nível BAIXO (troque para LOW).
#define RELE_ATIVO_EM HIGH
#define RELE_LIGADO    RELE_ATIVO_EM
#define RELE_DESLIGADO (RELE_ATIVO_EM == HIGH ? LOW : HIGH)

// ---------------------------------------------------------------
// Leitura dos sensores
// ---------------------------------------------------------------
#define AMOSTRAS_POR_LEITURA 10      // média de 10 leituras do ADC (reduz ruído)
#define INTERVALO_DHT_MS 2000        // o DHT22 não aceita leituras mais rápidas

// ---------------------------------------------------------------
// Rede (Wi-Fi e MQTT)
// ---------------------------------------------------------------
#define WIFI_CANAL 6                   // canal do Wokwi-GUEST: pula a busca de redes
#define INTERVALO_RECONEXAO_MS 5000    // espera entre tentativas de conectar ao broker
#define INTERVALO_REINICIO_WIFI_MS 15000  // sem Wi-Fi por este tempo: recomeça a conexão
#define MQTT_KEEP_ALIVE_S 60           // folga para a simulação lenta (D31); a telemetria de 10 s mantém a conexão ativa
#define MQTT_TIMEOUT_MS 5000           // tempo máximo de cada operação MQTT
#define MQTT_TAMANHO_BUFFER 1024       // a config (contrato 4.6) passa de 128 bytes

// ---------------------------------------------------------------
// Config PADRÃO conservadora (D18): usada até chegar a do servidor.
// Limiares baixos = só irriga quando o canteiro está bem seco.
// ---------------------------------------------------------------
#define PADRAO_INTERVALO_LEITURA_S 10
#define PADRAO_REENVIO_DEMANDA_S 60
#define PADRAO_ESPERA_POS_IRRIGACAO_S 90
#define PADRAO_DURACAO_MAX_S 60
#define PADRAO_OFFLINE_PARA_CONTINGENCIA_S 30
#define PADRAO_THETA_LIGA 0.20f
#define PADRAO_THETA_EMERG 0.15f
#define PADRAO_TEMPO_IRRIGACAO_S 20
#define PADRAO_RAW_SECO 0
#define PADRAO_RAW_MOLHADO 4095
#define PADRAO_THETA_SECO 0.05f
#define PADRAO_THETA_MOLHADO 0.50f

// Histerese da demanda: depois de pedir água, o canteiro só "rearma" quando
// theta sobe acima de theta_liga + HISTERESE_THETA (evita rajada por ruído).
#define HISTERESE_THETA 0.01f

// ---------------------------------------------------------------
// Comandos de válvula (contrato 4.4)
// ---------------------------------------------------------------
#define IDS_LEMBRADOS 10          // últimos id_cmd guardados para descartar repetidos
#define TAMANHO_ID_CMD 32         // máximo de caracteres de um id_cmd
#define FILA_COMANDOS 4           // comandos recebidos esperando o loop() processar

// ---------------------------------------------------------------
// Botão de reinício
// ---------------------------------------------------------------
#define BOTAO_SEGURAR_MS 200      // apertado por este tempo = reinicia (ignora ruído)

// ---------------------------------------------------------------
// Diagnóstico (só para a etapa 3.1; desligar depois)
// ---------------------------------------------------------------
#define THETA_AO_VIVO 1  // 1 = a cada 1 s, mostra os theta no serial QUANDO mudam (para os testes)
#define TESTE_RELES 0  // 1 = no boot, acende cada relé por 1 s para conferir a polaridade
