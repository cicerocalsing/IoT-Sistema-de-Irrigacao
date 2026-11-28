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
| D29 | Versão reduzida para a apresentação e novo calendário (substitui os cortes da D24) | Replanejamento |
| D30 | Biblioteca do DHT22: Adafruit no lugar da DHTesp | Fase 3 |
| D31 | Keep alive de 60 s e tráfego frequente (corrige a D28) | Fase 3 |
| D32 | Entrega adiada para 30/11 | Fase 3 |
| D33 | Firmware: contingência simples e lições dos testes da Fase 3 | Fase 3 |
| D34 | Infraestrutura Docker: versões fixas, portas locais e segredos gerados | Fase 4 |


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
    **Corrigido pela D31:** o tamanho do keep alive não resolve; ver lá.
- **Alternativas:** uma estufa no Wokwi e a outra pelo simulador em Python
  (plano B da seção 10), se a lentidão atrapalhar a demonstração.
- **Consequências:** na demonstração com duas simulações, a sobreposição
  entre grupos de válvulas pode parecer maior que os 3 s configurados; a
  latência medida inclui a lentidão da simulação.

### D29 — Versão reduzida para a apresentação e novo calendário
*2026-11-15 · Replanejamento · substitui o calendário e a ordem de cortes da D24*

- **Contexto:** em 14/11 o projeto estava ~5 dias atrasado em relação à D24,
  com as Fases 3 a 10 por fazer (~12 h estimadas; ritmo real ~1,5×) e 9 dias
  até a entrega e apresentação de 23/11.
- **Decisão:**
  - **versão principal** (o ciclo inteiro do relatório, simples de explicar):
    leituras de umidade e do ar; demanda ao cruzar θ_liga; config retida
    enviada pelo servidor; comando de válvula com duração; falha segura
    (relés desligados no boot, duração máxima, `id_cmd` repetido, válvula
    ocupada, botão de reinício); contingência simples (sem broker ou sem
    servidor, irriga abaixo de θ_emerg em sequência); limiares FAO-56 no
    servidor; ingestão no InfluxDB; escalonador com agrupamento *first-fit*
    e sequência com sobreposição; 3 painéis no Grafana (umidade com limiares,
    linha do tempo das válvulas, estado das estufas); cenários de teste 1, 2
    e 5 a 10;
  - **extras, só se sobrar tempo, nesta ordem:** (1) alerta de irrigação sem
    efeito; (2) `simulador_no.py`; (3) antecipação pela taxa de secagem;
    (4) alerta por e-mail; (5) demais alertas (travado, salto, fora da faixa,
    ar, exclusão do sensor); (6) detalhes finos (`Preferences`, `ha_s`,
    detecção de reinício pelo `seq`, leituras rápidas após irrigar, watchdog);
  - **modo de trabalho:** o assistente escreve os arquivos em partes
    explicadas; o aluno revisa, roda, confirma e faz os commits;
  - **calendário:** 15–16/11 Fase 3; 17/11 Fases 4 e 5; 18–19/11 Fase 6;
    20/11 Fase 8; 21/11 Fase 9; 22/11 Fase 10, ensaio e folga.
- **Alternativas:** manter o escopo completo com o aluno digitando os
  arquivos (não cabe no prazo); cortar a contingência (é a principal função
  de segurança do relatório e fica).
- **Consequências:** o contrato MQTT não muda; campos como `ha_s` seguem
  definidos, mas não são usados na versão principal. Os itens fora dela
  entram na análise do Grau B como limitações ou trabalho futuro.

  

### D30 — Biblioteca do DHT22: Adafruit no lugar da DHTesp
*2026-11-15 · Fase 3 (etapa 3.1)*

- **Contexto:** a "DHT sensor library for ESPx" (DHTesp) 1.19, recomendada
  pela documentação do Wokwi para o ESP32, devolveu `TIMEOUT` em **todas** as
  leituras do DHT22 simulado. Descartamos a fiação: o sensor tinha VCC, dados
  no GPIO 4 e **dois** fios de terra (`GND.1` e `GND.2`), e os relés e LEDs
  no mesmo terra funcionavam. A DHTesp está arquivada desde abril de 2023 e
  não acompanha o core atual do ESP32.
- **Decisão:** usar a "DHT sensor library" da Adafruit (1.4.7), que exige a
  "Adafruit Unified Sensor" (1.1.15). API: `DHT dht(pino, DHT22)`,
  `dht.begin()`, `readTemperature()` e `readHumidity()`; a falha de leitura
  vem como `NAN` (testada com `isnan()`), o que já combina com a regra de
  enviar `null` no JSON. A leitura continua limitada a uma a cada 2 s.
- **Alternativas:** manter a DHTesp e investigar o core (sem manutenção, sem
  garantia de correção); ler o protocolo de 1 fio na mão (trabalho demais
  para a prova de conceito).
- **Consequências:** com a Adafruit o DHT22 respondeu na primeira tentativa
  (27,0 °C e 60,0 %, `docs/evidencias/fase3/`). O aviso do Wokwi de que
  outras bibliotecas "podem não funcionar bem no ESP32" fica como ponto de
  atenção: se aparecerem leituras `NAN` esporádicas, o firmware já as trata
  como "sem leitura". Também nesta etapa: todos os terras foram para o
  `GND.1` no `diagram.json` (o `GND.2` também funciona; foi só padronização).

### D31 — Keep alive de 60 s e tráfego frequente (corrige a D28)
*2026-11-15 · Fase 3 (etapa 3.2)*

- **Contexto:** com o nó conectado e sem publicar nada (só o *ping* do keep
  alive de 15 s), a conexão caía a cada 13–44 s. A biblioteca não via erro
  (`lastError=0`) e o broker publicava o LWT `offline`, ou seja, **o broker**
  encerrava a conexão por falta de sinal. As quedas aconteciam quando a aba do
  Wokwi ia para segundo plano (o aluno trocava para o MQTTX) e sumiram com as
  duas janelas lado a lado (`docs/evidencias/fase3/04-rede-recebimento-estavel.txt`).
- **Causa:** o navegador desacelera abas em segundo plano. O nó conta o keep
  alive K em **tempo simulado** (`millis()`); o broker espera 1,5 × K em
  **tempo real**. A conexão cai sempre que a simulação roda abaixo de
  1/1,5 ≈ 67 % da velocidade real, **qualquer que seja K**. A recomendação da
  D28 (K ≤ 20 s) estava errada: K pequeno não ajuda.
- **Decisão:**
  - keep alive de **60 s** (`MQTT_KEEP_ALIVE_S`);
  - o nó publica a telemetria a cada `intervalo_leitura_s` (10 s), e esse
    tráfego mantém a conexão viva: só cai se a simulação ficar abaixo de
    ~11 % (10 s simulados levando mais de 90 s reais);
  - na demonstração e nos testes, o Wokwi fica **visível** (janelas lado a
    lado), nunca em aba de fundo.
- **Também nesta etapa:**
  - o Wi-Fi não trava o boot e é reiniciado a cada 15 s sem conexão (numa
    rodada a primeira tentativa falhou e o ESP32 não tentou de novo sozinho);
  - quando a conexão cai, o nó registra `lastError` e o erro TLS.
  - Uma hipótese testada e **descartada**: a conexão `estufa1` antiga do
    MQTTX derrubando o nó (o problema voltou com ela desligada). Mesmo assim,
    cada credencial de estufa fica com um único cliente conectado.
- **Alternativas:** keep alive menor (não resolve, pela conta acima); publicar
  um "batimento" vazio (a telemetria já faz esse papel).
- **Consequências:** com o servidor fora e a telemetria parada, o nó ainda
  pode cair numa simulação muito lenta, mas reconecta sozinho a cada 5 s. Na
  análise do Grau B, quedas com `lastError=0` e LWT publicado indicam
  desaceleração da simulação, não falha da rede.

### D32 — Entrega adiada para 30/11
*2026-11-22 · Fase 3 (etapa 3.5)*

- **Contexto:** em 22/11 o firmware estava na etapa 3.5 e o servidor
  (Fases 4 a 6), o Grafana (Fase 8) e os testes (Fase 9) ainda não existiam;
  com a entrega em 23/11 seria preciso cortar o servidor.
- **Decisão:** a entrega e a apresentação passaram para **30/11** (informado
  pelo aluno). Mantemos a versão principal da D29 e a ordem das fases; o
  calendário da D29 é deslocado.
- **Alternativas avaliadas antes da notícia:** firmware completo com o MQTTX
  no papel do servidor; ou 3.5 enxuta + servidor mínimo sem Grafana.
- **Consequências:** cabe a versão principal completa; os extras da D29
  continuam condicionados a sobrar tempo.

### D33 — Firmware: contingência simples e lições dos testes da Fase 3
*2026-11-22 · Fase 3 (etapas 3.5 e 3.6)*

- **Contexto:** fechamento do firmware da versão principal (D29). Os testes
  das etapas 3.5 e 3.6 (`docs/evidencias/fase3/08` a `10`) mostraram detalhes
  que mudam o código ou que o servidor precisa saber.
- **Decisões:**
  - **contingência simples:** entra após `offline_para_contingencia_s` sem
    broker **ou** com `servidor/status` diferente de `online`; irriga sozinha,
    **uma válvula por vez**, os canteiros abaixo de θ_emerg, pelo
    `tempo_irrigacao_s`, respeitando a espera pós-irrigação; não publica
    demanda. Sem `ha_s` e sem fila de eventos (extras da D29): sem broker, os
    status da contingência ficam só no serial; com broker e sem servidor,
    saem na hora com `origem: "contingencia"`. Ao voltar ao normal, as
    demandas recomeçam do zero (o servidor pode ter perdido o estado);
  - **relógio no boot:** a contagem até a contingência começa no `setup()`.
    No Wokwi o `ESP.restart()` **não zera** o `millis()`; supor `millis() = 0`
    fez o nó entrar em contingência logo após reiniciar (bug encontrado e
    corrigido no teste);
  - **`servidor/status` tolerante:** o nó ignora espaços e quebras de linha
    nas pontas. O MQTTX no Windows envia `online

` (8 bytes). Qualquer
    outro texto conta como offline (lado seguro);
  - **o comando `rejeitado` sai sempre com `origem: "comando"`**, mesmo se a
    válvula estiver ocupada pela contingência;
  - **botão de reinício** segurado por 200 ms (ignora ruído) → desliga os
    relés → `ESP.restart()`.
- **Para o servidor (Fases 5 e 6):** um reinício fecha as válvulas **sem**
  publicar `fechada`. O servidor deve tratar o reinício detectado (D17: `seq`
  e `uptime_s` diminuem) como "todas as válvulas desta estufa fechadas".
- **Observado uma vez e não reproduzido:** `assert failed ... :1278` logo
  após o pedido de NTP, na primeira conexão; o nó reiniciou sozinho com os
  relés desligados e conectou na tentativa seguinte. Suspeita (não
  confirmada): problema conhecido do core 3.x do ESP32 ao iniciar o SNTP. Se
  voltar a acontecer, desligar o NTP (hoje não é usado em nenhum log; D27
  mostrou que o TLS funciona sem ele).
- **Alternativas:** fila de eventos com `ha_s` (extra); detecção de reinício
  no próprio nó com `Preferences` (extra).
- **Consequências:** o firmware cumpre o "Pronto quando" da Fase 3 com a
  estufa 1. O projeto da estufa 2 no Wokwi (`ESTUFA_ID 2` e usuário
  `estufa2`) fica para a Fase 9, junto com o teste de ACL (8b).

### D34 — Infraestrutura Docker: versões fixas, portas locais e segredos gerados
*2026-11-22 · Fase 4*

- **Contexto:** subir InfluxDB 2 e Grafana com um comando, de forma
  reproduzível e sem segredos no Git.
- **Decisão:**
  - imagens com versão fixa: `influxdb:2.7.12` e `grafana/grafana-oss:12.0.0`
    (tags conferidas com `docker manifest inspect`);
  - InfluxDB configurado na primeira subida por `DOCKER_INFLUXDB_INIT_*`
    (org `floricultura`, bucket `irrigacao`, retenção de 30 dias, token);
  - portas publicadas só em `127.0.0.1` (8086 e 3000): nada fica exposto na
    rede local;
  - `${VAR:?...}` no Compose: sem senha no `.env`, ele se recusa a subir;
  - fonte de dados do Grafana provisionada por arquivo (Flux, `uid` fixo
    `influxdb-irrigacao`, não editável pela interface), com o token lido do
    ambiente;
  - senhas e token gerados por `tools/gerar_segredos.py` (`secrets`), que só
    preenche campos vazios e não imprime os valores;
  - Grafana espera o InfluxDB ficar saudável (`healthcheck` + `depends_on`).
- **Alternativas:** instalar InfluxDB e Grafana direto no Windows (manual e
  difícil de reproduzir); tags `latest` (o ambiente mudaria sozinho).
- **Consequências:** `docker compose down` mantém os dados (volumes); só
  `down -v` apaga. As variáveis `DOCKER_INFLUXDB_INIT_*` só valem com o volume
  vazio: trocar a senha no `.env` depois **não** muda a senha do InfluxDB.


### D35 — Serviço Python: ingestão, versão da config e servidor no Docker
*2026-11-22 · Fase 5*

- **Contexto:** a Fase 5 liga o servidor ao broker e ao banco: ele publica a
  config de cada estufa (contrato 4.6) e grava no InfluxDB o que os nós
  publicam.
- **Decisão:**
  - **Versão da config = horário Unix da subida do servidor**
    (`int(time.time())`). É sempre maior que a anterior, sem guardar estado
    em arquivo. O firmware aceita versões de 1 a 2147483647 (`int32`), o que
    cobre até 2038. A mesma versão reentregue na reconexão é IGNORADA pelo
    nó, como deve ser.
  - **Measurements:** `telemetria` (em vez de `ar`, como previa o plano),
    `umidade`, `demanda`, `valvula` (tags `estado` e `origem`) e `status_no`.
    Valores medidos ficam só em fields; `theta` e `aberta_s` são sempre float
    (o InfluxDB recusa misturar int e float no mesmo field).
  - **Descartes:** mensagens publicadas pelo próprio servidor (config e
    comando), dados retidos (D21), JSON inválido, tipo errado e canteiro fora
    de 1 a 3. Só `estufa/{e}/status` pode vir retido.
  - A interpretação (`app/ingestao.py`) é uma função pura com 22 testes, e
    a gravação (`app/banco.py`) fica separada. O horário é o de chegada ao
    servidor (D06).
  - **Servidor no Docker:** imagem `python:3.12-slim`, usuário sem root, CMD
    em forma de lista (o SIGTERM do `docker stop` chega ao Python, que
    publica `offline` antes de sair). Config e CA montadas somente leitura.
    Variáveis listadas uma a uma: as senhas dos nós não entram no contêiner.
    O `client_id` é fixo (`servidor-app`), então só um servidor pode rodar por
    vez: o local ou o do Docker.
- **Fora desta fase (desvio do plano):** `tools/simulador_no.py` (os testes
  foram feitos com o Wokwi real; o simulador fica para a Fase 9, se sobrar
  tempo, conforme D29), detecção de reinício do nó via `seq`/`uptime_s`
  (Fase 6, junto com a regra da D33: reinício = válvulas fechadas), alertas e
  janela de irrigação (Fases 6 e 7).
- **Limitação observada (cenário 5):** o que o nó publica enquanto o servidor
  está parado se perde, inclusive a irrigação de contingência, porque o
  servidor usa sessão limpa. Alternativas: sessão persistente no servidor
  (`clean_session=False` + QoS 1; o EMQX guarda as mensagens enquanto ele
  está fora, até um limite), ou o nó enviar um resumo da contingência ao
  voltar. Por ora, fica registrado como limitação na análise.
- **Consequências:** `docker compose up -d` sobe o sistema inteiro. Para
  rodar o servidor no `.venv` (depuração), primeiro
  `docker compose stop servidor`.

### D36 — Escalonador: janelas, first-fit, reserva e cancelamento de demandas
*2026-11-22 · Fase 6*

- **Contexto:** transformar as demandas dos nós em comandos coordenados,
  protegendo a bomba (uma bomba de 3.000 L/h para as duas estufas): uma
  janela = uma partida.
- **Decisão:**
  - núcleo puro em `app/escalonador.py`: urgência (maior déficit primeiro,
    empate por estufa/canteiro), grupos *first-fit* pela vazão, sequência
    com sobreposição (o grupo dura o maior tempo entre os seus canteiros; o
    seguinte começa `sobreposicao_s` antes), um comando por canteiro com o
    seu tempo de perfil e o ponto `janela` no InfluxDB (`numero`, `grupos`,
    `canteiros`, `duracao_s`, `vazao_max_lh`, `plano`);
  - `id_cmd` = `j{agora // janela_s}-e{e}c{c}`: o número vem do relógio, não
    de um contador, para não repetir depois de reiniciar o servidor (o nó
    ignoraria em silêncio);
  - `QuadroDeDemandas` (`app/demandas.py`, com `threading.Lock`): uma demanda
    por canteiro, validade de 2 × `reenvio_demanda_s`;
  - parte com efeitos em `app/agenda.py`: APScheduler 3.11.3, com
    `BackgroundScheduler`, a janela em `interval` (`max_instances=1`,
    `coalesce=True`) e os grupos seguintes em `date`
    (`misfire_grace_time=10`). Publicar, gravar, agendar, a conexão e o
    relógio são injetados, e por isso a janela é testada com falsos.
    Horário permitido calculado em `America/Sao_Paulo` (`tzdata`). Sem
    broker, a janela é adiada e as demandas ficam no quadro;
  - **reserva** (achado no teste real): o canteiro escalonado fica reservado
    até o status `fechada`/`rejeitado` da sua válvula (trava de segurança:
    início + tempo + `duracao_max_s`). Um reenvio do nó que chegava enquanto o
    grupo 2 esperava a vez fazia o c3 ser irrigado DUAS vezes;
  - **cancelamento por umidade** (achado no teste real): o nó só avisa quando
    o canteiro seca. Se uma leitura de umidade mostrar θ ≥ θ_liga antes da
    janela, a demanda é cancelada. Antes, um canteiro já úmido foi irrigado.
- **Alternativas:** grupo ótimo (*bin packing* exato: com 6 canteiros o
  guloso já é bom, e ele é previsível e explicável); o nó publicar "fim de
  demanda" (mudaria o contrato e o firmware); contador de janelas (repete
  `id_cmd` ao reiniciar).
- **Fora desta fase (D29):** antecipação pela taxa de secagem (regressão),
  `simulador_no.py`/estufa 2 (Fase 9), detecção de reinício pelo `seq`,
  verificação após irrigar (Fase 7).
- **Consequências e limitações observadas:**
  - a linha "demanda ignorada" da reserva não apareceu ao vivo: depende de
    o reenvio cair nos 22 s de espera do grupo 2. O caso é coberto pelo
    teste `test_reenvio_enquanto_o_grupo_2_espera_nao_irriga_de_novo`;
  - depois do primeiro ciclo, os canteiros saem de fase (o c3 irriga mais
    tempo e termina a espera depois), e as janelas passam a alternar
    `[c1+c2]` e `[c3]`. Cada janela é uma partida, mas isso dá mais partidas
    que um ciclo sincronizado. Fica para a análise do Grau B;
  - no Wokwi o canteiro nunca "molha" (não há física de água), então um
    canteiro seco é irrigado a cada ciclo. O alerta de irrigação sem efeito
    (Fase 7) detecta isso.

### D37 — Painel do Grafana como código, com limiares gravados pelo servidor
*2026-11-24 · Fase 8*

- **Contexto:** o gestor precisa ver, de relance, a umidade de cada canteiro
  em relação aos limiares, o que irrigou e se as estufas estão bem. A versão
  reduzida (D29) pede 3 painéis.
- **Decisão:**
  - um painel só, "Irrigação das estufas", **provisionado por arquivo**
    (`grafana/dashboards/irrigacao.json` + provedor em
    `grafana/provisioning/dashboards/irrigacao.yml`, `allowUiUpdates: false`).
    Ele está no Git e é recriado igual em qualquer máquina;
  - variáveis `estufa` e `canteiro` (`schema.tagValues` sobre `limiar`);
    o gráfico de umidade é UM no JSON, repetido por canteiro (`repeat`);
  - **limiares no banco:** o servidor grava a measurement `limiar`
    (`theta_liga`, `theta_emerg`, `perfil` como field) na subida e a cada hora
    (retenção de 30 dias), gerada pela mesma função da config dos nós. A
    consulta pega o `last()` e o estica do início ao fim do período (linhas
    tracejadas). Os thresholds fixos do Grafana não servem: cada canteiro tem
    o seu limiar;
  - seções: **Estado** (nó online/offline, modo, idade da última leitura,
    ar, irrigações e partidas da bomba hoje, com "hoje" no fuso
    `America/Sao_Paulo`), **Umidade** (θ medido + θ_liga + θ_emerg; lacunas
    acima de 10 min quebram a linha) e **Válvulas** (*state timeline*:
    fechada / aberta por comando / aberta em contingência);
  - as janelas viram **anotações** (marcas roxas com o plano), alinhando a
    causa (janela) com o efeito (válvulas e umidade).
- **Alternativas:** montar pela interface e exportar (some com o volume e não
  fica revisável); thresholds fixos por painel (um painel por canteiro, à mão).
- **Fora desta fase (D29):** consumo de água por canteiro (o banco não tem a
  vazão), alertas por e-mail/Telegram, tabela de alertas (Fase 7), gráfico do
  ar ao longo do tempo (só o último valor).
- **Limitações:**
  - os limites de cor de "Leitura há" (60 s / 600 s) são do modo demo;
  - o "Nó ONLINE" vem do LWT: um Wokwi pausado (sem cair) continua
    "online". Quem denuncia é a idade da última leitura;
  - sem eventos no período, a linha do tempo mostra "Data does not have a
    time field" (mensagem do Grafana para resultado vazio);
  - irrigações de contingência com o servidor parado não aparecem (D35).

### D38 — Testes de ponta a ponta: estufa 2, matriz de resultados e métricas
*2026-11-25 · Fase 9*

- **Contexto:** o Grau B pede a análise da prova de conceito. A Fase 9
  executa o roteiro da seção 9 com o sistema completo e mede os números da
  seção 9.2.
- **Decisão:**
  - a estufa 2 é uma cópia do projeto do Wokwi com só `ESTUFA_ID 2` e o
    usuário `estufa2` (nenhuma linha de código nova); as duas simulações
    ficam em janelas lado a lado (D31);
  - cada cenário é registrado em `docs/evidencias/fase9/` e resumido em
    `RESULTADOS.md` (esperado × obtido × evidência);
  - testes negativos feitos com o sistema inteiro: duplicado (contrato 4.4),
    duração excessiva (`rejeitado` gravado no banco) e ACL (`estufa2` não
    comanda a estufa 1: a prova é a ausência da mensagem na assinatura
    `estufa/#` do usuário servidor, e não só o silêncio do nó);
  - métricas reproduzíveis com `tools/metricas.py` (funções puras com
    testes em `tools/test_metricas.py`): latência janela → válvula aberta,
    partidas × irrigações, entrega ao banco pelo `seq` e tráfego estimado
    contra a cota gratuita do EMQX.
- **Alternativas:** `simulador_no.py` para a estufa 2 (extra 2 da D29; o
  Wokwi real dá uma prova mais forte); medir o tráfego pelo console do EMQX
  (sem granularidade por mensagem no plano gratuito).
- **Consequências e achados:**
  - 8 de 8 cenários da versão principal ok; ressalvas no 6 (detecção da queda
    ~109 s, pelo keep alive de 60 s) e no 7 ("aberto fantasma" no servidor e
    atraso de ~3,5 min por causa da reserva da D36);
  - a detecção de reinício da D17 (`seq` E `uptime_s` caem juntos) falharia
    no Wokwi, porque `ESP.restart()` não zera o `millis()`; uma regra só pelo
    `seq` funcionaria nos dois (trabalho futuro);
  - status de válvula perdidos quando o nó fica sem broker (não há fila de
    eventos com `ha_s`, extra 6 da D29): o banco não registra uma irrigação
    que aconteceu;
  - a taxa de entrega pelo `seq` mede mensagens TENTADAS e perdidas, não o
    tempo fora do ar (o nó não numera o que nem tenta publicar).

### D39 — Documentação final: análise, slides e roteiro da demonstração
*2026-11-28 · Fase 10*

- **Contexto:** o Grau B pede a análise da prova de conceito e uma
  apresentação de até 10 minutos, com a entrega em 30/11 (D32).
- **Decisão:**
  - a análise fica só no repositório, em Markdown (`docs/ANALISE.md`): cada
    afirmação aponta para uma evidência, uma decisão ou um teste, e os números
    vêm do `tools/metricas.py` (D38);
  - o `README.md` foi reescrito como guia "do zero" e não sugere o
    `docker compose down -v`, que apagaria o histórico usado nas métricas;
  - os slides estão em PowerPoint (`docs/Apresentacao_IoT-GrauB.pptx`): 8
    slides para ~7 minutos de fala, com notas do apresentador, gerados por
    script (python-pptx) e conferidos renderizando pelo próprio PowerPoint;
  - a demonstração ao vivo é o cenário 2 (4 canteiros de 2 estufas numa
    partida). O roteiro (`docs/ROTEIRO_DEMO.md`) tem o checklist, os tempos, o
    que dizer e um plano B que não depende de internet: o painel aberto no
    período do teste original de 24/11, ainda guardado no InfluxDB;
  - `~$*` (temporários do Office) entrou no `.gitignore`.
- **Alternativas:** análise em PDF ou Word (o repositório já é a entrega e os
  links para as evidências funcionam no GitHub); slides no Google Slides
  (o aluno pediu .pptx); gravar um vídeo da demonstração no lugar da demo ao
  vivo (perde o efeito; fica como parte do plano B, com os prints).
- **Consequências:**
  - a espera de até 120 s pela janela é o ponto frágil da demo ao vivo; ela é
    usada para mostrar o painel, e uma rodada de aquecimento revela o
    horário das próximas janelas;
  - depois da apresentação, as senhas de `estufa1`, `estufa2` e `servidor`
    precisam ser trocadas no EMQX (D04), porque os projetos do Wokwi são
    públicos;
  - ficam como trabalhos futuros os itens da seção 8 da análise (D29).
