"""Quadro de demandas: onde os pedidos de água esperam a próxima janela.

Como um quadro de avisos: cada canteiro tem UM lugar no quadro. Uma demanda
nova do mesmo canteiro substitui a antiga (vale o déficit mais recente).

Quando uma demanda sai do quadro:
  - foi escalonada numa janela (reservar): o canteiro fica RESERVADO até a
    válvula fechar. Demandas que chegarem nesse meio-tempo são VELHAS (o
    nó mediu antes de receber água) e são ignoradas. Sem isso, um reenvio
    que chega enquanto o grupo 2 espera a vez faria o canteiro ser irrigado
    DUAS vezes (achado no teste real da Fase 6, D36);
  - o canteiro voltou a ficar úmido antes da janela (observar_umidade);
  - estufa/canteiro fora do YAML (retirar);
  - VENCEU: o nó reenvia a demanda a cada `reenvio_demanda_s` enquanto o
    canteiro continua seco. Se parou de reenviar, ou o canteiro já não está
    seco (choveu, alguém regou, contingência), ou o nó caiu. Nos dois casos
    não faz sentido mandar água com base num pedido velho.

Sem rede e sem relógio: o "agora" (segundos Unix) sempre vem de fora.
O cadeado (Lock) existe porque duas threads usam o quadro: a do MQTT
(registra) e a do agendador (lê e retira).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from .configuracao import Configuracao
from .escalonador import Pedido


@dataclass(frozen=True)
class Demanda:
    estufa: int
    canteiro: int
    theta: float
    theta_liga: float
    deficit: float
    recebida_em: float   # segundos Unix, carimbados pelo SERVIDOR


class QuadroDeDemandas:
    def __init__(self, validade_s: float) -> None:
        if validade_s <= 0:
            raise ValueError("validade_s deve ser positiva")
        self._validade_s = validade_s
        self._quadro: dict[tuple[int, int], Demanda] = {}
        self._reservas: dict[tuple[int, int], float] = {}   # canteiro -> reservado até (Unix)
        self._cadeado = threading.Lock()

    def registrar(self, demanda: Demanda) -> bool:
        """Guarda a demanda. Devolve False se ela foi ignorada (canteiro reservado)."""
        chave = (demanda.estufa, demanda.canteiro)
        with self._cadeado:   # só uma thread por vez mexe nos dicionários
            reservado_ate = self._reservas.get(chave)
            if reservado_ate is not None and demanda.recebida_em <= reservado_ate:
                return False
            self._reservas.pop(chave, None)   # reserva vencida: some
            self._quadro[chave] = demanda
            return True

    def observar_umidade(self, chave: tuple[int, int], theta: float) -> Demanda | None:
        """Leitura nova de umidade. Se o canteiro voltou a ficar úmido
        (theta >= theta_liga da demanda), a demanda é CANCELADA: o nó só avisa
        quando seca, nunca quando deixa de estar seco (achado da Fase 6, D36).
        Devolve a demanda cancelada (para o log) ou None."""
        with self._cadeado:
            demanda = self._quadro.get(chave)
            if demanda is not None and theta >= demanda.theta_liga:
                del self._quadro[chave]
                return demanda
            return None

    def reservar(self, chave: tuple[int, int], ate: float) -> None:
        """Canteiro escalonado: sai do quadro e fica reservado até `ate`
        (ou até liberar(), quando a válvula avisar que fechou)."""
        with self._cadeado:
            self._quadro.pop(chave, None)
            self._reservas[chave] = ate

    def liberar(self, chave: tuple[int, int]) -> None:
        """A válvula fechou (ou o comando foi rejeitado): fim da reserva."""
        with self._cadeado:
            self._reservas.pop(chave, None)

    def reservado(self, chave: tuple[int, int]) -> bool:
        with self._cadeado:
            return chave in self._reservas

    def ativas(self, agora: float) -> list[Demanda]:
        """Demandas ainda válidas. As vencidas são apagadas aqui mesmo."""
        with self._cadeado:
            vencidas = [k for k, d in self._quadro.items()
                        if agora - d.recebida_em > self._validade_s]
            for chave in vencidas:
                del self._quadro[chave]
            for chave in [k for k, ate in self._reservas.items() if agora > ate]:
                del self._reservas[chave]   # trava de segurança: status perdido
            return sorted(self._quadro.values(), key=lambda d: (d.estufa, d.canteiro))

    def retirar(self, chaves: list[tuple[int, int]]) -> None:
        """Tira do quadro os canteiros que já foram escalonados."""
        with self._cadeado:
            for chave in chaves:
                self._quadro.pop(chave, None)   # sem erro se já não estava lá

    def __len__(self) -> int:
        with self._cadeado:
            return len(self._quadro)


def para_pedidos(demandas: list[Demanda], cfg: Configuracao) -> tuple[list[Pedido], list[str]]:
    """Junta cada demanda com o que o YAML diz do canteiro (vazão e tempo do
    perfil). Devolve (pedidos, avisos). Estufa ou canteiro que não existem
    na config viram aviso, nunca comando."""
    pedidos, avisos = [], []
    for d in demandas:
        try:
            estufa = cfg.estufa(d.estufa)
        except KeyError:
            avisos.append(f"demanda da estufa {d.estufa}, que nao esta no estufas.yaml")
            continue
        canteiro = next((c for c in estufa.canteiros if c.c == d.canteiro), None)
        if canteiro is None:
            avisos.append(f"demanda do canteiro e{d.estufa}c{d.canteiro}, que nao esta no estufas.yaml")
            continue
        pedidos.append(Pedido(estufa=d.estufa, canteiro=d.canteiro, deficit=d.deficit,
                              vazao_lh=canteiro.vazao_lh,
                              tempo_s=cfg.perfis[canteiro.perfil].tempo_irrigacao_s))
    return pedidos, avisos
