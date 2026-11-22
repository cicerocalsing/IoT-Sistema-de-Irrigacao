"""Testes da carga do estufas.yaml: o que é válido passa, o que não é é recusado."""

import copy
from pathlib import Path

import pytest
import yaml

from app.configuracao import ErroConfiguracao, carregar_config, montar_config

YAML = Path(__file__).resolve().parents[1] / "config" / "estufas.yaml"


@pytest.fixture
def dados():
    """Cópia do YAML real como dicionário, para cada teste estragar à vontade."""
    return copy.deepcopy(yaml.safe_load(YAML.read_text(encoding="utf-8")))


def test_yaml_do_projeto_carrega():
    cfg = carregar_config(YAML)
    assert cfg.modo == "demo"
    assert [e.id for e in cfg.estufas] == [1, 2]
    assert cfg.tempos["leitura_s"] == 10
    assert cfg.perfis["alta"].tempo_irrigacao_s == 20      # valor do modo demo
    assert cfg.bomba.capacidade_lh == 3000


def test_modo_real_escolhe_os_tempos_reais(dados):
    dados["modo"] = "real"
    cfg = montar_config(dados)
    assert cfg.tempos["leitura_s"] == 300
    assert cfg.perfis["alta"].tempo_irrigacao_s == 120


# --- Testes negativos: cada um estraga uma coisa e espera a recusa ---------

def test_recusa_modo_desconhecido(dados):
    dados["modo"] = "turbo"
    with pytest.raises(ErroConfiguracao, match="modo"):
        montar_config(dados)


def test_recusa_perfil_inexistente(dados):
    dados["estufas"][0]["canteiros"][0]["perfil"] = "altissima"
    with pytest.raises(ErroConfiguracao, match="altissima"):
        montar_config(dados)


def test_recusa_canteiro_faltando(dados):
    dados["estufas"][0]["canteiros"].pop()
    with pytest.raises(ErroConfiguracao, match="canteiros 1, 2 e 3"):
        montar_config(dados)


def test_recusa_estufa_repetida(dados):
    dados["estufas"][1]["id"] = 1
    with pytest.raises(ErroConfiguracao, match="repetido"):
        montar_config(dados)


def test_recusa_p_fora_da_faixa(dados):
    dados["perfis"]["alta"]["p"] = 1.5
    with pytest.raises(ErroConfiguracao, match="perfis.alta.p"):
        montar_config(dados)


def test_recusa_tempo_de_irrigacao_maior_que_duracao_maxima(dados):
    # o nó recusaria a config inteira: melhor descobrir na subida do servidor
    dados["perfis"]["baixa"]["tempo_irrigacao_s"]["demo"] = 90
    with pytest.raises(ErroConfiguracao, match="duracao_max_s"):
        montar_config(dados)


def test_recusa_texto_no_lugar_de_numero(dados):
    dados["bomba"]["capacidade_lh"] = "muita"
    with pytest.raises(ErroConfiguracao, match="numero"):
        montar_config(dados)


def test_recusa_pm_maior_que_cc(dados):
    dados["solo"]["theta_pm"] = 0.5
    with pytest.raises(ErroConfiguracao, match="theta_pm"):
        montar_config(dados)


def test_arquivo_inexistente():
    with pytest.raises(ErroConfiguracao, match="nao encontrado"):
        carregar_config("nao_existe.yaml")
