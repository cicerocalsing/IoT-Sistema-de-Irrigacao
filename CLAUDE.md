# CLAUDE.md — Irrigação automática de estufas com IoT

Este arquivo é lido automaticamente pelo Claude Code em toda sessão. Ele resume o
projeto e as regras de trabalho. O plano completo está em
`docs/PLANO_DE_IMPLEMENTACAO.md`; o relatório do Grau A em
`docs/Trabalho_IoT - Grau_A.pdf`.

## Quem sou e o que quero

- Sou o Cícero, aluno de Ciência da Computação (Unisinos), cientista de dados com
  experiência em Python e ML. Tenho pouca experiência com microcontroladores,
  MQTT, Docker e Grafana.
- Este é o Grau B da disciplina de Internet das Coisas: **implementar e analisar a
  prova de conceito** especificada no Grau A.
- Quero **implementar e aprender**. Você é meu par de programação **e** meu tutor.
- Idioma: converse e explique em **português do Brasil**. Comentários e mensagens
  de log em português; nomes de variáveis e funções em português, sem acentos.

## O sistema em uma frase

ESP32 simulados no Wokwi (um por estufa, 3 canteiros cada) medem a umidade do
substrato e publicam via MQTT/TLS num broker privado do EMQX Cloud; um serviço
Python grava os dados no InfluxDB, calcula limiares (FAO-56), escalona as
irrigações em janelas para proteger a bomba e gera alertas; o Grafana mostra
painéis e envia alertas.

## Fontes da verdade

1. `docs/CONTRATO_MQTT.md` — tópicos, QoS, retenção e formato das mensagens.
   **Firmware e servidor obedecem ao contrato.** Mudou o contrato? Mude o
   documento primeiro e registre em `docs/DECISOES.md`.
2. `servidor/config/estufas.yaml` — estufas, canteiros, perfis, vazões e tempos
   (modos `real` e `demo`). Nada disso fica fixo no código.
3. `docs/DECISOES.md` — toda decisão nova ou desvio do plano/relatório, com
   contexto, alternativas e consequências.

## Decisões já tomadas (não reabrir sem motivo forte)

- ESP32 + Arduino core; biblioteca MQTT **arduino-mqtt (Joël Gähwiler)**, não
  PubSubClient (PubSubClient só publica com QoS 0); `WiFiClientSecure` com a CA do
  EMQX (nunca `setInsecure()` em código final); `ArduinoJson`; `Preferences`;
  biblioteca DHT compatível com o Wokwi.
- Broker: EMQX Cloud Serverless, porta 8883, TLS obrigatório, um usuário por
  cliente (`estufa1`, `estufa2`, `servidor`), ACL em lista branca (regra Deny `#`
  em All Users + permissões mínimas).
- Servidor: Python 3.12, `paho-mqtt` 2.x (`CallbackAPIVersion.VERSION2`),
  `influxdb-client` (InfluxDB **2.x**), `APScheduler`, `pandas`/`numpy`,
  `PyYAML`, `pytest`. Tudo em Docker Compose junto com InfluxDB 2 e Grafana OSS.
- O **servidor** carimba o horário das medições; o nó usa NTP só para TLS e logs.
- Falha segura no firmware: relés desligados na primeira linha do `setup()`;
  comandos sempre com duração; duração máxima; descarte de `id_cmd` repetido;
  laço não bloqueante com `millis()`; watchdog; contingência quando o broker
  **ou** `servidor/status` ficar offline.
- Pinos no Wokwi: potenciômetros 34, 35, 32 (ADC1); DHT22 no 4; relés 25, 26, 27;
  botão de reinício no 13. Evitar 0, 2, 5, 12, 15 em saídas.

## Como trabalhar comigo (obrigatório)

Em cada fase do plano:

1. **Explique antes de codar:** o conceito, por que esta abordagem, quais
   alternativas existem e por que não as usamos. Use analogias quando ajudar.
2. **Mostre o plano da fase** (arquivos e ordem) e **espere meu OK**.
3. **Passos pequenos e testáveis.** Depois de cada passo, diga exatamente o que eu
   devo rodar ou clicar e o que devo ver. Espere eu confirmar o resultado.
4. **Explique o código que escreveu**, focando nas partes que eu ainda não
   conheço. Não despeje arquivos enormes sem explicação.
5. **Ações em contas externas** (EMQX, Wokwi, Telegram, GitHub) sou eu que faço:
   me guie passo a passo, não finja que fez.
6. **Fim da fase:** confira o critério "Pronto quando" do plano, faça 2–3
   perguntas para eu checar meu entendimento, sugira a mensagem de commit e
   registre decisões em `docs/DECISOES.md`.
7. Se eu pedir para ir mais rápido, encurte as explicações, mas nunca pule testes
   nem o registro de decisões.

## Regras técnicas

- **Segredos nunca no Git:** `.env`, `firmware/estufa/segredos.h`. Versione apenas
  `.env.example` e `segredos.h.example`. Verifique `git status` antes de commits.
  A CA do EMQX é pública e pode ser versionada.
- **Lógica pura separada de rede e banco:** limiares, previsão, agrupamento,
  sequência e verificações são funções puras com testes `pytest`.
- **Firmware para o Wokwi:** mantenha `sketch.ino`, `diagram.json` e
  `libraries.txt` em `firmware/estufa/`; eu copio para o wokwi.com. Os projetos
  gratuitos do Wokwi são públicos — por isso cada nó tem credencial com ACL mínima.
- **Antes de usar uma API de biblioteca**, confirme na documentação da versão em
  uso; se não tiver certeza, diga e verifique.
- **Teste negativo também conta:** além de "funciona", prove que o que deve ser
  negado é negado (ACL, duplicata, duração excessiva).
- Evidências de testes (prints, logs, consultas) vão para `docs/evidencias/`,
  porque o Grau B pede a **análise** da prova de conceito.

## Comandos úteis (atualize conforme o projeto evoluir)

```bash
docker compose up -d            # sobe InfluxDB, Grafana e o servidor
docker compose logs -f servidor # acompanha o serviço Python
cd servidor && pytest -q        # testes das funções puras
python tools/simulador_no.py --estufa 1   # ESP32 falso para testar o servidor
```
