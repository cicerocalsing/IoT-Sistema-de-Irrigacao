"""Carrega e valida o estufas.yaml (fonte da verdade das estufas e tempos).

Regra: falhar CEDO, na subida do servidor, com uma mensagem que diga
exatamente o que está errado. Uma config errada não pode chegar aos nós.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

MODOS = ("real", "demo")

# Chaves de "tempos" que o servidor exige em cada modo
CHAVES_TEMPOS = (
    "leitura_s", "intervalo_pos_irrigacao_s", "duracao_pos_irrigacao_s",
    "reenvio_demanda_s", "espera_pos_irrigacao_s", "janela_s",
    "verificacao_apos_s", "duracao_max_s", "offline_para_contingencia_s",
)


class ErroConfiguracao(ValueError):
    """Problema no estufas.yaml. A mensagem diz onde e o quê."""


@dataclass(frozen=True)
class Solo:
    theta_cc: float          # capacidade de campo (m³/m³)
    theta_pm: float          # ponto de murcha (m³/m³)
    folga_emergencia: float  # theta_emerg = theta_liga - folga


@dataclass(frozen=True)
class Calibracao:
    raw_seco: int
    raw_molhado: int
    theta_seco: float
    theta_molhado: float


@dataclass(frozen=True)
class Perfil:
    nome: str
    p: float                 # fração de depleção (FAO-56)
    tempo_irrigacao_s: int   # já escolhido pelo modo (real ou demo)


@dataclass(frozen=True)
class Canteiro:
    c: int
    perfil: str
    vazao_lh: float
    especie: str


@dataclass(frozen=True)
class Estufa:
    id: int
    canteiros: tuple[Canteiro, ...]


@dataclass(frozen=True)
class Bomba:
    capacidade_lh: float
    sobreposicao_s: int


@dataclass(frozen=True)
class Configuracao:
    modo: str
    solo: Solo
    calibracao: Calibracao
    perfis: dict[str, Perfil]
    bomba: Bomba
    tempos: dict[str, Any]   # os tempos do modo escolhido
    analise: dict[str, Any]
    escalonador: dict[str, Any]
    estufas: tuple[Estufa, ...]

    def estufa(self, id_estufa: int) -> Estufa:
        for e in self.estufas:
            if e.id == id_estufa:
                return e
        raise KeyError(f"estufa {id_estufa} nao existe na configuracao")


# -----------------------------------------------------------------
# Auxiliares de validação
# -----------------------------------------------------------------

def _exigir(dados: dict, chave: str, onde: str) -> Any:
    if not isinstance(dados, dict) or chave not in dados:
        raise ErroConfiguracao(f"{onde}: falta a chave '{chave}'")
    return dados[chave]


def _numero(valor: Any, onde: str, minimo: float | None = None,
            maximo: float | None = None) -> float:
    # bool é subclasse de int em Python: "true" não pode passar como número
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErroConfiguracao(f"{onde}: esperava um numero, veio {valor!r}")
    if minimo is not None and valor < minimo:
        raise ErroConfiguracao(f"{onde}: {valor} e menor que o minimo {minimo}")
    if maximo is not None and valor > maximo:
        raise ErroConfiguracao(f"{onde}: {valor} e maior que o maximo {maximo}")
    return valor


def _inteiro(valor: Any, onde: str, minimo: int | None = None,
             maximo: int | None = None) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErroConfiguracao(f"{onde}: esperava um inteiro, veio {valor!r}")
    return int(_numero(valor, onde, minimo, maximo))


# -----------------------------------------------------------------
# Carga
# -----------------------------------------------------------------

def carregar_config(caminho: str | Path) -> Configuracao:
    """Lê o arquivo YAML e devolve a configuração validada."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise ErroConfiguracao(f"arquivo nao encontrado: {caminho}")
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except yaml.YAMLError as erro:
        raise ErroConfiguracao(f"YAML invalido em {caminho}: {erro}") from erro
    return montar_config(dados)


def montar_config(dados: dict) -> Configuracao:
    """Valida o dicionário vindo do YAML (separado para facilitar os testes)."""
    if not isinstance(dados, dict):
        raise ErroConfiguracao("o arquivo deve ser um dicionario YAML")

    modo = _exigir(dados, "modo", "raiz")
    if modo not in MODOS:
        raise ErroConfiguracao(f"raiz.modo: deve ser um de {MODOS}, veio {modo!r}")

    s = _exigir(dados, "solo", "raiz")
    solo = Solo(
        theta_cc=_numero(_exigir(s, "theta_cc", "solo"), "solo.theta_cc", 0, 1),
        theta_pm=_numero(_exigir(s, "theta_pm", "solo"), "solo.theta_pm", 0, 1),
        folga_emergencia=_numero(_exigir(s, "folga_emergencia", "solo"),
                                 "solo.folga_emergencia", 0, 1),
    )
    if solo.theta_pm >= solo.theta_cc:
        raise ErroConfiguracao("solo: theta_pm deve ser menor que theta_cc")

    cal = _exigir(dados, "calibracao_padrao", "raiz")
    calibracao = Calibracao(
        raw_seco=_inteiro(_exigir(cal, "raw_seco", "calibracao_padrao"), "calibracao_padrao.raw_seco", 0, 4095),
        raw_molhado=_inteiro(_exigir(cal, "raw_molhado", "calibracao_padrao"), "calibracao_padrao.raw_molhado", 0, 4095),
        theta_seco=_numero(_exigir(cal, "theta_seco", "calibracao_padrao"), "calibracao_padrao.theta_seco", 0, 1),
        theta_molhado=_numero(_exigir(cal, "theta_molhado", "calibracao_padrao"), "calibracao_padrao.theta_molhado", 0, 1),
    )
    if calibracao.raw_seco == calibracao.raw_molhado:
        raise ErroConfiguracao("calibracao_padrao: raw_seco e raw_molhado nao podem ser iguais")

    t = _exigir(dados, "tempos", "raiz")
    tempos_modo = _exigir(t, modo, "tempos")
    tempos = {}
    for chave in CHAVES_TEMPOS:
        tempos[chave] = _inteiro(_exigir(tempos_modo, chave, f"tempos.{modo}"),
                                 f"tempos.{modo}.{chave}", 0)
    # Horários da janela vêm como texto "HH:MM"
    for chave in ("janela_inicio", "janela_fim"):
        tempos[chave] = str(_exigir(tempos_modo, chave, f"tempos.{modo}"))

    perfis = {}
    for nome, p in _exigir(dados, "perfis", "raiz").items():
        onde = f"perfis.{nome}"
        tempo = _exigir(_exigir(p, "tempo_irrigacao_s", onde), modo, f"{onde}.tempo_irrigacao_s")
        perfis[nome] = Perfil(
            nome=nome,
            p=_numero(_exigir(p, "p", onde), f"{onde}.p", 0, 1),
            tempo_irrigacao_s=_inteiro(tempo, f"{onde}.tempo_irrigacao_s.{modo}", 1),
        )
        # O nó recusa a config inteira se o tempo passar da duração máxima
        if perfis[nome].tempo_irrigacao_s > tempos["duracao_max_s"]:
            raise ErroConfiguracao(
                f"{onde}: tempo_irrigacao_s ({perfis[nome].tempo_irrigacao_s}) maior que "
                f"tempos.{modo}.duracao_max_s ({tempos['duracao_max_s']}); o no recusaria a config")

    b = _exigir(dados, "bomba", "raiz")
    bomba = Bomba(
        capacidade_lh=_numero(_exigir(b, "capacidade_lh", "bomba"), "bomba.capacidade_lh", 1),
        sobreposicao_s=_inteiro(_exigir(b, "sobreposicao_s", "bomba"), "bomba.sobreposicao_s", 0),
    )

    estufas = []
    ids_vistos = set()
    for i, e in enumerate(_exigir(dados, "estufas", "raiz")):
        id_estufa = _inteiro(_exigir(e, "id", f"estufas[{i}]"), f"estufas[{i}].id", 1)
        if id_estufa in ids_vistos:
            raise ErroConfiguracao(f"estufas: id {id_estufa} repetido")
        ids_vistos.add(id_estufa)

        canteiros = []
        for j, c in enumerate(_exigir(e, "canteiros", f"estufa {id_estufa}")):
            onde = f"estufa {id_estufa}, canteiro[{j}]"
            perfil = _exigir(c, "perfil", onde)
            if perfil not in perfis:
                raise ErroConfiguracao(f"{onde}: perfil '{perfil}' nao existe em 'perfis'")
            vazao = _numero(_exigir(c, "vazao_lh", onde), f"{onde}.vazao_lh", 1)
            if vazao > bomba.capacidade_lh:
                raise ErroConfiguracao(f"{onde}: vazao {vazao} L/h maior que a bomba inteira")
            canteiros.append(Canteiro(
                c=_inteiro(_exigir(c, "c", onde), f"{onde}.c", 1, 3),
                perfil=perfil,
                vazao_lh=vazao,
                especie=str(c.get("especie", "")),
            ))
        numeros = sorted(c.c for c in canteiros)
        if numeros != [1, 2, 3]:
            raise ErroConfiguracao(f"estufa {id_estufa}: precisa dos canteiros 1, 2 e 3 (veio {numeros})")
        estufas.append(Estufa(id=id_estufa, canteiros=tuple(sorted(canteiros, key=lambda x: x.c))))

    if not estufas:
        raise ErroConfiguracao("estufas: nenhuma estufa definida")

    return Configuracao(
        modo=modo, solo=solo, calibracao=calibracao, perfis=perfis, bomba=bomba,
        tempos=tempos, analise=dados.get("analise", {}) or {},
        escalonador=dados.get("escalonador", {}) or {}, estufas=tuple(estufas),
    )
