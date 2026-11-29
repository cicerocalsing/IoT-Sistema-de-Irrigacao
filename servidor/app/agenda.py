"""Agenda das janelas (a parte com EFEITOS do escalonador).

A cada `janela_s`, o APScheduler chama `Janelas.executar()`, que:
  1. confere o horário permitido, a conexão com o broker e se a bomba já
     terminou o plano da janela anterior (trava da bomba, D40);
  2. pega as demandas ativas do quadro e monta o plano (funções puras);
  3. publica já os comandos do 1º grupo e AGENDA os dos grupos seguintes;
  4. grava a janela no InfluxDB (uma janela = uma partida da bomba).

O que fala com o mundo (publicar, gravar, agendar, relógio) entra pelo
construtor. Em produção são o MQTT, o InfluxDB e o APScheduler; nos testes,
funções falsas que só anotam o que foi pedido.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from .configuracao import Configuracao
from .demandas import QuadroDeDemandas, para_pedidos
from .escalonador import (
    Comando, dentro_do_horario, duracao_total, formar_grupos, ler_hora,
    montar_comandos, numero_da_janela, planejar_sequencia, registro_da_janela,
)
from .ingestao import Registro

log = logging.getLogger("janelas")

# agendar(atraso_s, funcao, argumentos): rodar `funcao(*argumentos)` daqui a atraso_s
Agendar = Callable[[float, Callable[..., None], tuple], None]


class Janelas:
    def __init__(self, cfg: Configuracao, quadro: QuadroDeDemandas,
                 publicar: Callable[[str, str], None],
                 gravar: Callable[[list[Registro]], None],
                 agendar: Agendar,
                 conectado: Callable[[], bool],
                 relogio: Callable[[], float] = time.time,
                 fuso: str = "America/Sao_Paulo") -> None:
        self._cfg, self._quadro = cfg, quadro
        self._publicar, self._gravar, self._agendar = publicar, gravar, agendar
        self._conectado, self._relogio = conectado, relogio
        self._fuso = ZoneInfo(fuso)
        self._inicio = ler_hora(cfg.tempos["janela_inicio"])
        self._fim = ler_hora(cfg.tempos["janela_fim"])
        # Trava da bomba (D40): até quando o plano da última janela usa a bomba.
        # Com janelas curtas (30 s no demo) um plano de 52 s passaria para a
        # janela seguinte, e um grupo novo somaria vazão acima da capacidade.
        self._bomba_livre_em = 0.0

    def executar(self) -> list[Comando]:
        """Uma janela. Devolve os comandos planejados (vazio = nada a fazer)."""
        agora = self._relogio()
        hora_local = datetime.fromtimestamp(agora, self._fuso).time()
        if not dentro_do_horario(hora_local, self._inicio, self._fim):
            log.debug("janela fora do horario (%s): nada a fazer", hora_local.strftime("%H:%M"))
            return []

        demandas = self._quadro.ativas(agora)
        if not demandas:
            log.debug("janela sem demandas")
            return []
        if not self._conectado():
            # Sem broker os comandos se perderiam. As demandas FICAM no quadro
            # (e vencem sozinhas se o nó parar de reenviar).
            log.warning("janela adiada: sem conexao com o broker (%d demandas esperando)", len(demandas))
            return []
        if agora < self._bomba_livre_em:
            # As demandas FICAM no quadro para a próxima janela (como sem broker)
            log.info("janela pulada: bomba ocupada por mais %.0f s (%d demanda(s) esperando)",
                     self._bomba_livre_em - agora, len(demandas))
            return []

        pedidos, avisos = para_pedidos(demandas, self._cfg)
        for aviso in avisos:
            log.warning("ignorada: %s", aviso)
        self._quadro.retirar([(d.estufa, d.canteiro) for d in demandas])   # as ignoradas não ficam presas
        if not pedidos:
            return []

        grupos = formar_grupos(pedidos, self._cfg.bomba.capacidade_lh)
        etapas = planejar_sequencia(grupos, self._cfg.bomba.sobreposicao_s)
        janela = numero_da_janela(agora, self._cfg.tempos["janela_s"])
        comandos = montar_comandos(etapas, janela)

        # Reserva cada canteiro até a válvula dele fechar. O prazo é só uma
        # trava de segurança (status perdido): normalmente quem libera é o
        # status "fechada". Folga = duracao_max_s, para atrasos de rede e do Wokwi.
        folga = self._cfg.tempos["duracao_max_s"]
        for etapa in etapas:
            for p in etapa.pedidos:
                self._quadro.reservar((p.estufa, p.canteiro), ate=agora + etapa.inicio_s + p.tempo_s + folga)

        self._bomba_livre_em = agora + duracao_total(etapas)

        registro = registro_da_janela(janela, etapas)
        log.info("JANELA j%d: %d grupo(s) [%s], bomba ligada ~%.0f s",
                 janela, len(etapas), registro.campos["plano"], duracao_total(etapas))
        for cmd in comandos:
            if cmd.atraso_s == 0:
                self._enviar(cmd)
            else:
                self._agendar(cmd.atraso_s, self._enviar, (cmd,))
        self._gravar([registro])
        return comandos

    def _enviar(self, cmd: Comando) -> None:
        # Comando: QoS 1 e NUNCA retido (contrato 4.4)
        self._publicar(cmd.topico, json.dumps(cmd.payload, separators=(",", ":")))
        log.info("comando %s -> %s (%d s)", cmd.payload["id_cmd"], cmd.topico, cmd.payload["duracao_s"])


def iniciar_agendador(janela_s: int, montar: Callable[[Agendar], Janelas]) -> tuple[BackgroundScheduler, Janelas]:
    """Cria o APScheduler (thread própria), as Janelas e o disparo periódico."""
    agendador = BackgroundScheduler(timezone=timezone.utc)

    def agendar(atraso_s: float, funcao: Callable[..., None], argumentos: tuple) -> None:
        quando = datetime.now(timezone.utc) + timedelta(seconds=atraso_s)
        # misfire_grace_time: se atrasar até 10 s (máquina ocupada), ainda roda
        agendador.add_job(funcao, "date", run_date=quando, args=argumentos, misfire_grace_time=10)

    janelas = montar(agendar)
    agendador.add_job(janelas.executar, "interval", seconds=janela_s, id="janela",
                      max_instances=1,   # nunca duas janelas ao mesmo tempo
                      coalesce=True)     # atrasou várias? roda UMA vez só
    agendador.start()
    return agendador, janelas
