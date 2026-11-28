# Irrigação automática de estufas com IoT

Prova de conceito do Grau B da disciplina de Internet das Coisas (Unisinos).
Implementa e analisa o sistema especificado no Grau A
([`docs/Trabalho_IoT - Grau_A.pdf`](docs/Trabalho_IoT%20-%20Grau_A.pdf)).

Cada estufa tem um ESP32, simulado no Wokwi, que lê a umidade do substrato
de 3 canteiros. O ESP32 publica as leituras via MQTT/TLS num broker privado do
EMQX Cloud. Um serviço Python:

- grava os dados no InfluxDB;
- calcula os limiares de irrigação (FAO-56);
- escalona as irrigações em janelas, agrupando canteiros para a bomba partir
  menos vezes.

O Grafana mostra o estado das estufas, a umidade, as válvulas e as janelas.

## Resultados em uma olhada

| | |
|---|---|
| Cenários de teste | **8 de 8** da versão principal funcionaram (2 com ressalvas) |
| Agrupamento | 4 canteiros de 2 estufas numa única partida da bomba, igual ao exemplo do relatório |
| Partidas da bomba | 24 janelas para 36 irrigações (**33% menos**) |
| Latência comando → válvula | mediana **0,58 s** (p95 1,80 s) |
| Entrega ao banco | 99,9% e 100% |
| Custo | ~15 MB/mês no modo real (**1%** da cota gratuita do EMQX) |

A análise completa, com os achados e as limitações, está em
**[`docs/ANALISE.md`](docs/ANALISE.md)**.

## Documentos

| Documento | Conteúdo |
|---|---|
| [`docs/ANALISE.md`](docs/ANALISE.md) | **análise da prova de conceito**: implementação, desvios, resultados, achados e limitações |
| [`docs/evidencias/fase9/RESULTADOS.md`](docs/evidencias/fase9/RESULTADOS.md) | matriz dos 10 cenários de teste, com as evidências |
| [`docs/evidencias/fase9/06-metricas.md`](docs/evidencias/fase9/06-metricas.md) | métricas calculadas a partir do banco |
| [`docs/CONTRATO_MQTT.md`](docs/CONTRATO_MQTT.md) | tópicos, QoS, retenção e formato das mensagens |
| [`docs/DECISOES.md`](docs/DECISOES.md) | 38 decisões (contexto, alternativas, consequências) |
| [`docs/PLANO_DE_IMPLEMENTACAO.md`](docs/PLANO_DE_IMPLEMENTACAO.md) | plano, fases e roteiro de testes |
| [`docs/evidencias/`](docs/evidencias/) | logs, consultas e prints de cada fase |

## Estrutura

```
firmware/estufa/   código do ESP32 (copiado para o wokwi.com)
servidor/          serviço Python: app/ (código), tests/ (pytest), config/estufas.yaml
grafana/           fonte de dados e painel provisionados por arquivo
tools/             gerador de senhas do .env e cálculo das métricas
docs/              análise, contrato, decisões, plano e evidências
```

## Como rodar do zero

Pré-requisitos:

- Docker Desktop aberto;
- Python 3.13 (`py -3.13`), só para os testes e as métricas;
- uma conta no [EMQX Cloud](https://www.emqx.com/en/cloud) e outra no
  [Wokwi](https://wokwi.com).

### 1. Broker (EMQX Cloud Serverless, uma vez)

Crie um deployment Serverless e configure:

1. **Usuários:** `servidor`, `estufa1` e `estufa2`, cada um com uma senha diferente.
2. **ACL em lista branca:**
   - a regra `Deny #` para todos os usuários;
   - as permissões mínimas de cada um, conforme a seção de ACL do
     [contrato](docs/CONTRATO_MQTT.md) (D03).
3. **Endereço:** anote o endereço do deployment (porta 8883).

A CA do broker já está no repositório: `servidor/certs/emqx-ca.crt` e
`firmware/estufa/ca_emqx.h`.

### 2. Servidor, banco e painel (Docker)

```powershell
Copy-Item .env.example .env          # se ainda não existir
py -3.13 tools/gerar_segredos.py     # gera as senhas do InfluxDB e do Grafana (não sobrescreve)
```

Preencha à mão no `.env` os dados do EMQX: `MQTT_HOST`, `MQTT_PORT` (8883),
`MQTT_USER` (`servidor`) e `MQTT_PASS`. Depois:

```powershell
docker compose up -d --build     # sobe InfluxDB, Grafana e o servidor Python
docker compose ps                # influxdb "healthy", grafana e servidor "Up"
docker compose logs -f servidor  # acompanha o servidor (Ctrl+C só sai do log)
```

No log devem aparecer a conexão ao broker, a mensagem `limiares gravados` e a
config publicada para as duas estufas.

- Mudou o `servidor/config/estufas.yaml`? Rode `docker compose restart servidor`.
- Mudou o código Python? Rode `docker compose up -d --build servidor`.
- O modo (`demo` ou `real`) fica na primeira linha do YAML.

### 3. Nós (Wokwi)

1. Crie um projeto ESP32 no Wokwi e copie para ele os arquivos de
   `firmware/estufa/`:
   - `sketch.ino`, `config.h` e `ca_emqx.h`;
   - `diagram.json`, o circuito: 3 potenciômetros, 3 relés com LEDs, o DHT22
     e o botão de reinício;
   - `libraries.txt`, com as versões fixas das bibliotecas.
2. Crie no projeto o arquivo `segredos.h`, a partir do `segredos.h.example`,
   com o endereço do broker, o usuário `estufa1` e a senha dele.
3. Rode a simulação. O Serial deve mostrar a conexão TLS, a config recebida e
   as leituras.
4. **Estufa 2:** use "Save a copy" e mude só `ESTUFA_ID 2` (em `config.h`) e o
   usuário e a senha para `estufa2` (em `segredos.h`).

> Os projetos gratuitos do Wokwi são **públicos**, e o `segredos.h` colado lá
> fica visível. Por isso cada nó tem a sua credencial com ACL mínima. Troque as
> senhas no EMQX depois de uma apresentação.
>
> Deixe as duas simulações em **janelas lado a lado**. A aba em segundo plano
> desacelera e o broker derruba a conexão (D31).

### 4. Acesso (só deste computador)

- **Grafana:** <http://localhost:3000>, usuário `admin`, com a senha
  `GRAFANA_ADMIN_PASS` do `.env`. O painel fica em
  **Dashboards → Irrigacao → Irrigação das estufas**. Ele é gerado a partir de
  `grafana/dashboards/irrigacao.json`; para mudar, edite o arquivo, e o Grafana
  recarrega em até 30 s.
- **InfluxDB:** <http://localhost:8086>, usuário `admin`, com a senha
  `INFLUX_ADMIN_PASS` do `.env`.

Para fazer uma irrigação, gire um potenciômetro para baixo do θ_liga do canteiro
(a linha tracejada no painel). Na próxima janela (até 120 s no modo demo):

- o servidor manda abrir a válvula;
- o LED do relé acende pelo tempo do perfil;
- o painel mostra a janela e a válvula aberta.

### 5. Desligar

```powershell
docker compose down              # para os contêineres; os dados ficam nos volumes
```

Só use `docker compose down -v` se quiser apagar **tudo**, inclusive o histórico
do banco, que é a base das métricas.

## Testes

Os testes cobrem as funções puras: limiares, interpretação das mensagens,
quadro de demandas, escalonador e métricas. Eles não precisam de broker nem de
banco.

```powershell
py -3.13 -m venv .venv; .venv\Scripts\pip install -r servidor/requirements.txt   # uma vez
cd servidor; ..\.venv\Scripts\python -m pytest -q; cd ..      # 91 testes do servidor
.venv\Scripts\python -m pytest tools -q                        # 7 testes das métricas
```

Para depurar o servidor fora do Docker, use um servidor só por vez, porque os
dois usariam o mesmo `client_id`:

```powershell
docker compose stop servidor
cd servidor; $env:INFLUX_URL = "http://localhost:8086"; ..\.venv\Scripts\python -m app.main
```

## Métricas

Calculadas a partir do InfluxDB (o Docker precisa estar no ar):

```powershell
.venv\Scripts\python tools/metricas.py --desde -24h
.venv\Scripts\python tools/metricas.py --desde 2026-11-24T22:49:00Z --saida docs/evidencias/fase9/06-metricas.md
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
| 7 — Análise e alertas | fora da versão reduzida (D29); ver [trabalhos futuros](docs/ANALISE.md#8-trabalhos-futuros) |
| 8 — Painéis | concluída |
| 9 — Testes e evidências | concluída ([resultados](docs/evidencias/fase9/RESULTADOS.md)) |
| 10 — Análise e documentação final | concluída ([análise](docs/ANALISE.md)) |

## Segurança

- Os segredos ficam fora do Git: `.env` e `firmware/estufa/segredos.h`. Só os
  modelos `.example` são versionados.
- TLS com a CA verificada nos dois lados (nunca `setInsecure()`).
- Um usuário por cliente no EMQX, com ACL em lista branca.
- O InfluxDB e o Grafana só escutam em `localhost`.
