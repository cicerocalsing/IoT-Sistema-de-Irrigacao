# Contrato MQTT — Irrigação automática de estufas

> Interface entre o firmware (nós ESP32) e o servidor (serviço Python).
> **Os dois lados obedecem a este documento.** Qualquer mudança aqui é feita
> antes no documento e registrada em `docs/DECISOES.md`.

Versão do contrato: **1** (Fase 0)

## 1. Regras gerais

- Protocolo: MQTT 3.1.1 sobre TLS, porta 8883 (EMQX Cloud Serverless).
- Codificação: JSON em UTF-8, exceto os tópicos `status`, que levam texto puro
  (`online` / `offline`).
- Identificadores: estufa `e` = 1, 2, …; canteiro `c` = 1, 2, 3.
- Unidades:
  - umidade do substrato `theta`: fração volumétrica (m³/m³), de 0 a 1 — **não**
    porcentagem;
  - leitura bruta do ADC `raw`: inteiro de 0 a 4095;
  - temperatura `temp_c`: °C; umidade do ar `umid_ar`: % (0 a 100);
  - todos os tempos: segundos, inteiros, com sufixo `_s` no nome.
- Horário: o **servidor** carimba cada mensagem com o horário de chegada. O nó
  não envia data e hora.
  - Exceção: eventos que aconteceram sem conexão (contingência) levam `ha_s`,
    a idade do evento em segundos, medida pelo nó com `millis()`. O servidor
    grava o ponto em `chegada − ha_s`.
- Contador `seq`: inteiro único por nó, incrementado a cada publicação de
  dados (telemetria, umidade, demanda, valvula/status). Serve para detectar
  mensagens perdidas.
  - O contador volta a 0 quando o nó reinicia. O servidor reconhece o
    reinício quando `seq` **e** `uptime_s` diminuem juntos, e não conta isso
    como perda.
- Mensagens retidas: só nos tópicos marcados como "retido" na tabela da seção 2.
  O servidor **descarta** mensagens com a flag de retenção nos tópicos de dados
  (`telemetria`, `umidade`, `demanda`, `valvula/status`). Isso porque a ACL do
  EMQX Serverless não controla a retenção, e uma demanda retida falsa seria
  reentregue a cada reconexão.

## 2. Tópicos

Prefixo dos tópicos de estufa: `estufa/{e}/`.

| Tópico | Direção | QoS | Retido | Formato |
|---|---|---|---|---|
| `estufa/{e}/telemetria` | nó → servidor | 0 | não | JSON (4.1) |
| `estufa/{e}/canteiro/{c}/umidade` | nó → servidor | 0 | não | JSON (4.2) |
| `estufa/{e}/canteiro/{c}/demanda` | nó → servidor | 1 | não | JSON (4.3) |
| `estufa/{e}/canteiro/{c}/valvula` | servidor → nó | 1 | **nunca** | JSON (4.4) |
| `estufa/{e}/canteiro/{c}/valvula/status` | nó → servidor | 1 | não | JSON (4.5) |
| `estufa/{e}/config` | servidor → nó | 1 | **sim** | JSON (4.6) |
| `estufa/{e}/status` | nó (LWT) → todos | 1 | sim | texto: `online` / `offline` |
| `servidor/status` | servidor (LWT) → nós | 1 | sim | texto: `online` / `offline` |

Por que cada escolha:

- **QoS 0 nas leituras:** uma leitura perdida é substituída pela próxima.
- **QoS 1 em demanda, comando e status:** precisam chegar. Como QoS 1 pode
  entregar **duas vezes**, o nó descarta comandos com `id_cmd` repetido
  (idempotência).
- **Comando nunca retido:** um "abrir" retido seria reexecutado a cada
  reconexão do nó.
- **Config retida:** o nó recebe os parâmetros vigentes assim que conecta.
- **`status` com LWT:**
  - Ao conectar, cada cliente registra no broker a mensagem `offline` (retida)
    e logo depois publica `online` (retido). Se a conexão cair sem aviso, o
    broker publica o `offline`.
  - No desligamento normal, o servidor publica `offline` **antes** de
    desconectar. Uma desconexão educada não dispara o LWT.

## 3. ACL no EMQX (lista branca)

| Usuário | Publica em | Assina |
|---|---|---|
| `estufa1` | `estufa/1/telemetria`, `estufa/1/canteiro/+/umidade`, `estufa/1/canteiro/+/demanda`, `estufa/1/canteiro/+/valvula/status`, `estufa/1/status` | `estufa/1/canteiro/+/valvula`, `estufa/1/config`, `servidor/status` |
| `estufa2` | idem, com `2` | idem, com `2` |
| `servidor` | `estufa/+/canteiro/+/valvula`, `estufa/+/config`, `servidor/status` | `estufa/#` |
| *All Users* | — | **Deny `#` (Publish & Subscribe)** — última regra; transforma a ACL em lista branca |

- O EMQX avalia primeiro as regras por usuário e depois as de *All Users*.
  Vale a primeira que casar.
- O curinga `+` vale para **um** nível só: `estufa/1/canteiro/+/valvula`
  **não** casa com `estufa/1/canteiro/2/valvula/status`. Por isso o nó assina
  os comandos sem receber as próprias confirmações.
- Limite do Serverless: 10 assinaturas por cliente. O nó usa 3 e o servidor, 1.

## 4. Mensagens

### 4.1 `estufa/{e}/telemetria` (nó → servidor)

Publicada a cada `intervalo_leitura_s`.

```json
{"seq": 812, "temp_c": 27.4, "umid_ar": 61.0, "modo": "normal",
 "uptime_s": 4021, "versao_config": 3}
```

| Campo | Tipo | Descrição |
|---|---|---|
| `seq` | int | contador global do nó |
| `temp_c` | float ou `null` | `null` se o DHT22 falhar (leitura `NaN`) |
| `umid_ar` | float ou `null` | idem |
| `modo` | texto | `normal` ou `contingencia` |
| `uptime_s` | int | segundos desde o último boot |
| `versao_config` | int | versão da config em uso (0 = padrão do firmware) |

### 4.2 `estufa/{e}/canteiro/{c}/umidade` (nó → servidor)

Publicada a cada `intervalo_leitura_s`, ou a cada `intervalo_pos_irrigacao_s`
durante `duracao_pos_irrigacao_s` depois que a válvula fecha.

```json
{"seq": 813, "theta": 0.274, "raw": 2310}
```

| Campo | Tipo | Descrição |
|---|---|---|
| `theta` | float | umidade calibrada (seção 5), com 3 casas decimais |
| `raw` | int | média de 10 leituras do ADC (0–4095) |

### 4.3 `estufa/{e}/canteiro/{c}/demanda` (nó → servidor)

Publicada quando `theta` **cruza** para baixo de `theta_liga`. Enquanto
continuar abaixo, é reenviada no máximo a cada `reenvio_demanda_s`. Não é
publicada durante `espera_pos_irrigacao_s` depois de uma irrigação, nem em
modo de contingência.

```json
{"seq": 814, "theta": 0.251, "theta_liga": 0.260, "deficit": 0.009}
```

| Campo | Tipo | Descrição |
|---|---|---|
| `theta` | float | umidade atual |
| `theta_liga` | float | limiar em uso no nó |
| `deficit` | float | `theta_liga − theta` (sempre ≥ 0) |

### 4.4 `estufa/{e}/canteiro/{c}/valvula` (servidor → nó)

**Nunca retido.**

```json
{"id_cmd": "j0042-e1c2", "acao": "abrir", "duracao_s": 20}
```

| Campo | Tipo | Descrição |
|---|---|---|
| `id_cmd` | texto (até 32 caracteres) | único por comando. Formato do servidor: `j{janela}-e{e}c{c}` |
| `acao` | texto | só `abrir` existe. Quem fecha é o próprio nó, ao fim de `duracao_s` |
| `duracao_s` | int | de 1 até `duracao_max_s` |

Regras do nó, nesta ordem:

1. JSON inválido ou campo ausente → status `rejeitado`, motivo
   `mensagem_invalida`.
2. `id_cmd` entre os últimos 10 recebidos → **ignorado em silêncio**: o
   primeiro já gerou as confirmações.
3. `duracao_s` < 1 ou > `duracao_max_s` → `rejeitado`, motivo
   `duracao_invalida`.
4. Válvula já aberta (por comando ou por contingência) → `rejeitado`, motivo
   `valvula_ocupada`.
5. Caso contrário: abre, publica `aberta`, fecha ao fim de `duracao_s` e
   publica `fechada`.

### 4.5 `estufa/{e}/canteiro/{c}/valvula/status` (nó → servidor)

```json
{"seq": 815, "id_cmd": "j0042-e1c2", "estado": "aberta", "origem": "comando"}
{"seq": 816, "id_cmd": "j0042-e1c2", "estado": "fechada", "origem": "comando", "aberta_s": 20}
{"seq": 817, "id_cmd": "j0043-e1c2", "estado": "rejeitado", "origem": "comando", "motivo": "duracao_invalida"}
{"seq": 830, "id_cmd": "ct-5120-c3", "estado": "fechada", "origem": "contingencia", "aberta_s": 30, "ha_s": 412}
```

| Campo | Tipo | Quando aparece | Descrição |
|---|---|---|---|
| `seq` | int | sempre | contador global do nó |
| `id_cmd` | texto | sempre | o do comando; na contingência o nó gera `ct-{uptime_s}-c{c}` |
| `estado` | texto | sempre | `aberta`, `fechada` ou `rejeitado` |
| `origem` | texto | sempre | `comando` ou `contingencia` |
| `aberta_s` | int | `fechada` | tempo que a válvula ficou realmente aberta |
| `motivo` | texto | `rejeitado` | `mensagem_invalida`, `duracao_invalida` ou `valvula_ocupada` |
| `ha_s` | int | evento ocorrido sem conexão | idade do evento em segundos. O servidor grava em `chegada − ha_s` |

### 4.6 `estufa/{e}/config` (servidor → nó)

**Retida.** O servidor publica ao iniciar e sempre que o `estufas.yaml` mudar.

```json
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
     "raw_seco": 0, "raw_molhado": 4095, "theta_seco": 0.05, "theta_molhado": 0.50},
    {"c": 2, "perfil": "media", "theta_liga": 0.260, "theta_emerg": 0.210, "tempo_irrigacao_s": 25,
     "raw_seco": 0, "raw_molhado": 4095, "theta_seco": 0.05, "theta_molhado": 0.50},
    {"c": 3, "perfil": "baixa", "theta_liga": 0.204, "theta_emerg": 0.154, "tempo_irrigacao_s": 30,
     "raw_seco": 0, "raw_molhado": 4095, "theta_seco": 0.05, "theta_molhado": 0.50}
  ]
}
```

Regras do nó:

- `versao`: inteiro crescente. O servidor usa o horário Unix (segundos) da
  sua subida, então cada reinício do servidor publica uma versão maior (D35).
- Só aplica se `versao` for **maior** que a versão em uso. Depois de aplicar,
  grava na memória não volátil (`Preferences`).
- Config inválida (JSON quebrado, campo ausente, canteiro faltando) é
  **ignorada**, e o nó mantém a anterior.
- Sem nenhuma config recebida, o nó usa os valores padrão de `config.h`
  (`versao_config` = 0).
- Tamanho aproximado: 700 bytes. O buffer MQTT do nó deve ter pelo menos
  1024 bytes.

## 5. Calibração `raw → theta`

Reta entre dois pontos de calibração, limitada entre 0 e 1:

```
theta = theta_seco + (raw − raw_seco) × (theta_molhado − theta_seco) / (raw_molhado − raw_seco)
theta = max(0, min(1, theta))
```

- No Wokwi: potenciômetro no mínimo → θ = 0,05; no máximo → θ = 0,50. Os
  limiares (0,15 a 0,32) ficam no meio do curso.
- Sensor capacitivo real: mais água → **menor** tensão. Basta usar
  `raw_seco > raw_molhado`, e a mesma fórmula funciona.
- `raw` encostado em 0 ou 4095 é tratado pela análise como "fora da faixa
  física" (fio solto ou sensor fora do substrato).