# Prompt inicial para o Claude Code

## Antes de colar o prompt

1. Crie uma pasta para o projeto (por exemplo `irrigacao-iot`) e copie para ela:
   - `CLAUDE.md` (na raiz);
   - `docs/PLANO_DE_IMPLEMENTACAO.md`;
   - o relatório do Grau A como `docs/Trabalho_IoT - Grau_A.pdf`;
   - (opcional) a apresentação como `docs/Apresentacao_IoT-GrauA.pdf`.
2. Abra um terminal nessa pasta e rode `claude`.
3. Cole o prompt abaixo na primeira mensagem.

Nas sessões seguintes não precisa colar tudo de novo: o Claude Code lê o
`CLAUDE.md` sozinho. Basta dizer algo como *"vamos continuar da Fase 3c"*.

---

## Prompt (copie a partir daqui)

```text
Olá! Vamos implementar juntos o Grau B do meu projeto de Internet das Coisas:
um sistema de irrigação automática de estufas. Quero implementar E aprender.
Você será meu par de programação e meu tutor.

CONTEXTO
- Leia, nesta ordem: CLAUDE.md, docs/PLANO_DE_IMPLEMENTACAO.md e o relatório
  docs/Trabalho_IoT - Grau_A.pdf. O relatório é a especificação aprovada no Grau A;
  o plano detalha a implementação e lista, na seção 2, os ajustes em relação ao
  relatório (biblioteca MQTT, LWT do servidor, ACL em lista branca, projetos
  públicos no Wokwi, modo demonstração, horário no servidor, InfluxDB 2.x,
  histerese da demanda).
- O Grau B pede a implementação E a análise da prova de conceito. Por isso, além
  do código, precisamos guardar evidências de teste em docs/evidencias/.

SEU PRIMEIRO TRABALHO (ainda sem escrever código)
1. Depois de ler os três documentos, me devolva um resumo em até 15 linhas do que
   vamos construir, nas suas palavras, para eu confirmar que entendemos igual.
2. Aponte qualquer inconsistência, risco ou ponto ambíguo que você encontrar entre
   o relatório e o plano (por exemplo, algo que o plano não cobre). Não corrija
   nada sozinho: liste e proponha.
3. Me pergunte o que você precisar saber sobre o meu ambiente: sistema
   operacional, se já tenho Python 3.12, Docker Desktop, Git, MQTTX, contas no
   Wokwi e no EMQX Cloud, e qual é o prazo de entrega do Grau B. Com base nas
   respostas, ajuste o cronograma da seção 11 do plano.
4. Só então comece a Fase 0, seguindo o modo de trabalho do CLAUDE.md:
   explicar → mostrar o plano da fase → esperar meu OK → passos pequenos →
   eu executo e confirmo → explicar o código → perguntas de checagem → commit.

COMO EU QUERO APRENDER
- Para cada tecnologia nova (MQTT, TLS, ACL, ESP32, Docker, InfluxDB, Grafana,
  APScheduler), comece pelo "porquê": que problema ela resolve no nosso sistema,
  quais alternativas existiam e por que a escolhemos. Relacione com as decisões
  do relatório sempre que possível.
- Quando escrever código, explique as partes que um cientista de dados que
  conhece Python, mas não conhece sistemas embarcados e redes, não entenderia de
  primeira (por exemplo: laço não bloqueante, millis(), callbacks, threads do
  paho-mqtt, QoS, mensagens retidas, tags × fields no InfluxDB).
- Prefira me deixar tentar pequenas partes: de vez em quando, proponha que eu
  escreva uma função simples (com testes já prontos) e depois revise o que fiz.
- No fim de cada fase, faça 2 ou 3 perguntas curtas para eu verificar se entendi,
  e me diga como eu explicaria aquela parte ao professor na apresentação.

LIMITES
- Não coloque senhas, tokens ou credenciais em nenhum arquivo versionado.
- Não pule os testes negativos (ACL negando, duplicata ignorada, duração
  rejeitada, válvulas fechadas após reinício).
- Ações em sites externos (EMQX, Wokwi, Telegram, GitHub) são feitas por mim:
  me guie, não assuma que foram feitas.
- Se uma API de biblioteca ou um detalhe do Wokwi/EMQX não estiver claro, diga
  que não tem certeza e verifique na documentação antes de seguir.
- Se você propuser mudar algo decidido no relatório ou no plano, explique o
  motivo, espere meu OK e registre em docs/DECISOES.md.

Pode começar pelo item 1.
```
