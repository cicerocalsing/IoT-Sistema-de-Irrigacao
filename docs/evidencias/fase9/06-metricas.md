# Métricas da prova de conceito (desde 2026-11-24T22:49:00Z)

## Latência comando -> válvula aberta (1º grupo de cada janela)

- 35 aberturas: mediana 0.58 s, p95 1.80 s, máximo 2.28 s

## Partidas da bomba

- janelas executadas (= partidas): 24
- irrigações comandadas pelo escalonador: 36
- sem agrupamento seriam 36 partidas; economia de 33%

## Entrega de mensagens ao banco (pelo seq de cada nó)

- estufa 1: 940 de 941 numeradas (99.9%), 1 faltando, 2 reinício(s)
- estufa 2: 197 de 197 numeradas (100.0%), 0 faltando, 0 reinício(s)

## Tráfego estimado no EMQX (2 estufas, nó -> broker -> servidor)

- uma leitura (telemetria + 3 umidades): ~430 B no fio, com TLS
- modo demo (10 s): ~446 MB/mês (45% da cota gratuita de 1 GB)
- modo real (300 s): ~15 MB/mês (1% da cota gratuita de 1 GB)
- minutos de sessão: 3 clientes x 43.200 min/mês = 129.600 (13% de 1 milhão)

## Notas de interpretação

- Período: 24/11 22:49Z (subida do servidor) até ~25/11 00:30Z, com as duas
  estufas no Wokwi e os cenários 2, 6, 7, 8, 9 e 10 executados no meio.
- Latência medida do instante da janela (publicação do comando) até a
  GRAVAÇÃO do status "aberta": inclui o caminho servidor -> EMQX (AWS
  us-east-1) -> Wokwi -> EMQX -> servidor. Os máximos (~2 s) coincidem com a
  simulação desacelerada (D31).
- "Economia de partidas" é contra o cenário sem agrupamento (uma partida por
  irrigação). Com os canteiros "fora de fase" (D36) a economia cai; com
  demandas simultâneas (cenário 2) chega a 75% (4 canteiros, 1 partida).
- O seq que faltou na estufa 1 é o 188: o status "aberta" do c3
  (j14963048-e1c3) que FALHOU ao publicar no instante da queda de 00:17Z
  (ver 05-negativos-mqttx.txt). O "fechada" seguinte nem foi tentado (sem
  conexão o nó não publica). Ou seja: a métrica pelo seq mede perdas de
  mensagens TENTADAS, não o tempo fora do ar.
- Os 2 reinícios da estufa 1: a subida do Wokwi às 23:34Z e o botão do
  cenário 7 às 00:04Z (o seq caiu nos dois; o uptime_s só caiu no primeiro).
- Tráfego: estimativa por mensagem (tópico + payload + cabeçalho MQTT + ~29 B
  de TLS + PUBACK no QoS 1), contando entrada (nó) e saída (servidor). Não
  inclui o MQTTX nem o keep alive (PINGREQ de 2 B a cada 60 s, desprezível).
