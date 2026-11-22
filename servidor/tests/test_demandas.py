"""Testes do quadro de demandas e da conversão demanda -> pedido."""

import threading
from pathlib import Path

import pytest

from app.configuracao import carregar_config
from app.demandas import Demanda, QuadroDeDemandas, para_pedidos
from app.escalonador import formar_grupos

YAML = Path(__file__).resolve().parents[1] / "config" / "estufas.yaml"


def demanda(e, c, deficit=0.1, em=1000.0):
    return Demanda(estufa=e, canteiro=c, theta=0.2, theta_liga=0.2 + deficit,
                   deficit=deficit, recebida_em=em)


@pytest.fixture
def cfg():
    return carregar_config(YAML)   # modo demo


# --- quadro -----------------------------------------------------------------

def test_demanda_nova_do_mesmo_canteiro_substitui_a_antiga():
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 2, deficit=0.05, em=1000))
    q.registrar(demanda(1, 2, deficit=0.09, em=1060))   # reenvio, mais seco
    ativas = q.ativas(agora=1070)
    assert len(ativas) == 1 and ativas[0].deficit == 0.09


def test_demanda_vencida_sai_do_quadro():
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 1, em=1000))
    q.registrar(demanda(1, 2, em=1100))
    assert [d.canteiro for d in q.ativas(agora=1120)] == [1, 2]   # 120 s: ainda vale
    assert [d.canteiro for d in q.ativas(agora=1121)] == [2]      # 121 s: c1 venceu
    assert len(q) == 1                                            # e foi apagada


def test_reenvio_mantem_a_demanda_viva():
    q = QuadroDeDemandas(validade_s=120)
    for t in (1000, 1060, 1120, 1180):   # o nó reenvia a cada 60 s
        q.registrar(demanda(1, 1, em=t))
    assert len(q.ativas(agora=1290)) == 1   # 110 s após o último reenvio


def test_retirar_depois_de_escalonar():
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 1))
    q.registrar(demanda(2, 3))
    q.retirar([(1, 1), (9, 9)])           # (9, 9) não existe: não pode dar erro
    assert [(d.estufa, d.canteiro) for d in q.ativas(agora=1000)] == [(2, 3)]


def test_reenvio_durante_a_reserva_e_ignorado():
    # Achado do teste real: o c3 reenviou a demanda enquanto esperava o grupo 2
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 3, em=1000))
    q.reservar((1, 3), ate=1100)                         # escalonado na janela
    assert q.registrar(demanda(1, 3, em=1016)) is False   # reenvio velho
    assert q.ativas(agora=1050) == []                     # não volta a ser irrigado


def test_valvula_fechou_libera_o_canteiro():
    q = QuadroDeDemandas(validade_s=120)
    q.reservar((1, 3), ate=1100)
    q.liberar((1, 3))                                      # status "fechada" chegou
    assert q.registrar(demanda(1, 3, em=1060)) is True
    assert len(q.ativas(agora=1060)) == 1


def test_reserva_vence_se_o_status_se_perder():
    q = QuadroDeDemandas(validade_s=120)
    q.reservar((1, 3), ate=1100)
    q.ativas(agora=1101)                                  # passou do prazo
    assert not q.reservado((1, 3))
    assert q.registrar(demanda(1, 3, em=1102)) is True


def test_reserva_de_um_canteiro_nao_afeta_os_outros():
    q = QuadroDeDemandas(validade_s=120)
    q.reservar((1, 3), ate=1100)
    assert q.registrar(demanda(1, 2, em=1010)) is True
    assert q.registrar(demanda(2, 3, em=1010)) is True


def test_canteiro_que_volta_a_ficar_umido_cancela_a_demanda():
    # Achado do teste real (19:48): c1 subiu para 0.500 e foi irrigado mesmo assim
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 1, deficit=0.266))           # theta_liga = 0.2 + 0.266 = 0.466
    cancelada = q.observar_umidade((1, 1), theta=0.500)
    assert cancelada is not None and cancelada.canteiro == 1
    assert q.ativas(agora=1000) == []


def test_umidade_ainda_abaixo_do_liga_mantem_a_demanda():
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 1, deficit=0.1))             # theta_liga = 0.3
    assert q.observar_umidade((1, 1), theta=0.29) is None
    assert len(q.ativas(agora=1000)) == 1


def test_umidade_de_um_canteiro_nao_cancela_outro():
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 1, deficit=0.1))
    assert q.observar_umidade((1, 2), theta=0.5) is None   # c2 nem tinha demanda
    assert q.observar_umidade((2, 1), theta=0.5) is None   # outra estufa
    assert len(q.ativas(agora=1000)) == 1


def test_validade_invalida_e_recusada():
    with pytest.raises(ValueError):
        QuadroDeDemandas(validade_s=0)


def test_duas_threads_registrando_ao_mesmo_tempo():
    q = QuadroDeDemandas(validade_s=120)

    def registrar_muitas(estufa):
        for i in range(2000):
            q.registrar(demanda(estufa, 1 + i % 3, em=1000 + i * 0.001))

    threads = [threading.Thread(target=registrar_muitas, args=(e,)) for e in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(q) == 6   # 2 estufas x 3 canteiros, nada perdido nem duplicado


# --- conversão para pedidos -------------------------------------------------

def test_pedido_leva_vazao_e_tempo_do_yaml(cfg):
    pedidos, avisos = para_pedidos([demanda(1, 2, deficit=0.047)], cfg)
    assert avisos == []
    p = pedidos[0]
    assert (p.vazao_lh, p.tempo_s, p.deficit) == (1000, 25, 0.047)   # tagete, perfil media, demo


def test_estufa_ou_canteiro_fora_do_yaml_vira_aviso(cfg):
    pedidos, avisos = para_pedidos([demanda(9, 1), demanda(1, 3)], cfg)
    assert [(p.estufa, p.canteiro) for p in pedidos] == [(1, 3)]
    assert len(avisos) == 1 and "estufa 9" in avisos[0]


def test_do_quadro_aos_grupos_com_o_yaml_real(cfg):
    # Estufa 1 inteira seca: 1200 + 1000 + 900 = 3100 > 3000 -> 2 grupos
    q = QuadroDeDemandas(validade_s=120)
    q.registrar(demanda(1, 1, deficit=0.266))
    q.registrar(demanda(1, 2, deficit=0.181))
    q.registrar(demanda(1, 3, deficit=0.063))
    pedidos, _ = para_pedidos(q.ativas(agora=1000), cfg)
    grupos = formar_grupos(pedidos, cfg.bomba.capacidade_lh)
    assert [[(p.canteiro, p.vazao_lh) for p in g] for g in grupos] == [[(1, 1200), (2, 1000)], [(3, 900)]]
