"""Testes da janela com FALSOS no lugar do MQTT, do InfluxDB e do relógio."""

import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.agenda import Janelas
from app.configuracao import carregar_config
from app.demandas import Demanda, QuadroDeDemandas
from app.escalonador import registro_da_janela, planejar_sequencia, formar_grupos, Pedido

YAML = Path(__file__).resolve().parents[1] / "config" / "estufas.yaml"
# 22/11/2026 15:00 em Brasília, em segundos Unix
AGORA = datetime(2026, 11, 22, 15, 0, tzinfo=ZoneInfo("America/Sao_Paulo")).timestamp()


class Mundo:
    """Anota tudo o que a janela pediu para fazer no mundo real."""

    def __init__(self, conectado=True):
        self.publicados, self.gravados, self.agendados = [], [], []
        self.esta_conectado = conectado

    def publicar(self, topico, texto):
        self.publicados.append((topico, json.loads(texto)))

    def gravar(self, registros):
        self.gravados.extend(registros)

    def agendar(self, atraso_s, funcao, argumentos):
        self.agendados.append((atraso_s, funcao, argumentos))

    def rodar_agendados(self):
        for _, funcao, argumentos in self.agendados:
            funcao(*argumentos)


def montar(cfg, mundo, agora=AGORA):
    quadro = QuadroDeDemandas(validade_s=120)
    janelas = Janelas(cfg, quadro, mundo.publicar, mundo.gravar, mundo.agendar,
                      conectado=lambda: mundo.esta_conectado, relogio=lambda: agora)
    return quadro, janelas


def secar(quadro, *canteiros, em=AGORA - 5):
    deficits = {1: 0.266, 2: 0.181, 3: 0.063}
    for c in canteiros:
        quadro.registrar(Demanda(1, c, 0.05, 0.3, deficits[c], em))


@pytest.fixture
def cfg():
    return carregar_config(YAML)   # demo: janela 00:00-23:59, bomba 3000, sobreposicao 3


def test_estufa_seca_dois_grupos_em_sequencia(cfg):
    mundo = Mundo()
    quadro, janelas = montar(cfg, mundo)
    secar(quadro, 1, 2, 3)

    janelas.executar()

    # 1º grupo publicado na hora; o 2º agendado para 25 - 3 = 22 s depois
    assert [t for t, _ in mundo.publicados] == ["estufa/1/canteiro/1/valvula", "estufa/1/canteiro/2/valvula"]
    assert [a for a, _, _ in mundo.agendados] == [22]
    mundo.rodar_agendados()
    topico, payload = mundo.publicados[-1]
    assert topico == "estufa/1/canteiro/3/valvula"
    assert payload["acao"] == "abrir" and payload["duracao_s"] == 30
    assert payload["id_cmd"].startswith("j") and payload["id_cmd"].endswith("-e1c3")
    # Uma janela = um ponto no banco
    (janela,) = mundo.gravados
    assert janela.measurement == "janela"
    assert janela.campos["plano"] == "e1c1+e1c2 | e1c3"
    assert len(quadro) == 0   # escalonadas: saíram do quadro


def test_reenvio_enquanto_o_grupo_2_espera_nao_irriga_de_novo(cfg):
    # Reprodução do achado do teste real (19:37): o c3 reenviou a demanda
    # 16 s depois da janela, antes de a válvula dele abrir.
    mundo = Mundo()
    quadro, janelas = montar(cfg, mundo)
    secar(quadro, 1, 2, 3)
    janelas.executar()
    assert quadro.registrar(Demanda(1, 3, 0.05, 0.204, 0.154, AGORA + 16)) is False

    janelas_seguinte = Janelas(cfg, quadro, mundo.publicar, mundo.gravar, mundo.agendar,
                               conectado=lambda: True, relogio=lambda: AGORA + 120)
    assert janelas_seguinte.executar() == []   # nada de irrigar o c3 duas vezes


class Relogio:
    """Relógio falso que o teste avança à mão."""

    def __init__(self, agora=AGORA):
        self.agora = agora

    def __call__(self):
        return self.agora


def test_bomba_ocupada_pula_a_janela_e_guarda_as_demandas(cfg):
    # Janela de 30 s (demo rápida, D40) com um plano de 52 s: a janela
    # seguinte NÃO pode abrir um grupo novo enquanto o e1c3 (900 L/h) ainda
    # usa a bomba, senão a vazão passaria de 3000 L/h.
    mundo, relogio = Mundo(), Relogio()
    quadro = QuadroDeDemandas(validade_s=120)
    janelas = Janelas(cfg, quadro, mundo.publicar, mundo.gravar, mundo.agendar,
                      conectado=lambda: True, relogio=relogio)
    secar(quadro, 1, 2, 3)
    janelas.executar()                                   # plano de 52 s
    publicados_antes = len(mundo.publicados)

    quadro.registrar(Demanda(2, 1, 0.05, 0.316, 0.266, AGORA + 20))   # e2c1 secou depois
    relogio.agora = AGORA + 30
    assert janelas.executar() == []                      # bomba ainda ocupada
    assert len(mundo.publicados) == publicados_antes and len(mundo.gravados) == 1
    assert len(quadro) == 1                              # o e2c1 espera no quadro

    relogio.agora = AGORA + 60                           # plano terminou em AGORA + 52
    comandos = janelas.executar()
    assert [c.topico for c in comandos] == ["estufa/2/canteiro/1/valvula"]


def test_bomba_livre_exatamente_no_fim_do_plano(cfg):
    mundo, relogio = Mundo(), Relogio()
    quadro = QuadroDeDemandas(validade_s=120)
    janelas = Janelas(cfg, quadro, mundo.publicar, mundo.gravar, mundo.agendar,
                      conectado=lambda: True, relogio=relogio)
    secar(quadro, 1)                                     # um grupo só: 20 s
    janelas.executar()
    quadro.registrar(Demanda(2, 1, 0.05, 0.316, 0.266, AGORA + 10))
    relogio.agora = AGORA + 20                           # limite incluso: já pode
    assert len(janelas.executar()) == 1


def test_sem_demandas_nao_faz_nada(cfg):
    mundo = Mundo()
    _, janelas = montar(cfg, mundo)
    assert janelas.executar() == []
    assert mundo.publicados == mundo.gravados == mundo.agendados == []


def test_sem_broker_adia_e_mantem_as_demandas(cfg):
    mundo = Mundo(conectado=False)
    quadro, janelas = montar(cfg, mundo)
    secar(quadro, 1)
    assert janelas.executar() == []
    assert mundo.publicados == [] and mundo.gravados == []
    assert len(quadro) == 1   # continua esperando a próxima janela


def test_fora_do_horario_no_modo_real_nao_irriga(cfg):
    real = replace(cfg, tempos={**cfg.tempos, "janela_inicio": "07:00", "janela_fim": "18:00"})
    noite = datetime(2026, 11, 22, 22, 0, tzinfo=ZoneInfo("America/Sao_Paulo")).timestamp()
    mundo = Mundo()
    quadro, janelas = montar(real, mundo, agora=noite)
    secar(quadro, 1, em=noite - 5)
    assert janelas.executar() == []
    assert mundo.publicados == []


def test_demanda_de_estufa_desconhecida_nao_vira_comando(cfg):
    mundo = Mundo()
    quadro, janelas = montar(cfg, mundo)
    quadro.registrar(Demanda(9, 1, 0.05, 0.3, 0.25, AGORA))
    assert janelas.executar() == []
    assert mundo.publicados == [] and len(quadro) == 0   # descartada, não fica presa


def test_registro_da_janela():
    p = lambda c, v, t: Pedido(1, c, 0.1, v, t)
    etapas = planejar_sequencia(formar_grupos([p(1, 1200, 20), p(2, 1000, 25), p(3, 900, 30)], 3000), 3)
    r = registro_da_janela(14961451, etapas)
    assert r.campos == {"numero": 14961451, "grupos": 2, "canteiros": 3, "duracao_s": 52.0,
                        "vazao_max_lh": 2200.0, "plano": "e1c1+e1c2 | e1c3"}
