"""Limiares FAO-56 e a mensagem de config de cada nó (funções PURAS).

theta_liga = theta_CC - p * (theta_CC - theta_PM)     (relatório do Grau A)
theta_emerg = theta_liga - folga_emergencia           (contingência do nó)

Puras = sem rede, sem banco, sem relógio: a mesma entrada dá sempre a
mesma saída. Por isso são fáceis de testar com pytest.
"""

from __future__ import annotations

from .configuracao import Configuracao, Estufa
from .ingestao import Registro

CASAS = 3   # o contrato usa theta com 3 casas decimais


def theta_liga(p: float, theta_cc: float, theta_pm: float) -> float:
    """Umidade em que o canteiro passa a pedir água."""
    if not 0 <= p <= 1:
        raise ValueError(f"p deve estar entre 0 e 1, veio {p}")
    if theta_pm >= theta_cc:
        raise ValueError("theta_pm deve ser menor que theta_cc")
    # round: 0.40 - 0.3*0.28 dá 0.31600000000000006 em ponto flutuante
    return round(theta_cc - p * (theta_cc - theta_pm), CASAS)


def theta_emerg(liga: float, folga: float) -> float:
    """Umidade abaixo da qual o nó irriga sozinho em contingência."""
    return round(max(0.0, liga - folga), CASAS)


def montar_config_no(cfg: Configuracao, estufa: Estufa, versao: int) -> dict:
    """Mensagem do tópico estufa/{e}/config (contrato 4.6)."""
    t = cfg.tempos
    canteiros = []
    for c in estufa.canteiros:
        perfil = cfg.perfis[c.perfil]
        liga = theta_liga(perfil.p, cfg.solo.theta_cc, cfg.solo.theta_pm)
        canteiros.append({
            "c": c.c,
            "perfil": c.perfil,
            "theta_liga": liga,
            "theta_emerg": theta_emerg(liga, cfg.solo.folga_emergencia),
            "tempo_irrigacao_s": perfil.tempo_irrigacao_s,
            "raw_seco": cfg.calibracao.raw_seco,
            "raw_molhado": cfg.calibracao.raw_molhado,
            "theta_seco": cfg.calibracao.theta_seco,
            "theta_molhado": cfg.calibracao.theta_molhado,
        })
    return {
        "versao": versao,
        "intervalo_leitura_s": t["leitura_s"],
        "intervalo_pos_irrigacao_s": t["intervalo_pos_irrigacao_s"],
        "duracao_pos_irrigacao_s": t["duracao_pos_irrigacao_s"],
        "reenvio_demanda_s": t["reenvio_demanda_s"],
        "espera_pos_irrigacao_s": t["espera_pos_irrigacao_s"],
        "duracao_max_s": t["duracao_max_s"],
        "offline_para_contingencia_s": t["offline_para_contingencia_s"],
        "canteiros": canteiros,
    }


def registros_limiares(cfg: Configuracao, versao: int) -> list[Registro]:
    """Um ponto `limiar` por canteiro, para o Grafana desenhar as linhas de
    theta_liga e theta_emerg no gráfico de umidade (Fase 8).

    Sai da MESMA função que monta a config dos nós: o gráfico mostra
    exatamente os limiares que os nós estão usando.
    Tags = só estufa e canteiro. O perfil vai como field: se ele mudar no
    YAML, continua sendo a mesma série (e last() pega o valor novo).
    """
    registros = []
    for estufa in cfg.estufas:
        for c in montar_config_no(cfg, estufa, versao)["canteiros"]:
            registros.append(Registro("limiar", {"estufa": str(estufa.id), "canteiro": str(c["c"])}, {
                "theta_liga": float(c["theta_liga"]),
                "theta_emerg": float(c["theta_emerg"]),
                "perfil": c["perfil"],
                "versao_config": versao,
            }))
    return registros
