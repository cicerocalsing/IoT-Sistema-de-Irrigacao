"""Testes do escalonador (núcleo puro): grupos, sequência, comandos, horário."""

from datetime import time

import pytest

from app.escalonador import (
    Pedido, dentro_do_horario, duracao_total, formar_grupos, id_comando,
    ler_hora, montar_comandos, numero_da_janela, ordenar_por_urgencia,
    planejar_sequencia,
)


def pedido(e, c, deficit, vazao, tempo=20):
    return Pedido(estufa=e, canteiro=c, deficit=deficit, vazao_lh=vazao, tempo_s=tempo)


def vazoes(grupos):
    return [[p.vazao_lh for p in g] for g in grupos]


# --- urgência ---------------------------------------------------------------

def test_maior_deficit_primeiro_e_empate_deterministico():
    a, b, c = pedido(2, 1, 0.10, 800), pedido(1, 3, 0.20, 900), pedido(1, 1, 0.10, 1200)
    ordem = ordenar_por_urgencia([a, b, c])
    assert ordem == [b, c, a]   # 0.20 primeiro; empate em 0.10 -> estufa 1 antes da 2


# --- first-fit --------------------------------------------------------------

def test_exemplo_do_relatorio():
    # Capacidade 3000; vazões 1200, 1000, 900, 800 (em ordem de urgência).
    # 1200 -> G1; 1000 -> G1 (2200); 900 não cabe (3100) -> G2; 800 -> G1 (3000)
    pedidos = [pedido(1, 1, 0.30, 1200), pedido(1, 2, 0.25, 1000),
               pedido(1, 3, 0.20, 900), pedido(2, 1, 0.15, 800)]
    assert vazoes(formar_grupos(pedidos, 3000)) == [[1200, 1000, 800], [900]]


def test_soma_exatamente_igual_a_capacidade_cabe():
    grupos = formar_grupos([pedido(1, 1, 0.2, 2000), pedido(1, 2, 0.1, 1000)], 3000)
    assert len(grupos) == 1


def test_estufa_1_inteira_seca_vira_dois_grupos():
    # Cenário do teste no Wokwi (6.4): 1200 + 1000 + 900 = 3100 > 3000
    pedidos = [pedido(1, 1, 0.27, 1200), pedido(1, 2, 0.18, 1000), pedido(1, 3, 0.06, 900)]
    assert vazoes(formar_grupos(pedidos, 3000)) == [[1200, 1000], [900]]


def test_sem_pedidos_sem_grupos():
    assert formar_grupos([], 3000) == []


def test_vazao_maior_que_a_bomba_e_recusada():
    with pytest.raises(ValueError, match="vazao"):
        formar_grupos([pedido(1, 1, 0.2, 3500)], 3000)


# --- sequência --------------------------------------------------------------

def test_sequencia_com_sobreposicao():
    g1 = [pedido(1, 1, 0.3, 1200, tempo=20), pedido(1, 2, 0.2, 1000, tempo=25)]
    g2 = [pedido(1, 3, 0.1, 900, tempo=30)]
    etapas = planejar_sequencia([g1, g2], sobreposicao_s=3)
    assert [(e.inicio_s, e.duracao_s) for e in etapas] == [(0, 25), (22, 30)]   # 25 - 3 = 22
    assert etapas[0].vazao_lh == 2200
    assert duracao_total(etapas) == 52


def test_sobreposicao_maior_que_o_grupo_e_recusada():
    with pytest.raises(ValueError, match="sobreposicao"):
        planejar_sequencia([[pedido(1, 1, 0.1, 900, tempo=3)]], sobreposicao_s=3)


def test_sobreposicao_negativa_e_recusada():
    with pytest.raises(ValueError):
        planejar_sequencia([[pedido(1, 1, 0.1, 900)]], sobreposicao_s=-1)


def test_janela_vazia_dura_zero():
    assert duracao_total(planejar_sequencia([], 3)) == 0


# --- comandos ---------------------------------------------------------------

def test_comandos_um_por_canteiro_no_inicio_da_sua_etapa():
    g1 = [pedido(1, 1, 0.3, 1200, tempo=20), pedido(2, 1, 0.2, 800, tempo=20)]
    g2 = [pedido(1, 3, 0.1, 900, tempo=30)]
    cmds = montar_comandos(planejar_sequencia([g1, g2], 3), janela=14961451)
    assert [(c.atraso_s, c.topico) for c in cmds] == [
        (0, "estufa/1/canteiro/1/valvula"),
        (0, "estufa/2/canteiro/1/valvula"),
        (17, "estufa/1/canteiro/3/valvula"),
    ]
    assert cmds[2].payload == {"id_cmd": "j14961451-e1c3", "acao": "abrir", "duracao_s": 30}


def test_numero_da_janela_vem_do_relogio():
    # Mesma janela de 120 s -> mesmo número; a seguinte -> número + 1
    assert numero_da_janela(1_795_374_546, 120) == numero_da_janela(1_795_374_559, 120)
    assert numero_da_janela(1_795_374_546 + 120, 120) == numero_da_janela(1_795_374_546, 120) + 1


def test_id_cmd_nao_se_repete_apos_reinicio_do_servidor():
    # Dois servidores (antes e depois de reiniciar) em horários diferentes
    antes = id_comando(numero_da_janela(1_795_374_000, 120), 1, 2)
    depois = id_comando(numero_da_janela(1_795_374_600, 120), 1, 2)
    assert antes != depois


def test_id_cmd_longo_demais_e_recusado():
    with pytest.raises(ValueError, match="id_cmd"):
        id_comando(10**30, 1, 1)


# --- horário ----------------------------------------------------------------

@pytest.mark.parametrize("agora, esperado", [
    ("06:59", False), ("07:00", True), ("12:30", True), ("18:00", True), ("18:01", False),
])
def test_horario_do_modo_real(agora, esperado):
    assert dentro_do_horario(ler_hora(agora), ler_hora("07:00"), ler_hora("18:00")) is esperado


@pytest.mark.parametrize("agora, esperado", [("23:00", True), ("03:00", True), ("12:00", False)])
def test_horario_que_atravessa_a_meia_noite(agora, esperado):
    assert dentro_do_horario(ler_hora(agora), time(22, 0), time(6, 0)) is esperado


def test_hora_mal_escrita_e_recusada():
    with pytest.raises(ValueError):
        ler_hora("7h")
