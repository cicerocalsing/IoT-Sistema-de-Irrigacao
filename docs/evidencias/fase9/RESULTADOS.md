# Resultados dos testes de ponta a ponta (Fase 9)

Roteiro: seção 9.1 do `docs/PLANO_DE_IMPLEMENTACAO.md`. Versão reduzida da
D29 (cenários 3 e 4 são extras não implementados). Sistema completo: 2 nós no
Wokwi (ESP32, MQTT/TLS), EMQX Cloud Serverless, servidor Python + InfluxDB +
Grafana no Docker.

| # | Cenário | Esperado | Obtido | Evidência |
|---|---|---|---|---|
| 1 | Irrigação normal | demanda → janela → LED pelo tempo do perfil → `fechada` | ✅ e1c1 20 s, e1c2 25 s, e1c3 30 s; `aberta_s` = tempo do perfil | fase6/01, fase9/02 |
| 2 | Agrupamento | soma > 3.000 L/h → 2 grupos com sobreposição; 1 janela = 1 partida | ✅ `[e1c1+e2c1+e1c2 \| e1c3]` = exemplo do relatório (3.000 + 900), duas estufas na mesma partida | fase9/02 |
| 3 | Antecipação | incluído sem demanda | ✖ não implementado (extra 3 da D29) | — |
| 4 | Irrigação sem efeito | alerta | ✖ não implementado (extra 1 da D29); o painel mostra o ciclo repetindo | fase6/03 |
| 5 | Queda do servidor | `servidor/status = offline` → contingência após 30 s | ✅ só o canteiro abaixo de θ_emerg irrigou; voltou ao NORMAL com o servidor | fase5/04 |
| 6 | Queda do nó | `estufa/{e}/status = offline` (LWT) → painel | ✅ offline ~109 s após o último pacote (keep alive 60 s); painel OFFLINE | fase9/03, fase9/05 |
| 7 | Reinício durante irrigação | LEDs apagados após o boot | ✅ no nó; ⚠️ "aberto fantasma" no painel e c2 atrasado ~3,5 min pela reserva | fase3/10, fase9/04 |
| 8 | Comando duplicado | ignorado | ✅ 2 publicações de `teste-dup-02`, 1 abertura, nenhuma mensagem extra | fase3/08, fase9/05 |
| 9 | Duração excessiva | `rejeitado` | ✅ `duracao_invalida` gravado no InfluxDB | fase3/08, fase9/05 |
| 10 | ACL | `estufa2` não comanda a estufa 1 | ✅ publicação recusada pelo broker (não chegou nem à assinatura `estufa/#`) | fase1/08, fase9/05 |

**Resultado:** 8 de 8 cenários da versão principal com o comportamento
esperado; 2 com ressalvas documentadas (6: latência de detecção; 7: estado
fantasma no servidor).

## Métricas (seção 9.2) — `tools/metricas.py`

Ver `06-metricas.md`. Resumo do período de 24–25/11:

- Latência comando → válvula aberta: mediana ~0,6 s, p95 ~1,8 s.
- 24 janelas para 36 irrigações (33% menos partidas); 75% no cenário 2.
- Entrega ao banco: 99,9% (estufa 1, 1 mensagem perdida na queda) e 100% (estufa 2).
- Tráfego: ~15 MB/mês no modo real (1% da cota gratuita do EMQX); ~446 MB/mês no demo.

## Achados não previstos (para a análise)

1. Irrigação dupla por reenvio durante a espera do grupo 2 → reserva (D36).
2. Irrigação de canteiro já úmido por demanda velha → cancelamento por umidade (D36).
3. Dados perdidos com o servidor parado (sessão limpa) e status perdidos com o
   nó sem broker (sem fila de eventos) — D35 e fase9/05.
4. Detecção de reinício da D17 falharia no Wokwi (`uptime_s` não zera) —
   uma regra só pelo `seq` funcionaria (fase9/04).
5. A simulação desacelera fora de foco e derruba a conexão (D31): a
   demonstração precisa das janelas lado a lado.
