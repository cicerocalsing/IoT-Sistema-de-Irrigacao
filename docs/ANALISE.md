# Análise da prova de conceito — Irrigação automática de estufas com IoT

Grau B da disciplina de Internet das Coisas (Unisinos). Implementação e análise
da prova de conceito especificada no Grau A
([relatório](Trabalho_IoT%20-%20Grau_A.pdf)).

> **Como ler este documento:** cada afirmação aponta para uma prova:
> uma evidência em [`docs/evidencias/`](evidencias/), uma decisão em
> [`DECISOES.md`](DECISOES.md) (D01 a D38) ou um teste automatizado.

---

## 1. Objetivo e escopo

O Grau A especificou um sistema para uma floricultura com estufas: sensores de
umidade do substrato em cada canteiro, limiares calculados pelo método FAO-56,
irrigação **agrupada em janelas** para proteger a bomba e um modo de
**contingência** para quando a comunicação falha.

O objetivo do Grau B foi **construir esse sistema de ponta a ponta** e verificar,
com testes e medições, se o desenho funciona e onde ele falha.

O escopo seguiu a **versão reduzida** definida em 15/11 (D29), por causa do
prazo:

| Na prova de conceito | Ficou como trabalho futuro (D29) |
|---|---|
| Leituras de umidade e do ar; demanda com histerese | Alerta de irrigação sem efeito (cenário 4) |
| Limiares FAO-56 calculados no servidor e enviados aos nós | Antecipação pela taxa de secagem (cenário 3) |
| Comando de válvula com duração e salvaguardas | Alertas por e-mail ou Telegram |
| Contingência no nó (sem broker **ou** sem servidor) | Demais alertas (sensor travado, salto, ar) |
| Escalonador: grupos *first-fit* e sequência com sobreposição | Fila de eventos com `ha_s`, detecção de reinício |
| Ingestão no InfluxDB e painel do Grafana | Simulador de nó em Python |
| Cenários de teste 1, 2 e 5 a 10 | |

---

## 2. O que foi implementado

```
 Wokwi (navegador)                  Nuvem                     Computador (Docker Compose)
┌──────────────────────┐                                ┌───────────────────────────────┐
│ ESP32 estufa 1       │    MQTT 3.1.1 / TLS            │ servidor (Python 3.12)        │
│  3 potenciômetros    │◀──────────────▶┌──────────┐   │  ingestão · escalonador       │
│  3 relés + LEDs      │   porta 8883    │ EMQX     │◀─▶│  limiares FAO-56 · config     │
│  DHT22 · botão       │                 │ Cloud    │   │ InfluxDB 2.7 (séries)         │
├──────────────────────┤                 │Serverless│   │ Grafana 12 (painel como código)│
│ ESP32 estufa 2       │◀──────────────▶└──────────┘   └───────────────────────────────┘
└──────────────────────┘
```

| Camada | Implementação | Onde |
|---|---|---|
| **Nó** | ESP32 (Arduino core) no Wokwi, um por estufa, 3 canteiros cada. Bibliotecas: MQTT (Joël Gähwiler) 2.5.3, ArduinoJson 7.4.3, DHT (Adafruit) 1.4.7. Laço não bloqueante, relés desligados na 1ª linha do `setup()`, salvaguardas de comando, contingência e botão de reinício | `firmware/estufa/` |
| **Comunicação** | EMQX Cloud Serverless, TLS obrigatório com a CA verificada, um usuário por cliente, ACL em lista branca (regra `Deny #` + permissões mínimas), LWT no nó **e** no servidor | `docs/CONTRATO_MQTT.md`, D01–D04, D26 |
| **Servidor** | Python 3.12 com paho-mqtt 2.2, influxdb-client 1.50, APScheduler 3.11. Ingestão, cálculo dos limiares, config retida por estufa, escalonador de janelas | `servidor/app/` |
| **Dados** | InfluxDB 2.7: 7 measurements (`umidade`, `demanda`, `valvula`, `telemetria`, `status_no`, `janela`, `limiar`), horário carimbado pelo servidor (D06) | D35 |
| **Visualização** | Grafana 12 com um painel provisionado por arquivo: estado das estufas, umidade com θ_liga e θ_emerg, linha do tempo das válvulas e as janelas como anotações | `grafana/`, D37 |
| **Qualidade** | 91 testes `pytest` das funções puras do servidor e 7 das métricas, incluindo testes negativos | `servidor/tests/`, `tools/test_metricas.py` |

**Uma escolha de desenho que se pagou:** toda a lógica (limiares, interpretação
das mensagens, quadro de demandas, grupos, sequência, métricas) está em **funções
puras**, sem rede nem banco. Os dois defeitos encontrados nos testes reais (seção
6) viraram, cada um, um teste automatizado que reproduz o caso antes da correção.

### 2.1 Os limiares (FAO-56)

θ_liga = θ_CC − p · (θ_CC − θ_PM), com θ_CC = 0,40 e θ_PM = 0,12 (valores do
relatório); θ_emerg = θ_liga − 0,05.

| Perfil | p | θ_liga | θ_emerg | Irrigação (demo / real) |
|---|---|---|---|---|
| alta | 0,3 | 0,316 | 0,266 | 20 s / 120 s |
| média | 0,5 | 0,260 | 0,210 | 25 s / 150 s |
| baixa | 0,7 | 0,204 | 0,154 | 30 s / 180 s |

Os valores ficam no `servidor/config/estufas.yaml`, junto com as vazões e todos os
tempos, nos modos `real` e `demo` (D05, D12). O servidor calcula os limiares e
publica a config **retida** de cada estufa. O nó a valida e só a aplica se a
versão for maior. A versão é o horário Unix da subida do servidor (D35).

### 2.2 O escalonador (proteção da bomba)

A cada janela (120 s no demo, 1 h no real), o servidor:

1. ordena as demandas por urgência (maior déficit, θ_liga − θ);
2. forma grupos *first-fit* pela vazão, até a capacidade da bomba (3.000 L/h,
   **compartilhada pelas duas estufas**);
3. põe os grupos em sequência: o seguinte abre 3 s antes de o anterior fechar,
   para a vazão nunca cair a zero;
4. envia um comando por canteiro, com o tempo do perfil e um `id_cmd` derivado do
   relógio (não se repete depois de reiniciar o servidor).

**Uma janela é uma partida da bomba.**

---

## 3. O que mudou em relação ao Grau A

| Tema | Grau A | Implementado | Por quê |
|---|---|---|---|
| Biblioteca MQTT do ESP32 | PubSubClient | arduino-mqtt (Joël Gähwiler) | O PubSubClient só publica com QoS 0; o contrato exige QoS 1 (D01) |
| Contingência | só sem broker | sem broker **ou** sem servidor (`servidor/status` com LWT) | Com o broker no ar e o servidor parado, ninguém responderia às demandas (D02) |
| ACL | usuário e senha | lista branca + um usuário por nó | O EMQX permite tudo por padrão; o Wokwi gratuito é público (D03, D04) |
| Tempos | fixos | modos `real` e `demo` no YAML | A demonstração não cabe em janelas de 1 h (D05, D12) |
| Horário | relógio do nó | carimbado pelo servidor | O ESP32 sem bateria não tem relógio confiável (D06) |
| Demanda | a cada leitura | histerese, reenvio e espera depois de irrigar | Evita dezenas de demandas iguais (D08) |
| Biblioteca do DHT22 | — | Adafruit no lugar da DHTesp | A DHTesp dava *timeout* contínuo no Wokwi (D30) |
| Keep alive | — | 60 s, com a telemetria servindo de batimento | O Wokwi em segundo plano desacelera e o broker derrubava o nó (D31) |
| Escalonador | grupos por vazão | + reserva do canteiro e cancelamento por umidade | Dois defeitos achados nos testes reais (D36) |
| Painel | painéis e alertas | painel como código, sem alertas | Alertas viraram extra pela D29 (D37) |

---

## 4. Método de avaliação

- **Ambiente:** 2 ESP32 no Wokwi (janelas lado a lado), EMQX Cloud na AWS
  us-east-1 e o servidor no Docker. Tudo no **modo demo** (leitura a cada 10 s,
  janela de 120 s). Os potenciômetros fazem o papel dos sensores de umidade.
- **Roteiro:** os 10 cenários da seção 9.1 do
  [plano](PLANO_DE_IMPLEMENTACAO.md), cada um com resultado esperado definido
  **antes** do teste.
- **Testes negativos verificados pelo outro lado:** no MQTT 3.1.1, uma
  publicação negada pela ACL some em silêncio (D26). Por isso a prova da ACL é a
  **ausência** da mensagem na assinatura `estufa/#` do servidor, durante uma
  janela em que outras mensagens chegaram, e não só o silêncio do nó.
- **Evidências:** logs do nó e do servidor, consultas Flux ao InfluxDB e prints
  do MQTTX e do Grafana, por fase, em [`docs/evidencias/`](evidencias/).
- **Métricas:** calculadas a partir do banco pelo
  [`tools/metricas.py`](../tools/metricas.py), reproduzível e com testes.

---

## 5. Resultados

### 5.1 Cenários

| # | Cenário | Resultado |
|---|---|---|
| 1 | Irrigação normal | ✅ demanda → janela → válvula aberta pelo tempo do perfil → `fechada` |
| 2 | Agrupamento | ✅ `[e1c1+e2c1+e1c2 \| e1c3]`: o exemplo do relatório (1.200 + 800 + 1.000 = 3.000; 900 no 2º grupo), com 2 estufas numa partida |
| 3 | Antecipação | ✖ não implementado (D29) |
| 4 | Irrigação sem efeito | ✖ não implementado (D29) |
| 5 | Queda do servidor | ✅ contingência após 30 s; só o canteiro abaixo de θ_emerg irrigou |
| 6 | Queda do nó | ✅ LWT `offline` e painel OFFLINE, ~109 s depois do último pacote |
| 7 | Reinício durante irrigação | ✅ relés desligados no boot; ⚠️ estado "fantasma" no servidor |
| 8 | Comando duplicado | ✅ 2 publicações, 1 abertura, nenhuma mensagem extra |
| 9 | Duração excessiva | ✅ `rejeitado` / `duracao_invalida`, gravado no banco |
| 10 | ACL entre estufas | ✅ `estufa2` não consegue comandar a estufa 1 |

**8 de 8 cenários da versão principal** com o comportamento esperado; dois com
ressalvas, discutidas na seção 6. Detalhes:
[`evidencias/fase9/RESULTADOS.md`](evidencias/fase9/RESULTADOS.md).

### 5.2 Métricas (24 e 25/11, duas estufas)

| Métrica | Valor | Leitura |
|---|---|---|
| Latência comando → válvula aberta | mediana **0,58 s**, p95 1,80 s, máx. 2,28 s (35 aberturas) | Ida e volta servidor → EMQX (EUA) → Wokwi → EMQX → servidor. Os picos coincidem com a simulação desacelerada |
| Partidas da bomba | **24 janelas para 36 irrigações** (−33%) | Sem agrupamento, seria uma partida por irrigação. No cenário 2 a economia foi de 75% (4 canteiros, 1 partida) |
| Entrega ao banco | estufa 1: **99,9%** (940/941); estufa 2: **100%** (197/197) | A única perda foi um status que falhou no instante de uma queda (seção 6) |
| Detecção de queda do nó | **~109 s** | 1,5 × keep alive (60 s) + o ciclo de verificação do broker |
| Tráfego no EMQX | **~15 MB/mês** no modo real (1% da cota gratuita); ~446 MB/mês no demo | Estimativa por mensagem, com TLS e PUBACK |
| Minutos de sessão | 129.600/mês (13% de 1 milhão) | 3 clientes conectados o mês todo |

Relatório completo: [`evidencias/fase9/06-metricas.md`](evidencias/fase9/06-metricas.md).

---

## 6. Achados não previstos

Os testes unitários passavam antes de cada um destes achados. Eles só
apareceram com o sistema real: tempos de verdade, reenvios e quedas.

1. **Irrigação dupla.** O canteiro do 2º grupo espera 22 s pela vez dele. Nesse
   intervalo, o nó reenviou a demanda (ele ainda estava seco), ela voltou ao
   quadro e a janela seguinte irrigou de novo. **Correção:** o canteiro
   escalonado fica *reservado* até o status `fechada` da sua válvula
   (D36, [fase6/01](evidencias/fase6/01-janela-dois-grupos-e-irrigacao-dupla.txt)).
2. **Irrigar um canteiro que já está úmido.** O nó avisa quando o canteiro
   **seca**, mas não quando deixa de estar seco. Uma demanda velha foi atendida
   com o canteiro em 0,500. **Correção:** o servidor cancela a demanda quando uma
   leitura mostra θ ≥ θ_liga, sem mudar o contrato
   (D36, [fase6/03](evidencias/fase6/03-demanda-cancelada-por-umidade.txt)).
3. **Dados perdidos durante as quedas.** Com o servidor parado, tudo o que o nó
   publica se perde (sessão limpa), inclusive a irrigação de contingência
   (D35). Com o nó sem broker, os status de válvula também se perdem: uma
   irrigação aconteceu e o banco não sabe
   ([fase9/05](evidencias/fase9/05-negativos-mqttx.txt)).
4. **Reinício.** O nó desliga os relés no boot (falha segura), mas não publica
   `fechada`: o servidor e o painel continuam vendo a válvula aberta, e a reserva
   do item 1 atrasou a próxima irrigação desse canteiro em ~3,5 min. E a
   detecção de reinício planejada (D17: `seq` **e** `uptime_s` caem juntos)
   falharia no Wokwi, onde o `ESP.restart()` não zera o `millis()`
   ([fase9/04](evidencias/fase9/04-cenario7-reinicio-durante-irrigacao.txt)).
5. **O ambiente de simulação interfere.** O navegador desacelera a aba do Wokwi
   em segundo plano, e o broker derruba o nó, que conta o keep alive em tempo
   simulado. Quedas com `lastError=0` e LWT publicado indicam a simulação lenta,
   não falha de rede (D31). A demonstração exige as janelas lado a lado.

Também vale registrar o que **funcionou como desenhado**, sem nenhum ajuste:
o LWT do nó e do servidor, a ACL, a contingência, o descarte de comandos
repetidos e de duração excessiva, e a segunda estufa, que entrou **sem nenhuma
linha de código nova**, só configuração (D38).

---

## 7. Limitações

- **Sensores simulados.** Potenciômetros no lugar dos sensores. Não há física da
  água: no Wokwi um canteiro irrigado não "molha", e o ciclo se repete. Calibração,
  ruído e deriva de sensores reais não foram avaliados.
- **Tempo da simulação.** Durações medidas pelo relógio do servidor ficam
  esticadas (20 s simulados chegaram a levar ~40 s reais); a ordem dos eventos se
  mantém (D28).
- **Sem persistência de mensagens.** Servidor com sessão limpa e nó sem fila de
  eventos: dados de períodos de queda se perdem (seção 6, item 3).
- **Estado de válvula depois de reinício** não é reconciliado (seção 6, item 4).
- **TLS sem verificação de data** no ESP32: um certificado vencido da mesma
  autoridade seria aceito. Risco baixo, por exigir um certificado legítimo da
  DigiCert para o endereço do broker (D27).
- **Credenciais públicas** nos projetos gratuitos do Wokwi: mitigadas pela ACL
  mínima por nó; as senhas são trocadas depois da apresentação (D04).
- **Detecção de queda lenta** (~2 min), um compromisso com a estabilidade da
  simulação (D31).
- **Painel ajustado ao modo demo:** os limites de cor de "Leitura há" (60 s e
  600 s) não servem ao modo real (D37).

---

## 8. Trabalhos futuros

Na ordem de prioridade da D29, mais o que os testes mostraram:

1. **Alerta de irrigação sem efeito** (cenário 4): a umidade não subiu depois de
   irrigar. No Wokwi, o ciclo repetido da seção 7 seria detectado.
2. **Reconciliação depois de reinício:** detectar pelo `seq` (uma queda grande, que
   funciona no Wokwi e no hardware), liberar as reservas e registrar
   `fechada (reinício)`.
3. **Persistência:** sessão persistente no servidor (`clean_session=False` com
   QoS 1) e fila de eventos no nó com o campo `ha_s` já previsto no contrato (D09).
4. **Antecipação pela taxa de secagem** (cenário 3): regressão linear dos últimos
   pontos para incluir na janela quem vai cruzar θ_liga antes da próxima.
5. **Alertas por e-mail** e os demais alertas da análise (sensor travado, salto,
   fora da faixa, ar).
6. **Hardware real:** sensores capacitivos, calibração por canteiro e medição da
   vazão real para estimar o consumo de água.

---

## 9. Conclusão

A prova de conceito confirma o desenho do Grau A nos pontos centrais:

- **O agrupamento protege a bomba:** o exemplo do relatório se repetiu
  exatamente, com 4 canteiros de 2 estufas numa única partida, e no período
  medido houve um terço a menos de partidas;
- **A arquitetura é segura em camadas:** TLS com CA verificada, ACL mínima por
  nó, salvaguardas no firmware e contingência local quando o servidor ou o broker
  somem;
- **O custo cabe no plano gratuito:** ~1% da cota de tráfego no modo real.

A principal lição veio dos testes reais: os dois defeitos do escalonador e as
perdas durante quedas não apareciam nos testes unitários. Eles surgiram da
**interação** entre componentes corretos isoladamente: reenvios, esperas e
reinícios. Num sistema de IoT, o comportamento sob falha e ao longo do tempo
precisa ser testado com o sistema inteiro, e é aí que estão os próximos passos.
