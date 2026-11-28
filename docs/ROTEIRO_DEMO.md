# Roteiro da demonstração (Grau B, 30/11/2026)

Apresentação de até **10 minutos**:

- **~7 min de slides** ([`Apresentacao_IoT-GrauB.pptx`](Apresentacao_IoT-GrauB.pptx));
- **~3 min de demonstração ao vivo** do cenário 2: 4 canteiros de 2 estufas
  numa única partida da bomba.

---

## 1. Na véspera

- [ ] **Cronometrar o ensaio:** slides e demonstração, cada um com o seu tempo.
- [ ] **Gravar os prints do plano B** durante o ensaio (seção 5), em
      `docs/evidencias/demo/`.
- [ ] **Conferir o EMQX:** o deployment está ativo e os 3 usuários existem.
      Deployments Serverless parados por muito tempo podem ser suspensos.
- [ ] **Bateria e rede:** carregador na mochila e um plano de rede (celular
      roteando), caso o Wi-Fi da sala bloqueie a porta 8883.

## 2. Checklist de 15 minutos antes

Na ordem:

1. [ ] Abrir o **Docker Desktop** e esperar o motor subir.
2. [ ] Subir o sistema (não usar `-v`, para não apagar o histórico):
   ```powershell
   docker compose up -d
   ```
   ```powershell
   docker compose ps
   ```
   O `influxdb` deve aparecer como **healthy**, e o `grafana` e o `servidor`
   como **Up**.
3. [ ] Deixar o log do servidor aberto num terminal:
   ```powershell
   docker compose logs -f --since 1m servidor
   ```
   Deve aparecer `config publicada (retida)` para as duas estufas.
4. [ ] Abrir as duas estufas no **wokwi.com**, em **duas janelas lado a lado**
      (não em abas: a aba de fundo desacelera e o broker derruba o nó, D31).
      Rodar as duas simulações.
5. [ ] No Serial de cada estufa, confirmar:
   - `MQTT: CONECTADO (TLS com certificado verificado)`;
   - `Config: APLICADA versao ...`;
   - nenhuma linha `Modo: CONTINGENCIA`.
6. [ ] Abrir o **Grafana** (<http://localhost:3000>), no painel
      **Irrigação das estufas**:
   - período **Last 15 minutes**;
   - estufa 1, canteiros **All**;
   - **Nó = ONLINE** e **Leitura há** em verde.
7. [ ] **Potenciômetros no máximo** (θ = 0,50, úmido) nas duas estufas, para nada
      irrigar antes da hora.
8. [ ] **Rodada de aquecimento** (opcional, recomendada): girar o e2c1 para o
      mínimo, esperar a linha `JANELA` no log e anotar o horário dela (**T**). Depois
      voltar o potenciômetro ao máximo.
   - As janelas acontecem a cada 120 s a partir da subida do servidor, então as
     próximas serão em T + 2 min, T + 4 min, e assim por diante.
   - Isso permite começar a demonstração ~30 s antes de uma janela e cortar a
     espera.
9. [ ] Montar as janelas da tela para a apresentação:
   - **PowerPoint**;
   - **Wokwi 1 e Wokwi 2 lado a lado**;
   - **Grafana**;
   - **terminal com o log**.
   Testar o Alt+Tab entre eles.

## 3. A demonstração (~3 min)

| Tempo | Ação | O que dizer | O que aparece |
|---|---|---|---|
| 0:00 | Sair do PowerPoint para as duas janelas do Wokwi | "Duas estufas, cada uma com um ESP32 simulado: os potenciômetros são os sensores de umidade e os LEDs são as válvulas." | LEDs apagados, Serial com leituras a cada 10 s |
| 0:15 | Girar para o **mínimo**: **c1, c2 e c3 da estufa 1** e **c1 da estufa 2** | "Vou secar quatro canteiros de uma vez: três da estufa 1 e um da estufa 2." | Serial: `Demanda c1: theta ... < liga ... -> publicada`; no log, `gravado demanda` |
| 0:30 | Ir ao **Grafana** | "O painel mostra o estado das estufas e a umidade de cada canteiro. A linha tracejada é o θ_liga, calculado pelo FAO-56 conforme a espécie." | θ caindo abaixo das linhas; demandas chegando |
| 0:30–2:00 | Esperar a janela, mostrando o painel | "O servidor não irriga na hora: ele junta as demandas e decide a cada janela, aqui de 2 minutos, para a bomba partir menos." | — |
| janela | Mostrar o **log** | "A janela: dois grupos. O primeiro soma 1.200 + 800 + 1.000 = 3.000 L/h, exatamente a bomba. O e1c3 vai no segundo." | `JANELA ...: 2 grupo(s) [e1c1+e2c1+e1c2 \| e1c3]` |
| +5 s | Voltar ao **Wokwi** | "Os LEDs das duas estufas acendem juntos: uma partida da bomba para as duas." | 3 LEDs acesos (2 na estufa 1, 1 na estufa 2) |
| +22 s | Continuar no Wokwi | "Três segundos antes de o grupo 1 terminar, o segundo grupo abre, para a vazão nunca cair a zero." | LED do e1c3 acende com o do e1c2 ainda aceso |
| fim | Grafana: seção **Válvulas** | "Na linha do tempo e nas anotações dá para ver as duas etapas da mesma janela." | Linha do tempo das válvulas com a sobreposição |
| — | Devolver os **4 potenciômetros ao máximo** | "No Wokwi a água não molha o canteiro, então eu devolvo a umidade à mão." | (evita novas irrigações no fundo) |

> **Os tempos esticam no Wokwi:** 20 s simulados chegaram a levar ~40 s reais
> (D28). Se o tempo apertar, mostre só o grupo 1 abrindo e a anotação da janela,
> e volte aos slides.

## 4. Se algo der errado

| Sintoma | Causa provável | O que fazer na hora |
|---|---|---|
| Serial: `MQTT: FALHOU` ou `conexao PERDIDA`, ou o nó fica OFFLINE | Rede da sala bloqueia a 8883, ou a aba ficou em segundo plano | Trocar para a rede do celular; deixar a janela do Wokwi visível. Se não voltar em 30 s, usar o plano B |
| Nada acontece depois de 2 min | A janela foi adiada (`janela adiada: sem conexao`) ou o servidor caiu | `docker compose ps`; se preciso, `docker compose restart servidor` e usar o plano B enquanto sobe |
| Só uma estufa irriga | A outra estufa está offline | Seguir com a que funciona: o agrupamento aparece igual entre os canteiros da estufa 1 |
| Painel vazio | Período errado ou Grafana parado | Conferir **Last 15 minutes** e a variável estufa; `docker compose ps` |
| Estufa em CONTINGÊNCIA | O nó perdeu o `servidor/status` | É um ótimo momento para explicar a falha segura (slide 5); depois reiniciar o servidor |

## 5. Plano B (sem rede ou sem tempo)

1. **O cenário 2 original continua no banco.** Abra o painel no período do teste
   de 24/11, das 23:39 às 23:45 UTC (20:39 a 20:45 no horário de Brasília):

   <http://localhost:3000/d/irrigacao?from=1795563540000&to=1795563900000&var-estufa=1>

   Troque para `var-estufa=2` para ver o e2c1 na mesma janela. Isso não depende
   de internet: só do Docker local.
2. **Prints gravados no ensaio**, em `docs/evidencias/demo/`:
   - [ ] `01-wokwi-grupo1.png`: as duas estufas com os 3 LEDs do grupo 1 acesos;
   - [ ] `02-wokwi-sobreposicao.png`: o e1c2 e o e1c3 acesos juntos;
   - [ ] `03-log-janela.png`: a linha `JANELA ... 2 grupo(s)` no terminal;
   - [ ] `04-painel-umidade.png`: o θ abaixo do θ_liga nos canteiros;
   - [ ] `05-painel-valvulas.png`: a linha do tempo das válvulas com as duas etapas.
3. **O log em texto**:
   [`evidencias/fase9/02-cenario2-agrupamento-duas-estufas.txt`](evidencias/fase9/02-cenario2-agrupamento-duas-estufas.txt).

## 6. Depois da apresentação

- [ ] Parar as simulações do Wokwi e rodar `docker compose down` (sem `-v`).
- [ ] **Trocar as senhas dos usuários `estufa1`, `estufa2` e `servidor` no EMQX**:
      os projetos do Wokwi são públicos e o `segredos.h` ficou visível (D04).
      Atualizar o `.env` local.
- [ ] Opcional: parar o deployment no EMQX.
