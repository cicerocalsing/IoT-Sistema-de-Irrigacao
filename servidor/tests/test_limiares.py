"""Testes dos limiares FAO-56 e da mensagem de config (contrato 4.6)."""

from pathlib import Path

import pytest

from app.configuracao import carregar_config
from app.limiares import montar_config_no, theta_emerg, theta_liga

YAML = Path(__file__).resolve().parents[1] / "config" / "estufas.yaml"


@pytest.mark.parametrize("p, esperado", [(0.3, 0.316), (0.5, 0.260), (0.7, 0.204)])
def test_theta_liga_valores_do_relatorio(p, esperado):
    assert theta_liga(p, 0.40, 0.12) == esperado


def test_theta_liga_extremos():
    assert theta_liga(0.0, 0.40, 0.12) == 0.40   # p = 0: irriga logo abaixo da capacidade de campo
    assert theta_liga(1.0, 0.40, 0.12) == 0.12   # p = 1: só no ponto de murcha


@pytest.mark.parametrize("p", [-0.1, 1.1])
def test_theta_liga_recusa_p_fora_de_0_a_1(p):
    with pytest.raises(ValueError):
        theta_liga(p, 0.40, 0.12)


def test_theta_liga_recusa_pm_maior_que_cc():
    with pytest.raises(ValueError):
        theta_liga(0.5, 0.12, 0.40)


def test_theta_emerg_subtrai_folga_e_nao_fica_negativo():
    assert theta_emerg(0.316, 0.05) == 0.266
    assert theta_emerg(0.03, 0.05) == 0.0


def test_config_no_da_estufa_1_bate_com_o_contrato():
    cfg = carregar_config(YAML)
    msg = montar_config_no(cfg, cfg.estufa(1), versao=1795000000)

    assert msg["versao"] == 1795000000
    assert msg["intervalo_leitura_s"] == 10          # modo demo
    assert msg["duracao_max_s"] == 60
    assert [c["c"] for c in msg["canteiros"]] == [1, 2, 3]
    assert [c["theta_liga"] for c in msg["canteiros"]] == [0.316, 0.260, 0.204]
    assert [c["theta_emerg"] for c in msg["canteiros"]] == [0.266, 0.210, 0.154]
    assert [c["tempo_irrigacao_s"] for c in msg["canteiros"]] == [20, 25, 30]

    # As mesmas regras que o firmware usa para aceitar a config (D33/etapa 3.4)
    for c in msg["canteiros"]:
        assert c["theta_emerg"] < c["theta_liga"]
        assert 1 <= c["tempo_irrigacao_s"] <= msg["duracao_max_s"]
        assert c["raw_seco"] != c["raw_molhado"]


def test_config_no_da_estufa_2_usa_os_perfis_dela():
    cfg = carregar_config(YAML)
    msg = montar_config_no(cfg, cfg.estufa(2), versao=1)
    # estufa 2: alta, media, alta
    assert [c["theta_liga"] for c in msg["canteiros"]] == [0.316, 0.260, 0.316]


def test_registros_limiares_um_por_canteiro_com_os_valores_da_config():
    from app.limiares import registros_limiares
    cfg = carregar_config(YAML)
    regs = registros_limiares(cfg, versao=7)
    assert len(regs) == 6   # 2 estufas x 3 canteiros
    e1c1 = regs[0]
    assert e1c1.measurement == "limiar"
    assert e1c1.tags == {"estufa": "1", "canteiro": "1"}   # perfil NÃO é tag
    assert e1c1.campos == {"theta_liga": 0.316, "theta_emerg": 0.266, "perfil": "alta", "versao_config": 7}
    # estufa 2, canteiro 3 é perfil "alta" (não "baixa" como na estufa 1)
    assert regs[5].tags == {"estufa": "2", "canteiro": "3"} and regs[5].campos["theta_liga"] == 0.316


def test_limiares_sempre_float_mesmo_com_valor_redondo():
    from dataclasses import replace
    from app.limiares import registros_limiares
    cfg = carregar_config(YAML)
    # p = 0 -> theta_liga = theta_cc = 0.4; folga 0.4 -> theta_emerg = 0 (int em Python seria 0)
    cfg = replace(cfg, perfis={k: replace(v, p=0.0) for k, v in cfg.perfis.items()},
                  solo=replace(cfg.solo, folga_emergencia=0.4))
    for r in registros_limiares(cfg, versao=1):
        assert isinstance(r.campos["theta_liga"], float) and isinstance(r.campos["theta_emerg"], float)
