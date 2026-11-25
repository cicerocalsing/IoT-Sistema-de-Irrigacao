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
| 3 — Firmware | concluída |
| 4 — Docker (InfluxDB + Grafana) | concluída |
| 5 — Ingestão | concluída |
| 6 — Escalonador | concluída |
| 7 — Análise e alertas | — |
| 8 — Painéis | concluída |
| 9 — Testes e evidências | concluída ([resultados](docs/evidencias/fase9/RESULTADOS.md)) |
| 10 — Documentação final | — |

## Como rodar

Pré-requisitos: Docker Desktop aberto e Python 3.13 (`py -3.13`).

1. Segredos (uma vez):
   ```powershell
   Copy-Item .env.example .env          # se ainda não existir
   py -3.13 tools/gerar_segredos.py     # gera as senhas vazias (InfluxDB e Grafana)
   ```
   Preencha à mão no `.env` os dados do EMQX (`MQTT_HOST`, `MQTT_PASS`, ...).
2. Sistema completo:
   ```powershell
   docker compose up -d --build     # sobe InfluxDB, Grafana e o servidor Python
   docker compose ps                # influxdb "healthy", grafana e servidor "Up"
   docker compose logs -f servidor  # acompanha o servidor (Ctrl+C só sai do log)
   ```
   Mudou o `servidor/config/estufas.yaml`? `docker compose restart servidor`.
   Mudou o código Python? `docker compose up -d --build servidor`.
3. Acesso (só deste computador):
   - InfluxDB: <http://localhost:8086> — usuário `admin`, senha `INFLUX_ADMIN_PASS` do `.env`
   - Grafana: <http://localhost:3000> — usuário `admin`, senha `GRAFANA_ADMIN_PASS` do `.env`
     (a fonte de dados InfluxDB já vem cadastrada). Painel pronto em
     **Dashboards → Irrigacao → Irrigação das estufas** (gerado de
     `grafana/dashboards/irrigacao.json`; para mudar, edite o arquivo; o
     Grafana recarrega em até 30 s)
4. Desligar: `docker compose down` (os dados ficam nos volumes).
   Apagar **tudo**, inclusive os dados: `docker compose down -v`.

### Testes e depuração do servidor (fora do Docker)

```powershell
py -3.13 -m venv .venv; .venv\Scripts\pip install -r servidor/requirements.txt   # uma vez
cd servidor
..\.venv\Scripts\python -m pytest -q          # testes das funções puras
docker compose stop servidor                  # só UM servidor por vez (mesmo client_id)
$env:INFLUX_URL = "http://localhost:8086"; ..\.venv\Scripts\python -m app.main
```

### Métricas da prova de conceito

```powershell
.venv\Scripts\python -m pytest tools -q                       # testes das contas
.venv\Scripts\python tools/metricas.py --desde -24h           # relatório no terminal
.venv\Scripts\python tools/metricas.py --desde -24h --saida docs/evidencias/fase9/06-metricas.md
```

### Estufa 2 no Wokwi

Mesmo firmware: copie o projeto da estufa 1 ("Save a copy") e mude só
`ESTUFA_ID 2` (`config.h`) e `MQTT_USUARIO "estufa2"` + a senha (`segredos.h`).
Deixe as duas simulações em janelas lado a lado (a aba em segundo plano
desacelera e derruba a conexão, D31).
