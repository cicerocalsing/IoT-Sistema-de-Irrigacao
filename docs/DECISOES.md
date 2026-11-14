# Registro de decisões

Cada decisão segue o formato: **contexto**, **decisão**, **alternativas**
e **consequências**. Decisões não são apagadas: se uma mudar, uma nova
entrada a substitui e indica qual (ex.: "substitui D05").

Origem: **Plano** = seção 2 do `PLANO_DE_IMPLEMENTACAO.md`;
**Revisão** = revisão do relatório × plano feita no início do Grau B
(itens 1 a 14); **Fase N** = decidida durante a implementação.

## Índice

| # | Decisão | Origem |
|---|---|---|
| D01 | Biblioteca MQTT arduino-mqtt em vez de PubSubClient | Plano |
| D02 | LWT também no servidor (`servidor/status`) | Plano |
| D03 | ACL do EMQX em lista branca | Plano |
| D04 | Credenciais por nó com ACL mínima (Wokwi é público) | Plano |
| D05 | Modos `real` e `demo` | Plano |
| D06 | Servidor carimba o horário | Plano |
| D07 | InfluxDB 2.x | Plano |
| D08 | Demanda com histerese e espera | Plano |
| D09 | Campo `ha_s` para eventos sem conexão | Revisão 1 |
| D10 | Alerta de salto e exclusão do sensor da decisão | Revisão 2 |
| D11 | Um sensor por canteiro, sem ADS1115 | Revisão 3 |
| D12 | Todos os tempos e limites no YAML | Revisão 4 |
| D13 | Rega noturna de emergência fica como limitação | Revisão 5 + cronograma |
| D14 | Calibração com `theta_seco` e `theta_molhado` | Revisão 6 |
| D15 | Vazão acima da capacidade na sobreposição é aceita | Revisão 7 |
| D16 | Comando rejeitado com `valvula_ocupada` | Revisão 8 |
| D17 | Reinício detectado por `seq` e `uptime_s` | Revisão 9 |
| D18 | Config padrão conservadora no firmware | Revisão 10 |
| D19 | Servidor publica `offline` ao desligar | Revisão 11 |
| D20 | Cenários de verificação e antecipação na demonstração | Revisão 12 e 13 |
| D21 | Servidor descarta mensagens retidas em tópicos de dados | Revisão 14 |
| D22 | Detalhes do contrato: só `abrir`, duplicata silenciosa, status em texto | Fase 0 |
| D23 | Python 3.13 no ambiente local | Fase 0 |
| D24 | Cronograma até 23/11 e cortes de escopo | Fase 0 |
| D25 | Alertas só no painel e por e-mail (sem Telegram) | Fase 0 |
| D26 | Comportamento observado do EMQX nos testes da Fase 1 | Fase 1 |
| D27 | Resultados do spike de TLS no Wokwi (biblioteca, CA, NTP) | Fase 2 |
| D28 | Duas simulações rodam a ~55 % do tempo real | Fase 2 |


---

### D01 — Biblioteca MQTT arduino-mqtt em vez de PubSubClient
*2026-11-07 · Plano*

- **Contexto:** o relatório (Tabela 3) previa o PubSubClient. A documentação
  dele diz que só publica com QoS 0 e limita mensagens a 256 bytes. O contrato
  exige QoS 1 em demanda e status, e a config tem cerca de 700 bytes.
- **Decisão:** usar a biblioteca **MQTT** de Joël Gähwiler (`256dpi/arduino-mqtt`):
  publica com QoS 0, 1 e 2, tem *last will* e mensagens retidas, funciona com
  `WiFiClientSecure` e permite configurar o tamanho do buffer.
- **Alternativas:** PubSubClient (não atende QoS 1 na publicação);
  AsyncMqttClient (assíncrono, mais complexo de depurar no Wokwi); ESP-IDF
  `esp-mqtt` (fora do Arduino core).
- **Consequências:** o relatório do Grau B precisa explicar a troca; a versão
  da biblioteca fica fixada no `libraries.txt`.

### D02 — LWT também no servidor (`servidor/status`)
*2026-11-07 · Plano*

- **Contexto:** o relatório só previa contingência quando o nó perde o broker.
  Se o serviço Python parar com o broker no ar, o nó continua conectado,
  publica demandas e ninguém responde.
- **Decisão:** o servidor registra LWT `offline` (retido) em `servidor/status`.
  O nó assina esse tópico e entra em contingência se o servidor ficar
  `offline` por mais que `offline_para_contingencia_s`.
- **Alternativas:** *heartbeat* periódico do servidor (mais tráfego e mais
  código); o nó tentar adivinhar a queda pela falta de comandos (comando
  ausente é normal quando ninguém precisa de água).
- **Consequências:** mais uma assinatura no nó (3 de 10); exige D19.

### D03 — ACL do EMQX em lista branca
*2026-11-07 · Plano*

- **Contexto:** pela documentação do EMQX, a autorização começa em lista
  negra: o que nenhuma regra nega é permitido. O Serverless não tem o botão
  para trocar de modo.
- **Decisão:** regra *All Users*, tópico `#`, Publish & Subscribe, **Deny**,
  mais as regras por usuário do contrato (seção 3). As regras por usuário são
  avaliadas antes.
- **Alternativas:** manter a lista negra e negar caso a caso (fácil esquecer
  um tópico); plano Dedicated com troca de modo (pago).
- **Consequências:** todo tópico novo exige regra nova; os testes negativos da
  Fase 1 provam que o acesso negado está negado.

### D04 — Credenciais por nó com ACL mínima (Wokwi é público)
*2026-11-07 · Plano*

- **Contexto:** no plano gratuito do Wokwi os projetos são públicos, e o
  `segredos.h` colado lá fica visível.
- **Decisão:** um usuário por estufa, com ACL restrita à própria estufa;
  salvaguardas do firmware (duração máxima, validação); senhas trocadas
  depois da apresentação e nunca reutilizadas.
- **Alternativas:** plano pago do Wokwi (projetos privados); usar um usuário
  só para todos os nós (uma senha vazada daria acesso a tudo).
- **Consequências:** quem ler a senha de `estufa1` consegue, no máximo,
  publicar dados falsos da estufa 1. Não consegue comandar válvulas: o nó
  só assina comandos, não publica. Ver também D21.

### D05 — Modos `real` e `demo`
*2026-11-07 · Plano*

- **Contexto:** leituras a cada 5 min e janelas de 1 h tornam a demonstração
  inviável em 15 minutos.
- **Decisão:** todos os tempos no `estufas.yaml`, com um conjunto `real`
  (relatório) e um `demo` (leitura a cada 10 s, janela a cada 2 min).
- **Alternativas:** acelerar o relógio do sistema (complexo e confuso nos
  dados); demonstrar com gráficos gravados (não prova que funciona ao vivo).
- **Consequências:** os testes ficam rápidos; os tempos do modo `demo`
  precisam manter a coerência entre si (ver D12).

### D06 — Servidor carimba o horário
*2026-11-07 · Plano*

- **Contexto:** o ESP32 não tem relógio com bateria; o horário do nó depende
  do NTP e pode estar errado logo após o boot.
- **Decisão:** o servidor grava cada ponto com o horário de chegada. O nó usa
  o NTP só para o TLS e para logs, e envia o contador `seq` para detectar perdas.
- **Alternativas:** horário do nó em cada mensagem (séries desalinhadas se
  algum nó estiver com o relógio errado).
- **Consequências:** a latência da rede (décimos de segundo) entra no horário,
  o que é irrelevante para umidade. Eventos atrasados de propósito precisam de
  D09.

### D07 — InfluxDB 2.x
*2026-11-07 · Plano*

- **Contexto:** o relatório escolheu o InfluxDB sem fixar versão.
- **Decisão:** imagem oficial `influxdb:2`, linguagem Flux, cliente Python
  `influxdb-client`.
- **Alternativas:** InfluxDB 3 (mais novo, menos material de estudo e
  integração ainda mudando); TimescaleDB (SQL, mas exigiria implementar
  funções de série temporal à mão, como o relatório argumenta).
- **Consequências:** provisionamento simples por variáveis de ambiente no
  Docker; Flux é uma linguagem a aprender para os painéis.

### D08 — Demanda com histerese e espera
*2026-11-07 · Plano*

- **Contexto:** publicar demanda a cada leitura abaixo do limiar geraria
  dezenas de mensagens iguais.
- **Decisão:** publicar ao **cruzar** o limiar; reenviar no máximo a cada
  `reenvio_demanda_s` enquanto continuar abaixo; não publicar durante
  `espera_pos_irrigacao_s` após irrigar (a água ainda está infiltrando).
- **Alternativas:** publicar sempre e deduplicar no servidor (desperdiça a
  cota de tráfego do EMQX).
- **Consequências:** menos tráfego; o nó guarda um pouco de estado por canteiro.


---

### D09 — Campo `ha_s` para eventos sem conexão
*2026-11-07 · Revisão, item 1*

- **Contexto:** com D06, uma irrigação feita em contingência e relatada só
  na reconexão seria gravada com o horário da reconexão, distorcendo consumo,
  verificação e linha do tempo das válvulas.
- **Decisão:** essas mensagens trazem `ha_s` (idade do evento em segundos,
  medida com `millis()`); o servidor grava em `chegada − ha_s`.
- **Alternativas:** horário NTP do nó só nesses casos (volta a depender do
  relógio do nó); aceitar o horário errado.
- **Consequências:** o horário continua vindo de um relógio só. O nó guarda
  os eventos de contingência até reconectar (fila pequena no firmware, Fase 3g).

### D10 — Alerta de salto e exclusão do sensor da decisão
*2026-11-07 · Revisão, item 2*

- **Contexto:** o relatório promete detectar "saltos sem irrigação" e
  "excluir o sensor da decisão"; o plano não cobria nenhum dos dois.
- **Decisão:** alerta quando |Δθ| entre leituras seguidas passar de
  `delta_maximo` (0,08) sem irrigação recente. Com alerta de sensor ativo
  (salto, travado ou fora da faixa), o escalonador ignora as demandas e a
  previsão daquele canteiro. O canteiro volta à decisão após
  `leituras_para_reativar` (3) leituras plausíveis.
- **Alternativas:** só alertar e continuar decidindo (um sensor fora do
  substrato encharcaria o canteiro a cada janela).
- **Consequências:** um canteiro excluído não é irrigado automaticamente até
  o gestor agir — erro de sensor vira alerta, não decisão errada.
  Implementação nas Fases 6 e 7.

### D11 — Um sensor por canteiro, sem ADS1115
*2026-11-07 · Revisão, item 3*

- **Contexto:** o relatório prevê vários sensores por canteiro (vale o menor)
  e conversores ADS1115 para mais de 6 entradas.
- **Decisão:** a prova de conceito usa 1 sensor por canteiro e 3 canteiros
  por estufa, todos no ADC1 do ESP32.
- **Alternativas:** simular o ADS1115 no Wokwi (mais tempo, sem ganho para a
  lógica que queremos validar).
- **Consequências:** limitação de escopo declarada no Grau B; a regra do
  "menor valor" fica como trabalho futuro.

### D12 — Todos os tempos e limites no YAML
*2026-11-07 · Revisão, item 4*

- **Contexto:** a config enviada ao nó usava parâmetros ausentes do YAML do
  plano, e os limites dos alertas estavam só no texto.
- **Decisão:** o `estufas.yaml` traz todos os tempos (nos dois modos) e todos
  os limites da análise. Valores `real` que o relatório não define foram
  escolhidos aqui: reenvio da demanda e espera pós-irrigação de 30 min.
- **Alternativas:** constantes no código (contraria "configurável sem
  alterar código" do relatório).
- **Consequências:** o servidor valida o YAML ao iniciar e se recusa a subir
  com erro (Fase 5). Regras de coerência: `duracao_max_s` > maior
  `tempo_irrigacao_s`; `espera_pos_irrigacao_s` < `janela_s`; acompanhamento
  pós-irrigação cobre `verificacao_apos_s`.

### D13 — Rega noturna de emergência fica como limitação
*2026-11-07 · Revisão, item 5 + cronograma (D24)*

- **Contexto:** no modo `real`, as janelas vão das 07h às 18h. À noite, um
  canteiro abaixo de θ_emerg ficaria sem água, porque o nó em modo normal só
  publica demanda.
- **Decisão:** a janela de emergência noturna foi aprovada na revisão, mas
  saiu do escopo no corte do cronograma (D24). Fica registrada como limitação.
- **Alternativas:** janela de emergência só para canteiros abaixo de θ_emerg
  (solução preferida, para trabalho futuro).
- **Consequências:** não afeta a demonstração (o modo `demo` tem janelas o
  dia todo); precisa ser citada na análise do Grau B.

### D14 — Calibração com `theta_seco` e `theta_molhado`
*2026-11-07 · Revisão, item 6*

- **Contexto:** o plano definia `raw_seco` e `raw_molhado`, mas não a qual θ
  cada um corresponde. Com 4095 → θ = 1,0, os limiares ficariam espremidos no
  primeiro quarto do potenciômetro.
- **Decisão:** reta entre `(raw_seco, theta_seco)` e
  `(raw_molhado, theta_molhado)`, limitada entre 0 e 1 (contrato, seção 5).
  Padrão: θ de 0,05 a 0,50.
- **Alternativas:** porcentagem do ADC (não é umidade volumétrica);
  calibração não linear (sem dados reais para ajustar).
- **Consequências:** os limiares ficam no meio do curso do potenciômetro; o
  sensor real invertido funciona trocando os `raw`.

### D15 — Vazão acima da capacidade na sobreposição é aceita
*2026-11-07 · Revisão, item 7*

- **Contexto:** nos `sobreposicao_s` (3 s) entre grupos, as vazões dos dois
  grupos se somam e passam de 3.000 L/h.
- **Decisão:** aceitar como transitório curto e documentar.
- **Alternativas:** formar grupos com folga para a sobreposição (algoritmo
  mais complexo e grupos menores, com mais tempo total de irrigação).
- **Consequências:** queda de pressão por poucos segundos; é o preço de manter
  a bomba ligada continuamente durante a janela.

### D16 — Comando rejeitado com `valvula_ocupada`
*2026-11-07 · Revisão, item 8*

- **Contexto:** não estava definido o que acontece se chegar um comando
  enquanto a válvula está aberta, por exemplo numa irrigação de contingência
  quando o servidor volta.
- **Decisão:** o nó termina a irrigação em curso e rejeita o comando com
  `motivo: "valvula_ocupada"` (contrato, seção 4.4).
- **Alternativas:** reiniciar a contagem com a nova duração (risco de
  irrigação dupla); enfileirar o comando (mais estado no nó).
- **Consequências:** o servidor vê a rejeição e pode reprogramar na próxima
  janela.

### D17 — Reinício detectado por `seq` e `uptime_s`
*2026-11-07 · Revisão, item 9*

- **Contexto:** o `seq` volta a 0 quando o nó reinicia, o que pareceria uma
  enorme perda de mensagens.
- **Decisão:** o servidor trata como reinício quando `seq` e `uptime_s`
  diminuem juntos, e não conta como perda.
- **Alternativas:** gravar o `seq` na memória não volátil (desgasta a flash a
  cada mensagem).
- **Consequências:** o reinício vira um evento visível no painel, útil para o
  cenário 7.

### D18 — Config padrão conservadora no firmware
*2026-11-07 · Revisão, item 10*

- **Contexto:** no primeiro boot não há config salva, e sem config o nó não
  tem θ_emerg para a contingência.
- **Decisão:** o `config.h` traz valores padrão conservadores (`versao_config`
  = 0), substituídos pela primeira config recebida do servidor.
- **Alternativas:** não irrigar até receber config (planta sem água se o
  servidor nunca vier).
- **Consequências:** o nó funciona em contingência mesmo sem nunca ter falado
  com o servidor.



---

### D19 — Servidor publica `offline` ao desligar
*2026-11-07 · Revisão, item 11*

- **Contexto:** o broker só publica o LWT quando a conexão cai sem aviso. Ao
  parar o contêiner (`docker compose stop`), o paho se desconecta
  educadamente e o `offline` nunca seria publicado.
- **Decisão:** ao receber o sinal de desligamento (SIGTERM), o servidor
  publica `offline` (retido) antes de desconectar. O LWT continua cobrindo a
  queda abrupta.
- **Alternativas:** confiar só no LWT (o cenário 5 falharia).
- **Consequências:** testar os dois caminhos — `docker compose stop` e
  `docker kill`.

### D20 — Cenários de verificação e antecipação na demonstração
*2026-11-07 · Revisão, itens 12 e 13*

- **Contexto:** no Wokwi, θ só muda quando alguém mexe no potenciômetro. Toda
  irrigação geraria "sem efeito", e a taxa de secagem seria zero.
- **Decisão:** na demonstração, o operador sobe o potenciômetro após cada
  rega; deixar de subir vira o cenário 4 de propósito. A antecipação
  (cenário 3) é tentada à mão no Wokwi, mas a evidência oficial vem do
  `simulador_no.py`, com queda programada e reproduzível.
- **Alternativas:** simular o efeito da irrigação no firmware (misturaria
  lógica de teste no código do nó).
- **Consequências:** o simulador precisa de um modo de "secagem linear".

### D21 — Servidor descarta mensagens retidas em tópicos de dados
*2026-11-07 · Revisão, item 14*

- **Contexto:** a ACL do EMQX Serverless controla tópico e ação, mas não a
  flag de retenção. Com a senha pública de um nó (D04), alguém poderia deixar
  uma demanda retida falsa, reentregue a cada reconexão do servidor.
- **Decisão:** o servidor ignora mensagens com a flag de retenção em
  `telemetria`, `umidade`, `demanda` e `valvula/status`. Retidas só são
  aceitas em `status`.
- **Alternativas:** plano pago do EMQX com regras mais finas.
- **Consequências:** uma linha de verificação na ingestão (`msg.retain`), com
  teste.

### D22 — Detalhes do contrato: só `abrir`, duplicata silenciosa, status em texto
*2026-11-07 · Fase 0*

- **Contexto:** ao escrever o `CONTRATO_MQTT.md`, ficaram pontos que o plano
  não definia.
- **Decisão:**
  - o comando só tem `acao: "abrir"`; quem fecha é o nó, por tempo;
  - `id_cmd` repetido é ignorado sem resposta (o original já confirmou);
  - motivos de rejeição fixos: `mensagem_invalida`, `duracao_invalida`,
    `valvula_ocupada`;
  - tópicos `status` levam texto puro (`online`/`offline`), não JSON;
  - na contingência o nó gera `id_cmd` no formato `ct-{uptime_s}-c{c}`;
  - `temp_c` e `umid_ar` vão como `null` quando o DHT22 falha.
- **Alternativas:** comando `fechar` (redundante com a duração e perigoso se
  perdido); responder às duplicatas (o servidor contaria irrigações em dobro).
- **Consequências:** o contrato está na versão 1; mudanças futuras exigem
  nova entrada aqui.

### D23 — Python 3.13 no ambiente local
*2026-11-07 · Fase 0*

- **Contexto:** o computador de desenvolvimento não tem Python 3.12; tem 3.13
  (lançador `py`) e 3.14 (MSYS2, o `python` padrão do terminal).
- **Decisão:** o servidor roda em Docker com Python **3.12** (versão oficial
  do projeto). Localmente, para `pytest` e simulador, usa-se um `venv` com
  **3.13** (`py -3.13 -m venv .venv`). O Python do MSYS2 não é usado.
- **Alternativas:** instalar o 3.12 localmente (mais um Python na máquina);
  usar o 3.14 do MSYS2 (problemas comuns ao instalar pacotes como `numpy`).
- **Consequências:** o código não pode usar recursos exclusivos do 3.13; os
  testes também rodam dentro do contêiner, com 3.12.

### D24 — Cronograma até 23/11 e cortes de escopo
*2026-11-07 · Fase 0*

- **Contexto:** entrega e apresentação em 23/11/2026; 16 dias a partir do
  início. O plano previa 6 semanas; a estimativa de esforço é de ~15 h do aluno.
- **Decisão:** dedicação de ~7 h por semana e o calendário:
  - 7 a 9/11: Fases 0, 1 e 2;
  - 10 a 16/11: Fases 3, 4 e 5;
  - 17 a 20/11: Fases 6, 7 e 8;
  - 21 e 22/11: Fases 9 e 10 (22/11 é a folga).

  Corte aplicado: rega noturna de emergência (D13). Se houver atraso, cortar
  nesta ordem: demonstração ao vivo da antecipação (fica só o teste), alerta
  de condições do ar, alerta por e-mail, painéis além dos 3 essenciais.
- **Alternativas:** manter 4 h por semana com cortes maiores (sistema mais
  enxuto, menos para analisar).
- **Consequências:** o relatório escrito do Grau B, se exigido, ainda não está
  no cronograma (a confirmar).

### D25 — Alertas só no painel e por e-mail (sem Telegram)
*2026-11-07 · Fase 0*

- **Contexto:** o plano listava o Telegram como opcional.
- **Decisão:** alertas no painel do Grafana e por e-mail.
- **Alternativas:** bot do Telegram (mais uma conta e mais um passo de
  configuração).
- **Consequências:** menos configuração externa; o e-mail depende do SMTP do
  Grafana (ver na Fase 8).

### D26 — Comportamento observado do EMQX nos testes da Fase 1
*2026-11-07 · Fase 1*

- **Contexto:** no MQTT 3.1.1, a confirmação de uma publicação (PUBACK) não
  tem código de motivo; o que acontece quando a ACL nega depende do broker.
  Era preciso observar, e não supor.
- **Observado:**
  - publicação negada (testes 8a e 8c): descartada em silêncio. O cliente vê
    a mensagem como "publicada" e **continua conectado**;
  - assinatura negada (8d): o broker responde com o código **128** (`0x80`);
    o MQTTX mostra "Not authorized (Code: 128)";
  - *last will*: **não** é publicado numa desconexão educada (10a); é
    publicado e retido quando o cliente cai sem aviso (10b);
  - TLS 1.3, com a cadeia DigiCert Global Root G2 → Encryption Everywhere DV
    TLS CA - G2 → `*.ala.us-east-1.emqxsl.com`.
- **Decisão:**
  - testes negativos de publicação são sempre verificados **pelo lado do
    assinante** e seguidos de uma publicação de controle permitida;
  - firmware e servidor montam os tópicos com funções (com teste), nunca com
    texto digitado à mão: um erro de digitação não gera erro, só silêncio;
  - confirma a D19 (o servidor publica `offline` antes de desconectar).
- **Pendência:** o teste 8b (estufa1 publicando comando de válvula) foi feito
  no tópico `stufa/1/canteiro/1/valvula`, com erro de digitação, e não vale
  como prova. Será refeito no **cenário 10 da Fase 9**.
- **Alternativas:** MQTT 5.0, cujo PUBACK traz código de motivo e mostraria a
  negação ao cliente; mantido o 3.1.1, versão do contrato e do relatório.
- **Consequências:** o nó não descobre sozinho que publicou num tópico errado;
  isso só aparece do lado do servidor (dados que não chegam).

### D27 — Resultados do spike de TLS no Wokwi (biblioteca, CA, NTP)
*2026-11-14 · Fase 2*

- **Contexto:** o relatório previa validar MQTT sobre TLS no Wokwi logo no
  início. Havia três dúvidas: o nome e a versão da biblioteca no Wokwi, se o
  gateway público libera a porta 8883 e se o ESP32 precisa da hora certa (NTP)
  para validar o certificado. Código em `firmware/spike_tls/`; logs em
  `docs/evidencias/fase2/`.
- **Observado:**
  - biblioteca: nome `MQTT` (Joel Gaehwiler), versão **2.5.3**, instalada pelo
    `libraries.txt` com `MQTT@2.5.3`;
  - o gateway público do Wokwi libera a saída para a porta **8883**: o ESP32
    conectou como `estufa1` e publicou (05);
  - com uma CA válida mas de outra autoridade (ISRG Root X1), a conexão é
    **recusada**: `-9984 X509 - Certificate verification failed` (06a);
  - **sem NTP** (relógio em 1970) a conexão funciona (06b): o TLS do ESP32
    verifica cadeia e assinatura, mas **não recusa por data de validade**;
  - erros de formato do certificado colado (`-8576` sem BEGIN/END, `-10112`
    com espaço e vírgula no BEGIN) acontecem ao **ler** a CA, antes da conexão.
- **Decisão:**
  - o firmware usa `setCACert` com a DigiCert Global Root G2 (`ca_emqx.h`);
  - o NTP **não** bloqueia a conexão: roda sem travar o boot e serve aos logs
    (coerente com D06);
  - a mensagem de log diz "certificado verificado (cadeia)", sem prometer
    verificação de data;
  - o firmware sempre imprime o erro de cada camada (MQTT, retorno do broker
    e TLS) quando a conexão falha.
- **Alternativas:** exigir NTP antes do TLS (um ponto de falha a mais para um
  risco pequeno); `useBuiltinCACertBundle()` (confia em ~150 CAs).
- **Consequências:** um certificado **vencido** assinado pela mesma CA seria
  aceito. Risco baixo (exige um certificado legítimo da DigiCert para o nosso
  endereço) e citado como limitação na análise. Arquivos copiados para o
  Wokwi devem ser colados **inteiros** a partir do repositório.

### D28 — Duas simulações rodam a ~55 % do tempo real
*2026-11-14 · Fase 2*

- **Contexto:** no passo 7, `estufa1` e `estufa2` rodaram ao mesmo tempo em
  duas janelas do navegador (`07-duas-estufas-mqttx.png`).
- **Observado:** as duas publicaram, intercaladas, sem queda. Mas cada
  mensagem marcava +5 s de `uptime_s` e chegava ao MQTTX a cada ~9–10 s de
  relógio real: cada simulação rodou a cerca de **55 %** da velocidade real.
  O `millis()` do ESP32 conta o **tempo simulado**.
- **Decisão:** manter uma simulação por estufa, como no relatório, e tratar a
  diferença de velocidade como característica do ambiente:
  - o servidor carimba o horário real de chegada (D06), então os dados ficam
    corretos no eixo do tempo;
  - tempos do nó (duração de irrigação, intervalos) ficam "esticados" no
    relógio real; a análise mede durações pelo relógio do servidor;
  - `keep alive` do firmware de no máximo 20 s simulados, para que o broker
    (que espera 1,5 × keep alive em tempo real) não derrube a conexão.
- **Alternativas:** uma estufa no Wokwi e a outra pelo simulador em Python
  (plano B da seção 10), se a lentidão atrapalhar a demonstração.
- **Consequências:** na demonstração com duas simulações, a sobreposição
  entre grupos de válvulas pode parecer maior que os 3 s configurados; a
  latência medida inclui a lentidão da simulação.

  