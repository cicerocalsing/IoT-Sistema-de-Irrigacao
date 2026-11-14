# Irrigação automática de estufas com IoT

Prova de conceito do Grau B da disciplina de Internet das Coisas (Unisinos).
Implementa o sistema especificado no Grau A
([`docs/Trabalho_IoT - Grau_A.pdf`](docs/Trabalho_IoT%20-%20Grau_A.pdf)).

ESP32 simulados no Wokwi (um por estufa, 3 canteiros cada) medem a umidade do
substrato e publicam via MQTT/TLS num broker privado do EMQX Cloud. Um serviço
Python grava os dados no InfluxDB, calcula os limiares (FAO-56), escalona as
irrigações em janelas para proteger a bomba e gera alertas. O Grafana mostra os
painéis.

## Documentos

| Documento | Conteúdo |
|---|---|
| [`docs/PLANO_DE_IMPLEMENTACAO.md`](docs/PLANO_DE_IMPLEMENTACAO.md) | plano completo, fases e cronograma |
| `docs/CONTRATO_MQTT.md` | tópicos, QoS, retenção e formato das mensagens |
| `docs/DECISOES.md` | registro de decisões (contexto, alternativas, consequências) |
| `docs/evidencias/` | prints, logs e consultas dos testes |

## Estrutura

```
firmware/estufa/   código do ESP32 (copiado para o wokwi.com)
servidor/          serviço Python (ingestão, escalonador, análise)
grafana/           painéis e fonte de dados provisionados por arquivo
tools/             simulador de nó em Python (ESP32 falso)
```

## Andamento

| Fase | Situação |
|---|---|
| 0 — Repositório, ambiente e contrato | concluída |
| 1 — Broker EMQX Cloud | concluída |
| 2 — ESP32 no Wokwi com TLS | concluída |
| 3 — Firmware | — |
| 4 — Docker (InfluxDB + Grafana) | — |
| 5 — Ingestão | — |
| 6 — Escalonador | — |
| 7 — Análise e alertas | — |
| 8 — Painéis | — |
| 9 — Testes e evidências | — |
| 10 — Documentação final | — |

## Como rodar

_Será preenchido a partir da Fase 4._
