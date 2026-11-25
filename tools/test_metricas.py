"""Testes das contas de tools/metricas.py (sem banco).

    .venv\\Scripts\\python -m pytest tools -q
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from metricas import (bytes_mqtt, entrega_por_seq, latencias_grupo1, resumo,  # noqa: E402
                      trafego_mensal_bytes)


def test_latencia_so_do_primeiro_grupo():
    janelas = {14963030: 1000.0}
    aberturas = [(1000.6, "j14963030-e1c1"), (1001.1, "j14963030-e1c2"),
                 (1022.7, "j14963030-e1c3"),          # grupo 2: agendado 22 s depois
                 (1005.0, "teste-dup-02"),             # teste manual: fora
                 (1003.0, "j99-e1c1")]                 # janela fora do período: fora
    assert [round(x, 1) for x in latencias_grupo1(janelas, aberturas)] == [0.6, 1.1]


def test_resumo():
    r = resumo([1.0, 2.0, 3.0, 4.0, 10.0])
    assert r["n"] == 5 and r["mediana"] == 3.0 and r["maximo"] == 10.0 and r["p95"] == 10.0
    assert resumo([]) == {}


def test_entrega_sem_perdas():
    e = entrega_por_seq([1, 2, 3, 4, 5])
    assert (e.recebidas, e.esperadas, e.perdidas, e.reinicios) == (5, 5, 0, 0)


def test_entrega_com_buraco_e_reinicio():
    # 3 e 4 se perderam; depois o nó reiniciou (seq voltou a 1)
    e = entrega_por_seq([1, 2, 5, 6, 400, 401, 1, 2, 3])
    assert e.reinicios == 1
    # trecho 1: {1,2,5,6,400,401} esperadas 401; trecho 2: {1,2,3} esperadas 3
    assert (e.recebidas, e.esperadas) == (9, 404)


def test_entrega_fora_de_ordem_pequena_nao_e_reinicio():
    # QoS 0 e 1 podem chegar levemente fora de ordem: não é reinício
    e = entrega_por_seq([10, 12, 11, 13])
    assert e.reinicios == 0 and e.perdidas == 0


def test_bytes_mqtt_qos1_tem_puback():
    assert bytes_mqtt("a/b", "{}", 1) - bytes_mqtt("a/b", "{}", 0) == 2 + 4 + 29


def test_trafego_mensal():
    # 500 B por leitura, a cada 300 s, 2 estufas, entrada + saída, 30 dias
    assert trafego_mensal_bytes(500, 300, 2) == 500 * 8640 * 2 * 2
