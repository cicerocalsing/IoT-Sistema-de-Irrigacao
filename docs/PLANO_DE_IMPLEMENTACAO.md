# Plano de implementação — Irrigação automática de estufas com IoT (Grau B)

> Documento de referência da implementação. Ele parte do relatório do Grau A
> (`docs/Trabalho_IoT - Grau_A.pdf`) e das decisões tomadas durante o planejamento.
> Quando o código e este plano divergirem, a divergência deve ser registrada em
> `docs/DECISOES.md` com o motivo.

---

## Sumário

1. [O que vamos construir](#1-o-que-vamos-construir)
2. [O que muda em relação ao relatório do Grau A](#2-o-que-muda-em-relação-ao-relatório-do-grau-a)
3. [Como vamos trabalhar (e aprender)](#3-como-vamos-trabalhar-e-aprender)
4. [Ferramentas e contas necessárias](#4-ferramentas-e-contas-necessárias)
5. [Estrutura do repositório](#5-estrutura-do-repositório)
6. [O contrato: tópicos e mensagens MQTT](#6-o-contrato-tópicos-e-mensagens-mqtt)
7. [Configuração do sistema (estufas, canteiros e perfis)](#7-configuração-do-sistema)
8. [Fases da implementação](#8-fases-da-implementação)
9. [Roteiro de testes e demonstração](#9-roteiro-de-testes-e-demonstração)
10. [Riscos e planos B](#10-riscos-e-planos-b)
11. [Cronograma](#11-cronograma)
12. [Glossário](#12-glossário)

---

## 1. O que vamos construir

Uma **prova de conceito** completa do sistema especificado no Grau A, cobrindo as
quatro etapas do ciclo de IoT:

| Etapa | O que existe na prova de conceito |
|---|---|
| Sensoriamento | 2 nós ESP32 simulados no Wokwi, cada um com 3 canteiros (potenciômetros no lugar dos sensores de umidade) e um DHT22 |
| Comunicação | MQTT 3.1.1 sobre TLS até um broker privado no EMQX Cloud (Serverless), com usuário/senha e ACL |
| Armazenamento e análise | Serviço Python (ingestão, escalonador, análise) + InfluxDB 2 |
| Visualização | Grafana com painéis e alertas |

```
 Wokwi (navegador)                     Nuvem                        Seu computador (Docker)
┌────────────────────────┐                                   ┌──────────────────────────────┐
│ ESP32 estufa 1         │                                   │ servidor (Python)            │
│  3 potenciômetros      │      MQTT/TLS      ┌──────────┐   │  ├─ ingestão                 │
│  3 relés + LEDs        │◀─────────────────▶│  EMQX    │◀─▶│  ├─ escalonador              │
│  DHT22, botão          │      porta 8883    │  Cloud   │   │  └─ análise / alertas        │
├────────────────────────┤                    │ (broker) │   │ InfluxDB 2 (séries temporais)│
│ ESP32 estufa 2 (igual) │◀─────────────────▶└──────────┘   │ Grafana (painéis e alertas)  │
└────────────────────────┘                                   └──────────────────────────────┘
```

**Por que essa divisão funciona:** o Wokwi gratuito não alcança o seu computador
diretamente (o gateway privado é pago), mas alcança a internet. O broker na nuvem
fica no meio: os ESP32 e o servidor se conectam a ele *de saída*, então ninguém
precisa abrir portas no seu roteador.

---

## 2. O que muda em relação ao relatório do Grau A

Ao detalhar a implementação, apareceram pontos que o relatório não cobria ou que
precisam de ajuste. Cada um vira uma entrada em `docs/DECISOES.md`.

### 2.1 Biblioteca MQTT do ESP32: `PubSubClient` → `MQTT` (arduino-mqtt, de Joël Gähwiler)

- **Problema:** a documentação do PubSubClient diz que ele *só publica com QoS 0*
  (assina com QoS 0 ou 1) e limita mensagens a 256 bytes por padrão. O relatório
  prevê que o nó publique demandas e confirmações de válvula com **QoS 1**.
- **Decisão:** usar a biblioteca **MQTT** de Joël Gähwiler (`256dpi/arduino-mqtt`,
  disponível no Library Manager), que publica com QoS 0, 1 e 2, suporta *last will*,
  mensagens retidas e funciona com `WiFiClientSecure` (TLS).
- **O que aprender:** ler a seção de limitações de uma biblioteca antes de adotá-la;
  requisitos de protocolo (QoS) restringem a escolha de bibliotecas.
- **Ação:** confirmar a API atual na documentação da biblioteca antes de usar.

### 2.2 E se o *servidor* cair, mas o broker continuar no ar?

- **Lacuna:** o relatório prevê o modo de contingência quando o nó perde o broker.
  Mas, se o serviço Python parar, o nó continua conectado ao broker, publica
  demandas e **ninguém responde** — as plantas ficariam sem água.
- **Decisão:** o servidor também registra um *last will* em `servidor/status`
  (`offline`, retido). O nó assina esse tópico e entra em contingência se o
  servidor estiver `offline` por mais que um tempo configurável.
- **O que aprender:** revisão de projeto — procurar falhas que o desenho não cobre;
  LWT serve para qualquer cliente, não só para os dispositivos.

### 2.3 ACL do EMQX Serverless começa liberando tudo

- **Fato:** pela documentação do EMQX, a autorização vem em *modo lista negra*: se
  nenhuma regra casar, a ação é **permitida**. O botão para trocar de modo não
  existe no Serverless.
- **Decisão:** criar uma regra *All Users*, tópico `#`, ação Publish & Subscribe,
  **Deny** (vira lista branca) e liberar só o necessário por usuário.
- **O que aprender:** "seguro por padrão" nem sempre é o padrão; sempre testar que
  o acesso *negado* está mesmo negado.

### 2.4 Projetos gratuitos do Wokwi são públicos

- **Fato:** no plano gratuito, os projetos do Wokwi são públicos. Usuário e senha
  do MQTT escritos no código ficam visíveis.
- **Decisão (defesa em profundidade):** cada nó tem credencial própria com ACL
  mínima (só a própria estufa); as salvaguardas do firmware limitam o dano; as
  senhas são **trocadas** depois da apresentação. Nunca reutilizar essas senhas.
- **O que aprender:** modelagem de ameaças realista — quando não dá para esconder
  um segredo, limita-se o que ele permite fazer.

### 2.5 Modo demonstração (tempo acelerado)

- **Problema:** leituras a cada 5 min e janelas de 1 h tornam a demonstração
  inviável em 15 minutos.
- **Decisão:** todos os tempos ficam em configuração, com dois perfis:
  `real` (valores do relatório) e `demo` (ex.: leitura a cada 10 s, janela a cada
  2 min, irrigação de 20 s, verificação após 30 s, janelas o dia todo).
- **O que aprender:** parametrizar tempos desde o início torna o sistema testável.

### 2.6 Hora e carimbo de tempo (timestamp)

- **Decisão:** o **servidor** é a fonte da verdade do horário — grava cada ponto
  com o horário de chegada. O nó sincroniza o relógio via NTP só para o TLS e para
  logs, e envia um contador `seq` para detectar mensagens perdidas.
- **Por quê:** relógio de microcontrolador sem bateria não é confiável; um único
  relógio (servidor) evita séries temporais desalinhadas.

### 2.7 InfluxDB **2.x**

- **Decisão:** usar a imagem oficial `influxdb:2` (linguagem Flux, cliente Python
  `influxdb-client`).
- **Por quê:** versão madura, muito documentada, com provisionamento simples por
  variáveis de ambiente no Docker e integração direta com o Grafana. Evita
  depender de detalhes de versões mais novas durante o semestre.

### 2.8 Demanda com histerese e período de espera

- **Problema:** se o nó publicar demanda a cada leitura abaixo do limiar, o
  servidor recebe dezenas de demandas iguais.
- **Decisão:** o nó publica a demanda **quando cruza** o limiar e, enquanto
  continuar abaixo, reenvia no máximo a cada `reenvio_demanda_s`. Depois de uma
  irrigação, o canteiro fica em **período de espera** (`espera_pos_irrigacao_s`)
  sem gerar demanda, para a água infiltrar.

---

## 3. Como vamos trabalhar (e aprender)

O objetivo é **implementar e aprender**. Por isso o trabalho com o Claude Code
segue um ritmo fixo em cada fase:

1. **Explicar antes de codar:** o conceito, o porquê da decisão e as alternativas
   que foram descartadas.
2. **Plano curto da fase:** quais arquivos serão criados, em que ordem.
3. **Passos pequenos:** um pedaço de cada vez, cada um testável.
4. **Você executa:** o Claude Code escreve, você roda, observa e confirma. Ações
   em contas externas (EMQX, Wokwi, Telegram) são feitas por você, com o Claude
   Code guiando.
5. **Explicação do código:** as partes importantes, linha a linha quando valer.
6. **Checagem de entendimento:** 2 ou 3 perguntas no fim de cada fase.
7. **Commit:** uma mensagem que descreve o que mudou e por quê.

Regras de ouro:

- **Nenhum segredo no Git.** Senhas e tokens ficam em `.env` (ignorado pelo Git);
  o repositório só tem `.env.example`.
- **Lógica pura separada de entrada e saída.** Cálculo de limiar, agrupamento e
  verificação são funções puras, testadas com `pytest` sem rede nem banco.
- **Toda decisão nova vai para `docs/DECISOES.md`** (data, contexto, decisão,
  alternativas, consequências).

---

## 4. Ferramentas e contas necessárias

| Ferramenta | Para quê | Observação |
|---|---|---|
| Git + GitHub (opcional) | Versionar o projeto | Repositório privado |
| VS Code (ou outro editor) | Editar o código | Extensões Python e Docker ajudam |
| Python 3.12 | Serviço do servidor e testes | Ambiente virtual (`venv`) |
| Docker Desktop | InfluxDB, Grafana e o serviço | `docker compose` |
| MQTTX (aplicativo) | Cliente MQTT gráfico para testar o broker sem código | Gratuito, da própria EMQ |
| Conta Wokwi | Simular os ESP32 | Plano gratuito: projetos públicos |
| Conta EMQX Cloud | Broker MQTT privado | Plano Serverless gratuito |
| Telegram (opcional) | Receber alertas do Grafana | Bot criado no @BotFather |
| Claude Code | Par de programação e tutor | Lê `CLAUDE.md` automaticamente |

**Fluxo do firmware:** o Wokwi gratuito não tem a extensão do VS Code (é paga).
O código do ESP32 fica no repositório (`firmware/estufa/`) e é copiado para o
projeto no wokwi.com — `sketch.ino`, `diagram.json` e `libraries.txt`.

---

## 5. Estrutura do repositório

```
irrigacao-iot/
├── CLAUDE.md                     # contexto e regras para o Claude Code
├── README.md                     # como rodar o projeto
├── .gitignore
├── .env.example                  # modelo das variáveis secretas (sem valores reais)
├── docker-compose.yml            # influxdb + grafana + servidor
├── docs/
│   ├── Trabalho_IoT - Grau_A.pdf # relatório do Grau A
│   ├── PLANO_DE_IMPLEMENTACAO.md # este documento
│   ├── DECISOES.md               # registro de decisões
│   ├── CONTRATO_MQTT.md          # tópicos e mensagens (gerado na Fase 0)
│   └── evidencias/               # prints e logs para o relatório do Grau B
├── firmware/
│   └── estufa/
│       ├── sketch.ino            # código do nó
│       ├── config.h              # pinos, tempos, ids (sem senha)
│       ├── segredos.h.example    # modelo para Wi-Fi/MQTT (o real não vai ao Git)
│       ├── diagram.json          # circuito do Wokwi
│       └── libraries.txt         # bibliotecas do Wokwi
├── servidor/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── config/
│   │   └── estufas.yaml          # estufas, canteiros, perfis, tempos
│   ├── certs/                    # CA do EMQX (pública, pode ir ao Git)
│   ├── app/
│   │   ├── main.py               # inicialização
│   │   ├── configuracao.py       # carrega e valida o YAML
│   │   ├── mqtt_cliente.py       # conexão TLS, LWT, assinaturas
│   │   ├── ingestao.py           # mensagens → InfluxDB
│   │   ├── banco.py              # escrita e consulta no InfluxDB
│   │   ├── estado.py             # estado em memória (demandas, válvulas, nós)
│   │   ├── limiares.py           # FAO-56: θ_liga, θ_emerg   (puro)
│   │   ├── escalonador.py        # janelas, grupos, sequência (núcleo puro)
│   │   └── analise.py            # verificação, falhas, alertas (núcleo puro)
│   └── tests/                    # pytest das funções puras
├── grafana/
│   └── provisioning/
│       ├── datasources/influxdb.yml
│       └── dashboards/ (painel.yml + irrigacao.json)
└── tools/
    └── simulador_no.py           # "ESP32 falso" em Python para testar o servidor
```

**Por que um simulador de nó em Python?** Testar o servidor só pelo Wokwi é lento
(abrir navegador, compilar, mexer em potenciômetros). Um script que publica as
mesmas mensagens de um ESP32 permite testar o escalonador em segundos e simular
quantas estufas quiser. É um *dublê de teste* (test double).

---

## 6. O contrato: tópicos e mensagens MQTT

O contrato é a **interface entre o firmware e o servidor**. Ele é definido antes
de escrever código, para que os dois lados possam ser feitos e testados
separadamente. Toda mensagem é JSON. Prefixo `estufa/{e}/`, com `e` = 1, 2, …
e canteiro `c` = 1, 2, …

| Tópico | Direção | QoS | Retido | Conteúdo |
|---|---|---|---|---|
| `estufa/{e}/telemetria` | nó → servidor | 0 | não | ar e estado geral |
| `estufa/{e}/canteiro/{c}/umidade` | nó → servidor | 0 | não | leitura do substrato |
| `estufa/{e}/canteiro/{c}/demanda` | nó → servidor | 1 | não | pedido de irrigação |
| `estufa/{e}/canteiro/{c}/valvula` | servidor → nó | 1 | **nunca** | comando com duração |
| `estufa/{e}/canteiro/{c}/valvula/status` | nó → servidor | 1 | não | confirmação |
| `estufa/{e}/config` | servidor → nó | 1 | **sim** | perfis e limiares |
| `estufa/{e}/status` | nó (LWT) → todos | 1 | sim | `online` / `offline` |
| `servidor/status` | servidor (LWT) → nós | 1 | sim | `online` / `offline` |

Exemplos de mensagens:

```jsonc
// estufa/1/telemetria
{"seq": 812, "temp_c": 27.4, "umid_ar": 61.0, "modo": "normal", "uptime_s": 4021}

// estufa/1/canteiro/2/umidade
{"seq": 813, "theta": 0.274, "raw": 2310}

// estufa/1/canteiro/2/demanda
{"seq": 814, "theta": 0.251, "theta_liga": 0.26, "deficit": 0.009}

// estufa/1/canteiro/2/valvula   (servidor → nó)
{"id_cmd": "j0042-e1c2", "acao": "abrir", "duracao_s": 20}

// estufa/1/canteiro/2/valvula/status
{"id_cmd": "j0042-e1c2", "estado": "fechada", "aberta_s": 20, "origem": "comando"}
// estado: "aberta" | "fechada" | "rejeitado"   origem: "comando" | "contingencia"
// quando rejeitado: {"id_cmd": "...", "estado": "rejeitado", "motivo": "duracao_acima_do_maximo"}

// estufa/1/config   (retido)
{
  "versao": 3,
  "intervalo_leitura_s": 10,
  "intervalo_pos_irrigacao_s": 5,
  "duracao_pos_irrigacao_s": 60,
  "reenvio_demanda_s": 60,
  "espera_pos_irrigacao_s": 90,
  "duracao_max_s": 60,
  "offline_para_contingencia_s": 30,
  "canteiros": [
    {"c": 1, "perfil": "alta",  "theta_liga": 0.316, "theta_emerg": 0.266, "tempo_irrigacao_s": 20,
     "raw_seco": 0, "raw_molhado": 4095},
    {"c": 2, "perfil": "media", "theta_liga": 0.260, "theta_emerg": 0.210, "tempo_irrigacao_s": 25,
     "raw_seco": 0, "raw_molhado": 4095},
    {"c": 3, "perfil": "baixa", "theta_liga": 0.204, "theta_emerg": 0.154, "tempo_irrigacao_s": 30,
     "raw_seco": 0, "raw_molhado": 4095}
  ]
}
```

Decisões embutidas no contrato (e por quê):

- **QoS 0 para leituras:** uma leitura perdida é substituída pela próxima.
- **QoS 1 para demanda, comando e status:** precisam chegar; QoS 1 pode duplicar,
  por isso o `id_cmd` permite ao nó **descartar duplicatas** (idempotência).
- **Comando nunca retido:** um "abrir" retido seria reexecutado a cada reconexão.
- **Configuração retida:** o nó recebe os parâmetros vigentes ao conectar.
- **Duração dentro do comando:** se a mensagem de "fechar" se perdesse, a válvula
  ficaria aberta; com a duração no comando, quem fecha é o próprio nó.
- **`versao` na config:** o nó só aplica e grava na memória uma config mais nova.

ACL no EMQX (lista branca):

| Usuário | Publica em | Assina |
|---|---|---|
| `estufa1` | `estufa/1/telemetria`, `estufa/1/canteiro/+/umidade`, `estufa/1/canteiro/+/demanda`, `estufa/1/canteiro/+/valvula/status`, `estufa/1/status` | `estufa/1/canteiro/+/valvula`, `estufa/1/config`, `servidor/status` |
| `estufa2` | idem, com `2` | idem, com `2` |
| `servidor` | `estufa/+/canteiro/+/valvula`, `estufa/+/config`, `servidor/status` | `estufa/#` |
| *All Users* | — | **Deny `#` (pub e sub)** — regra que transforma em lista branca |

> Atenção ao curinga `+`: `estufa/1/canteiro/+/valvula` **não** casa com
> `estufa/1/canteiro/2/valvula/status`. É por isso que o nó pode assinar comandos
> sem receber as próprias confirmações.

---

## 7. Configuração do sistema

Arquivo `servidor/config/estufas.yaml` (exemplo):

```yaml
modo: demo            # demo | real

solo:                 # referência FAO-56 (valores ilustrativos do relatório)
  theta_cc: 0.40      # capacidade de campo (m³/m³)
  theta_pm: 0.12      # ponto de murcha (m³/m³)
  folga_emergencia: 0.05   # theta_emerg = theta_liga - folga

perfis:               # p = fração de depleção (FAO-56)
  alta:  {p: 0.3, tempo_irrigacao_s: {real: 120, demo: 20}}
  media: {p: 0.5, tempo_irrigacao_s: {real: 150, demo: 25}}
  baixa: {p: 0.7, tempo_irrigacao_s: {real: 180, demo: 30}}

bomba:
  capacidade_lh: 3000
  sobreposicao_s: 3   # o grupo seguinte abre 3 s antes do anterior fechar

tempos:
  real: {leitura_s: 300, janela_s: 3600, janela_inicio: "07:00", janela_fim: "18:00",
         verificacao_apos_s: 900, duracao_max_s: 600, offline_para_contingencia_s: 300}
  demo: {leitura_s: 10, janela_s: 120, janela_inicio: "00:00", janela_fim: "23:59",
         verificacao_apos_s: 30, duracao_max_s: 60, offline_para_contingencia_s: 30}

estufas:
  - id: 1
    canteiros:
      - {c: 1, perfil: alta,  vazao_lh: 1200, especie: impatiens}
      - {c: 2, perfil: media, vazao_lh: 1000, especie: tagete}
      - {c: 3, perfil: baixa, vazao_lh: 900,  especie: onze-horas}
  - id: 2
    canteiros:
      - {c: 1, perfil: alta,  vazao_lh: 800,  especie: amor-perfeito}
      - {c: 2, perfil: media, vazao_lh: 1100, especie: flor-de-mel}
      - {c: 3, perfil: alta,  vazao_lh: 700,  especie: boca-de-leao}
```

Os limiares saem da equação do relatório: `θ_liga = θ_CC − p·(θ_CC − θ_PM)`.
Com θ_CC = 0,40 e θ_PM = 0,12: alta → 0,316; média → 0,260; baixa → 0,204.
As vazões foram escolhidas para que o agrupamento **precise** formar mais de um
grupo na demonstração (soma > 3.000 L/h).

**Por que o servidor calcula os limiares e envia ao nó?** Uma única fonte da
verdade: mudar `p` de um perfil no YAML atualiza todos os canteiros daquele perfil,
sem regravar firmware. É o requisito "configurável por canteiro, sem alteração de
código" do relatório.

---

## 8. Fases da implementação

Cada fase tem: **objetivo**, **conceitos que você vai aprender**, **passos**,
**decisões e porquês**, **pronto quando** (critério de aceite) e **armadilhas**.

### Fase 0 — Repositório, ambiente e contrato

**Objetivo:** base organizada antes de qualquer código.

**Conceitos:** versionamento com Git, `.gitignore`, variáveis de ambiente,
"contrato primeiro" (*contract-first*), registro de decisões (ADR).

**Passos:**
1. Criar o repositório com a estrutura da seção 5 e o `README.md` inicial.
2. `.gitignore` cobrindo `.env`, `segredos.h`, `venv/`, `__pycache__/`, dados do Docker.
3. `.env.example` com: `MQTT_HOST`, `MQTT_PORT=8883`, `MQTT_USER`, `MQTT_PASS`,
   `INFLUX_URL`, `INFLUX_TOKEN`, `INFLUX_ORG`, `INFLUX_BUCKET`, `GRAFANA_ADMIN_PASS`.
4. `docs/CONTRATO_MQTT.md` com a seção 6 deste plano.
5. `docs/DECISOES.md` com as decisões da seção 2.

**Pronto quando:** `git status` limpo, nenhum segredo no histórico, contrato escrito.

**Armadilha:** commitar o `.env` uma vez já expõe a senha no histórico, mesmo
apagando depois.

---

### Fase 1 — Broker MQTT no EMQX Cloud (sem código)

**Objetivo:** broker privado funcionando e testado à mão.

**Conceitos:** publicação/assinatura, broker, tópicos e curingas (`+`, `#`), QoS,
mensagens retidas, *last will*, TLS e certificado de CA, autenticação, ACL.

**Passos (você executa, o Claude Code guia):**
1. Criar o deployment Serverless no EMQX Cloud. Anotar o endereço e a porta 8883.
2. Baixar o **certificado CA** no console e salvar em `servidor/certs/emqx-ca.crt`
   (é público; pode ir ao Git).
3. Criar os usuários `estufa1`, `estufa2`, `servidor` (senhas fortes, no `.env`).
4. Criar as regras de ACL da seção 6, **começando pela regra Deny `#`** em All Users.
5. No MQTTX, conectar com TLS como `servidor`, assinar `estufa/#`.
6. Conectar como `estufa1` e publicar em `estufa/1/telemetria` → deve chegar.
7. **Teste negativo:** como `estufa1`, publicar em `estufa/2/telemetria` e em
   `estufa/1/canteiro/1/valvula` → **não** deve chegar ao `servidor`.
8. Testar retido: publicar `estufa/1/config` retido; desconectar e reconectar
   um assinante → a mensagem chega na hora.
9. Testar LWT: configurar *will* no MQTTX, derrubar a conexão (fechar o app à
   força) e ver o `offline` aparecer.

**Decisões e porquês:** por que broker gerenciado (sem servidor para manter, TLS
pronto, cota gratuita suficiente); por que testar à mão antes de programar (isola
problemas: se algo falhar depois, sabemos que o broker funciona).

**Pronto quando:** pub/sub, retido, LWT e **negações da ACL** comprovados com
prints em `docs/evidencias/fase1/`.

**Armadilha:** esquecer a regra Deny e achar que a ACL funciona porque "tudo chega".

---

### Fase 2 — Teste de risco: ESP32 no Wokwi falando MQTT com TLS

**Objetivo:** provar o ponto mais arriscado antes de construir em cima dele.
O relatório já dizia: "o suporte a MQTT sobre TLS será validado no início".

**Conceitos:** *spike* (experimento descartável para reduzir risco), Wi-Fi no
ESP32, NTP, `WiFiClientSecure` e validação de certificado, cliente MQTT.

**Passos:**
1. Projeto novo no Wokwi com um ESP32 só.
2. Sketch mínimo: conectar ao `Wokwi-GUEST`, sincronizar NTP, carregar a CA
   (`setCACert`), conectar ao broker com `estufa1`, publicar `"ola"` em
   `estufa/1/telemetria` a cada 5 s.
3. Ver as mensagens no MQTTX.
4. Abrir **duas abas** do Wokwi ao mesmo tempo (estufa1 e estufa2) e confirmar que
   ambas publicam. Isso valida a ideia de "uma simulação por estufa".

**Pronto quando:** mensagens das duas simulações chegando pelo TLS.

**Se falhar:** ver a seção 10 (planos B). Não seguir para a Fase 3 sem resolver.

**Armadilha:** desligar a verificação do certificado (`setInsecure`) "só para
testar" — funciona, mas aceita qualquer servidor falso. Se usado no diagnóstico,
registrar e remover.

---

### Fase 3 — Firmware do nó da estufa

Feita em sub-etapas, cada uma testada no Wokwi antes da próxima.

**Circuito no Wokwi (`diagram.json`):**

| Componente | Pino do ESP32 | Por que esse pino |
|---|---|---|
| Potenciômetro canteiro 1 | GPIO 34 | ADC1 (ADC2 não funciona com Wi-Fi); só entrada |
| Potenciômetro canteiro 2 | GPIO 35 | ADC1 |
| Potenciômetro canteiro 3 | GPIO 32 | ADC1 |
| DHT22 (dados) | GPIO 4 | pino digital comum |
| Relé canteiro 1 | GPIO 25 | não é pino de *boot* (não pulsa ao ligar) |
| Relé canteiro 2 | GPIO 26 | idem |
| Relé canteiro 3 | GPIO 27 | idem |
| LED (válvula) de cada relé | contato NO do relé | LED aceso = válvula aberta |
| Botão de reinício | GPIO 13 | aciona `ESP.restart()` |

Evitar nos relés os pinos 0, 2, 5, 12 e 15, que mudam de estado durante o boot.
No Wokwi o módulo relé é ativo em nível alto; muitos módulos reais são ativos em
nível baixo — por isso a polaridade fica em `config.h` (`RELE_ATIVO_EM`).

**3a. Estrutura e laço não bloqueante**
- **Conceito central:** o `loop()` nunca pode ficar parado esperando (`delay`
  longo), senão o temporizador que fecha a válvula atrasa. Tudo é feito com
  `millis()` e pequenas máquinas de estado.
- **Primeira linha do `setup()`:** todos os relés desligados (falha segura no boot).
- **Watchdog:** se o laço travar, o ESP32 reinicia — e reiniciar fecha as válvulas.

**3b. Leitura dos sensores**
- Média de 10 leituras por medição (reduz ruído do ADC).
- Conversão `raw → θ` por calibração linear entre `raw_seco` e `raw_molhado`
  (vêm da config), limitada a uma faixa física. No sensor capacitivo real a
  relação é invertida (mais água → menor tensão); a calibração cobre os dois casos.
- DHT22: temperatura e umidade do ar; tratar leitura inválida (`NaN`).

**3c. Conexão e reconexão**
- Wi-Fi → NTP → MQTT/TLS com *last will* `estufa/{e}/status = offline` (retido).
- Ao conectar: publicar `online` (retido) e assinar comandos, config e `servidor/status`.
- Reconexão com espera crescente (*backoff*), sem bloquear o laço por muito tempo.

**3d. Configuração**
- Receber `estufa/{e}/config`, validar, aplicar se `versao` for maior e gravar na
  memória não volátil (`Preferences`). No boot, carregar a última config salva.
- Buffer MQTT grande o suficiente para a config (ex.: 1024 bytes).

**3e. Publicações periódicas e demanda**
- Telemetria e umidade a cada `intervalo_leitura_s` (mais rápido logo após irrigar).
- Demanda com histerese, reenvio limitado e período de espera (decisão 2.8).

**3f. Comando de válvula**
- Validar JSON e campos; rejeitar `duracao_s` acima de `duracao_max_s` (status
  `rejeitado`).
- Descartar `id_cmd` repetido (guardar os últimos 10).
- Abrir, publicar `aberta`; fechar por tempo, publicar `fechada` com `aberta_s`.

**3g. Modo de contingência**
- Entrar se: sem broker por `offline_para_contingencia_s` **ou** `servidor/status`
  = `offline` pelo mesmo tempo.
- Irrigar sozinho, **em sequência**, os canteiros abaixo de `θ_emerg`.
- Ao voltar ao normal, publicar os status com `origem: "contingencia"`.

**3h. Botão de reinício** → `ESP.restart()`, para demonstrar o boot com tudo fechado.

**Pronto quando:** no Wokwi, mexendo nos potenciômetros, as mensagens corretas
aparecem no MQTTX; um comando enviado pelo MQTTX abre o LED pelo tempo certo;
duplicata e duração excessiva são rejeitadas; desligar o "servidor" no MQTTX
(publicar `servidor/status = offline`) leva à contingência.

**Armadilhas:** `String` em excesso fragmenta a memória (preferir `char[]` e
`ArduinoJson`); esquecer o `client.loop()` frequente; publicar dentro do callback
de mensagem sem cuidado.

---

### Fase 4 — Infraestrutura do servidor (Docker)

**Objetivo:** InfluxDB e Grafana rodando com um comando.

**Conceitos:** contêineres, imagens, volumes (persistência), redes do Docker,
variáveis de ambiente, provisionamento declarativo.

**Passos:**
1. `docker-compose.yml` com `influxdb:2` (configuração inicial por variáveis
   `DOCKER_INFLUXDB_INIT_*`: usuário, org `floricultura`, bucket `irrigacao`,
   retenção de 30 dias, token) e `grafana/grafana-oss`.
2. Volumes nomeados para não perder dados ao recriar contêineres.
3. Provisionar a fonte de dados InfluxDB (Flux) no Grafana por arquivo YAML.

**Pronto quando:** `docker compose up -d` sobe tudo; você entra no InfluxDB
(porta 8086) e no Grafana (porta 3000); o Grafana já enxerga o InfluxDB.

**Por quê Docker:** o mesmo ambiente em qualquer computador; sobe e derruba tudo
com um comando; isso também vale como argumento na apresentação.

---

### Fase 5 — Serviço Python: base e ingestão

**Objetivo:** receber tudo o que os nós publicam e gravar no InfluxDB.

**Conceitos:** cliente MQTT em Python (`paho-mqtt` 2.x, com
`CallbackAPIVersion.VERSION2`), callbacks e *threads*, modelo de dados de séries
temporais (*measurement*, *tags*, *fields*, *timestamp*), validação de entrada,
*logging* estruturado.

**Passos:**
1. `configuracao.py`: carregar e validar o YAML (falhar cedo com mensagem clara).
2. `limiares.py` (puro): `theta_liga(p, cc, pm)` e `theta_emerg(...)` + testes.
3. `mqtt_cliente.py`: TLS com a CA, usuário `servidor`, LWT `servidor/status`,
   publicar `online` ao conectar, assinar `estufa/#`.
4. Publicar a config **retida** de cada estufa ao iniciar (com `versao`).
5. `ingestao.py` + `banco.py`: cada tópico vira um *measurement*:

| Measurement | Tags | Fields |
|---|---|---|
| `umidade` | estufa, canteiro | theta, raw, seq |
| `ar` | estufa | temp_c, umid_ar |
| `demanda` | estufa, canteiro | theta, deficit |
| `valvula` | estufa, canteiro, origem, estado | aberta_s, id_cmd |
| `status_no` | estufa | online (0/1) |
| `alerta` | estufa, canteiro, tipo | mensagem |
| `janela` | — | grupos, canteiros, duracao_s |

6. `tools/simulador_no.py`: ESP32 falso com os mesmos tópicos (umidade que cai
   com o tempo e sobe ao receber comando).

**Por que *tags* × *fields*:** *tags* são indexadas e servem para filtrar e agrupar
(estufa, canteiro); *fields* são os valores medidos. Colocar valores numéricos em
*tags* explode a cardinalidade e deixa o banco lento.

**Pronto quando:** com o simulador e com o Wokwi, os dados aparecem no Data
Explorer do InfluxDB; `pytest` passa.

---

### Fase 6 — Escalonador

**Objetivo:** transformar demandas em comandos coordenados, protegendo a bomba.

**Conceitos:** separar núcleo puro de efeitos (rede/banco), agendamento com
`APScheduler`, algoritmo guloso *first-fit*, regressão linear para a taxa de
secagem, idempotência.

**Núcleo puro (`escalonador.py`), com testes:**
1. `candidatos(demandas, previsoes, agora)`: canteiros com demanda ativa +
   canteiros que, pela taxa de secagem, cruzariam `θ_liga` antes da próxima janela.
2. `taxa_secagem(serie)`: inclinação (θ por minuto) dos últimos N pontos sem
   irrigação, por mínimos quadrados (`numpy.polyfit` ou `pandas`).
3. `ordenar_por_urgencia(candidatos)`: maior déficit primeiro.
4. `formar_grupos(canteiros, capacidade_lh)`: percorre por urgência e coloca cada
   canteiro no primeiro grupo em que a soma das vazões caiba (*first-fit*).
   Teste obrigatório: o exemplo do relatório — capacidade 3.000; vazões 1.200,
   1.000, 900, 800 → grupo 1 = {1.200, 1.000, 800}, grupo 2 = {900}.
5. `planejar_sequencia(grupos, sobreposicao_s)`: instante de início de cada grupo
   (grupo seguinte começa `sobreposicao_s` antes do fim do anterior; duração do
   grupo = maior tempo de irrigação entre seus canteiros).

**Parte com efeitos:** a cada janela (`APScheduler`, só dentro do horário em modo
`real`), montar o plano, enviar os comandos com `id_cmd` único, registrar a janela
no InfluxDB e agendar a verificação de cada canteiro.

**Decisões e porquês:** por que guloso e não ótimo (poucos canteiros, previsível,
explicável na apresentação); por que a duração do grupo é a maior (todas as
válvulas do grupo abrem juntas); por que o servidor não comanda a bomba (o
pressurizador reage sozinho à demanda contínua).

**Pronto quando:** com o simulador de 2 estufas, uma janela gera grupos corretos,
os LEDs/válvulas abrem na sequência com sobreposição e o InfluxDB registra uma
janela = uma partida da bomba.

---

### Fase 7 — Análise e alertas

**Objetivo:** usar o histórico para detectar problemas.

**Funções puras (`analise.py`) com testes:**

| Verificação | Regra (valores configuráveis) | Alerta |
|---|---|---|
| Irrigação sem efeito | θ após `verificacao_apos_s` subiu menos que 0,02 | emissor entupido, válvula ou sensor |
| Sensor travado | desvio-padrão das últimas N leituras ≈ 0 por muito tempo | sensor com defeito |
| Fora da faixa física | `raw` colado em 0 ou 4095, ou θ fora de [0; 0,6] | fio solto / sensor fora do solo |
| Condições do ar | temperatura > 35 °C ou umidade < 30 % | ventilar a estufa |
| Nó offline | `estufa/{e}/status = offline` | estufa fora do ar |

Indicadores: irrigações por canteiro/dia, consumo estimado
(`aberta_s × vazao_lh / 3600`), partidas da bomba por dia (= janelas executadas).

**Pronto quando:** cada alerta é provocado de propósito (com o simulador ou no
Wokwi) e aparece gravado no measurement `alerta`.

---

### Fase 8 — Visualização no Grafana

**Objetivo:** painéis úteis para o gestor e alertas que chegam a ele.

**Painéis (provisionados por JSON, versionados no Git):**
1. Umidade de cada canteiro com linhas de `θ_liga` e `θ_emerg`.
2. Temperatura e umidade do ar por estufa.
3. Linha do tempo das válvulas (state timeline).
4. Consumo estimado de água por canteiro e por dia.
5. Janelas executadas (= partidas da bomba) por dia.
6. Tabela de alertas recentes e estado online/offline das estufas.

**Alertas:** regra no Grafana sobre o measurement `alerta` com contato por
e-mail ou Telegram (opcional).

**Por que provisionar por arquivo:** o painel vira código — versionado, revisável
e recriado igual em qualquer máquina.

**Pronto quando:** abrir o Grafana mostra o painel pronto, sem configurar nada à mão.

---

### Fase 9 — Testes de ponta a ponta e evidências

Executar o roteiro da seção 9, salvando prints, logs e consultas em
`docs/evidencias/`. Essas evidências alimentam a **análise da prova de conceito**
pedida no Grau B.

### Fase 10 — Documentação final

- `README.md`: como subir tudo do zero.
- Atualizar `docs/DECISOES.md`.
- Métricas para o relatório do Grau B (seção 9.2).

---

## 9. Roteiro de testes e demonstração

### 9.1 Cenários

| # | Cenário | Como provocar | Resultado esperado |
|---|---|---|---|
| 1 | Irrigação normal | baixar o potenciômetro de um canteiro abaixo de θ_liga | demanda → janela → LED aceso pelo tempo do perfil → status `fechada` |
| 2 | Agrupamento | baixar 4+ canteiros cuja soma de vazões passe de 3.000 L/h | 2 grupos em sequência, com sobreposição; 1 janela = 1 partida |
| 3 | Antecipação | canteiro um pouco acima do limiar, secando rápido | incluído na janela sem ter enviado demanda |
| 4 | Verificação | irrigar e **não** subir o potenciômetro | alerta "irrigação sem efeito" |
| 5 | Queda do servidor | parar o contêiner do servidor | `servidor/status = offline` → nó em contingência após o tempo configurado |
| 6 | Queda do nó | parar a simulação no Wokwi | `estufa/{e}/status = offline` → alerta no Grafana |
| 7 | Reinício | apertar o botão durante uma irrigação | após o boot, todos os LEDs apagados |
| 8 | Comando duplicado | reenviar o mesmo `id_cmd` pelo MQTTX | ignorado |
| 9 | Duração excessiva | `duracao_s` acima do máximo | status `rejeitado` |
| 10 | ACL | `estufa1` tenta publicar comando de válvula | negado pelo broker |

### 9.2 Métricas para a análise do Grau B

- **Latência** comando → status `aberta` (diferença de horários no InfluxDB).
- **Partidas da bomba:** janelas executadas × número de irrigações (quantas
  partidas haveria se cada canteiro acionasse a bomba sozinho).
- **Tráfego:** mensagens por hora por estufa e estimativa mensal frente à cota
  gratuita do EMQX (1 GB de tráfego, 1 milhão de minutos de sessão).
- **Confiabilidade:** cenários 4 a 10 com resultado esperado / obtido.

---

## 10. Riscos e planos B

| Risco | Sinal | Plano B |
|---|---|---|
| TLS não funciona no Wokwi | Fase 2 falha na conexão | Verificar hora (NTP) e CA; testar outro broker com TLS; em último caso, demonstrar o nó sem TLS num broker de teste **só na demonstração**, documentando a limitação |
| Duas simulações simultâneas não rodam | uma aba para quando outra abre | Uma estufa no Wokwi + a outra pelo `simulador_no.py` |
| Cota do EMQX | aviso no console | No modo demo, leitura a cada 10–30 s; não deixar simulações abertas sem necessidade |
| Biblioteca muda de API | erro de compilação | Consultar a documentação da versão instalada; fixar versão em `libraries.txt` |
| Credenciais públicas no Wokwi | projeto público | ACL mínima por nó; trocar senhas após a apresentação |
| Tempo curto até a entrega | fases atrasando | Prioridade: Fases 1–6 + painel básico. Antecipação, alertas de ar e Telegram são os primeiros a cortar |

---

## 11. Cronograma

Entrega e apresentação: **23/11/2026**. Replanejado em 15/11 com uma
**versão reduzida** para a apresentação e lista de extras: ver **D29** em
`docs/DECISOES.md` (substitui o calendário da D24).

| Período | Fases | Marco |
|---|---|---|
| 7 a 14/11 | 0, 1, 2 | ✅ Repositório e contrato; broker seguro testado; ESP32 do Wokwi publicando via TLS |
| 15 e 16/11 | 3 | Firmware da versão principal testado pelo MQTTX |
| 17/11 | 4, 5 | InfluxDB e Grafana no Docker; serviço Python gravando os dados |
| 18 e 19/11 | 6 | Escalonador de ponta a ponta (agrupamento e sequência) |
| 20/11 | 8 | 3 painéis no Grafana |
| 21/11 | 9 | Roteiro de testes e evidências |
| 22/11 | 10 | README, ensaio da apresentação e folga |

A Fase 7 (análise e alertas) e os demais itens ficam na lista de extras da
D29. Fora do escopo: rega noturna de emergência (D13).

---

## 12. Glossário

- **ACL:** lista de regras que define quem pode publicar/assinar cada tópico.
- **ADC:** conversor analógico-digital; transforma tensão em número (0–4095 no ESP32).
- **Backoff:** esperar cada vez mais entre tentativas de reconexão.
- **Broker:** servidor MQTT que recebe e distribui mensagens.
- **Contingência:** modo em que o nó decide sozinho por estar sem servidor.
- **First-fit:** algoritmo guloso que coloca cada item no primeiro grupo em que cabe.
- **Idempotência:** executar a mesma mensagem duas vezes tem o mesmo efeito que uma.
- **LWT (*last will*):** mensagem que o broker publica quando um cliente cai.
- **Mensagem retida:** última mensagem de um tópico, entregue a quem assina depois.
- **NF:** válvula normalmente fechada (fecha sem energia).
- **QoS:** nível de garantia de entrega no MQTT (0: no máximo uma vez; 1: ao menos uma vez).
- **θ (theta):** umidade volumétrica do substrato, em m³/m³.
- **TLS:** protocolo que cifra e autentica a conexão.
