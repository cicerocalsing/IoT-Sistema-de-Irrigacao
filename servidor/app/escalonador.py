"""Escalonador: demandas -> grupos -> sequência -> comandos (funções PURAS).

Uma JANELA = uma partida da bomba. Dentro dela:
  1. ordenar os pedidos por urgência (maior déficit primeiro);
  2. formar grupos que caibam na bomba (first-fit pela vazão);
  3. pôr os grupos em sequência: o seguinte abre `sobreposicao_s` ANTES do
     anterior fechar, para a vazão nunca cair a zero (a bomba não desliga);
  4. gerar um comando por canteiro, com `id_cmd` único.

Nada aqui fala com rede, banco ou relógio: o "agora" sempre vem de fora.
Assim tudo é testável com pytest, sem broker nem Docker.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

from .ingestao import Registro

# O firmware guarda o id_cmd num char[32]: até 31 caracteres + o '\0'
TAMANHO_MAX_ID_CMD = 31


@dataclass(frozen=True)
class Pedido:
    """Um canteiro com demanda ativa, pronto para entrar numa janela."""
    estufa: int
    canteiro: int
    deficit: float      # theta_liga - theta: quanto mais, mais urgente
    vazao_lh: float     # quanto o canteiro puxa da bomba
    tempo_s: int        # tempo de irrigação do perfil (vira duracao_s do comando)


@dataclass(frozen=True)
class Etapa:
    """Um grupo dentro da sequência da janela."""
    inicio_s: float                 # segundos depois do início da janela
    duracao_s: int                  # = o MAIOR tempo entre os canteiros do grupo
    pedidos: tuple[Pedido, ...]

    @property
    def vazao_lh(self) -> float:
        return sum(p.vazao_lh for p in self.pedidos)


@dataclass(frozen=True)
class Comando:
    atraso_s: float     # quando publicar, contado do início da janela
    topico: str
    payload: dict


# --- 1) urgência -------------------------------------------------------------

def ordenar_por_urgencia(pedidos: list[Pedido]) -> list[Pedido]:
    """Maior déficit primeiro. Empate: estufa e canteiro, para o resultado
    ser sempre o mesmo (determinístico = fácil de testar e de explicar)."""
    return sorted(pedidos, key=lambda p: (-p.deficit, p.estufa, p.canteiro))


# --- 2) grupos (first-fit) -----------------------------------------------------

def formar_grupos(pedidos: list[Pedido], capacidade_lh: float) -> list[list[Pedido]]:
    """Percorre por urgência e põe cada pedido no PRIMEIRO grupo onde a soma
    das vazões ainda cabe na bomba. Não coube em nenhum? Abre um grupo novo.

    Guloso, não ótimo: com poucos canteiros fica perto do ótimo, é previsível
    e dá para fazer à mão na apresentação.
    """
    grupos: list[list[Pedido]] = []
    for p in ordenar_por_urgencia(pedidos):
        if p.vazao_lh > capacidade_lh:
            # Nunca caberia em grupo nenhum (a config já recusa isso; aqui é a 2ª trava)
            raise ValueError(f"e{p.estufa}c{p.canteiro}: vazao {p.vazao_lh} > bomba {capacidade_lh}")
        for grupo in grupos:
            if sum(q.vazao_lh for q in grupo) + p.vazao_lh <= capacidade_lh:
                grupo.append(p)
                break
        else:   # o "for" terminou sem "break": não coube em nenhum grupo
            grupos.append([p])
    return grupos


# --- 3) sequência com sobreposição ------------------------------------------

def planejar_sequencia(grupos: list[list[Pedido]], sobreposicao_s: float) -> list[Etapa]:
    """Instante de início de cada grupo.

    Todas as válvulas de um grupo abrem juntas; o grupo dura o MAIOR tempo
    entre elas. O seguinte começa `sobreposicao_s` antes desse fim:

        grupo 1 |=========================|            (25 s)
        grupo 2                        |==============================| (30 s)
                0                     22  25                          52
    """
    if sobreposicao_s < 0:
        raise ValueError("sobreposicao_s nao pode ser negativa")
    etapas: list[Etapa] = []
    inicio = 0.0
    for grupo in grupos:
        duracao = max(p.tempo_s for p in grupo)
        if sobreposicao_s >= duracao:
            # O grupo seguinte começaria antes (ou junto) deste: viraria um grupo só
            raise ValueError(f"sobreposicao_s {sobreposicao_s} >= duracao do grupo {duracao}")
        etapas.append(Etapa(inicio, duracao, tuple(grupo)))
        inicio += duracao - sobreposicao_s
    return etapas


def duracao_total(etapas: list[Etapa]) -> float:
    """Quanto tempo a bomba fica ligada na janela."""
    return max((e.inicio_s + e.duracao_s for e in etapas), default=0.0)


# --- 4) comandos ------------------------------------------------------------

def numero_da_janela(agora_unix: float, janela_s: int) -> int:
    """Número da janela derivado do RELÓGIO, não de um contador.

    Um contador voltaria a 1 quando o servidor reinicia, e o nó ignoraria em
    silêncio os id_cmd repetidos (ele lembra os últimos 10).
    """
    return int(agora_unix) // janela_s


def id_comando(janela: int, estufa: int, canteiro: int) -> str:
    """Formato do contrato (4.4): j{janela}-e{e}c{c}."""
    texto = f"j{janela}-e{estufa}c{canteiro}"
    if len(texto) > TAMANHO_MAX_ID_CMD:
        raise ValueError(f"id_cmd com {len(texto)} caracteres (max {TAMANHO_MAX_ID_CMD})")
    return texto


def montar_comandos(etapas: list[Etapa], janela: int) -> list[Comando]:
    """Um comando "abrir" por canteiro, publicado no início da sua etapa.
    Cada válvula recebe o SEU tempo de perfil (o nó fecha sozinho)."""
    comandos = []
    for etapa in etapas:
        for p in etapa.pedidos:
            comandos.append(Comando(
                atraso_s=etapa.inicio_s,
                topico=f"estufa/{p.estufa}/canteiro/{p.canteiro}/valvula",
                payload={"id_cmd": id_comando(janela, p.estufa, p.canteiro),
                         "acao": "abrir", "duracao_s": p.tempo_s},
            ))
    return comandos


def registro_da_janela(janela: int, etapas: list[Etapa]) -> Registro:
    """Um ponto no InfluxDB por janela executada = uma partida da bomba.
    Medidas com casas decimais sempre em float (o InfluxDB não mistura tipos)."""
    return Registro("janela", {}, {
        "numero": janela,
        "grupos": len(etapas),
        "canteiros": sum(len(e.pedidos) for e in etapas),
        "duracao_s": float(duracao_total(etapas)),
        "vazao_max_lh": float(max((e.vazao_lh for e in etapas), default=0)),
        # ex.: "e1c1+e1c2 | e1c3" (só para leitura humana no Data Explorer)
        "plano": " | ".join("+".join(f"e{p.estufa}c{p.canteiro}" for p in e.pedidos) for e in etapas),
    })


# --- horário permitido -----------------------------------------------------

def ler_hora(texto: str) -> time:
    """"07:00" -> time(7, 0). Erro claro se o YAML vier fora do formato."""
    return datetime.strptime(texto, "%H:%M").time()


def dentro_do_horario(agora: time, inicio: time, fim: time) -> bool:
    """Janelas só rodam entre `inicio` e `fim` (limites inclusos).
    Se inicio > fim, o intervalo atravessa a meia-noite (ex.: 22:00 a 06:00)."""
    if inicio <= fim:
        return inicio <= agora <= fim
    return agora >= inicio or agora <= fim
