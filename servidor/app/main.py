"""Ponto de entrada do serviço.  Rodar de dentro de servidor/:

    ..\\.venv\\Scripts\\python -m app.main

Fase 5: conecta ao broker, avisa que está online, publica a config retida
de cada estufa e grava no InfluxDB tudo o que os nós publicam.
Fase 6: guarda as demandas num quadro e, a cada janela, escalona as
irrigações em grupos que caibam na bomba.

Fora do Docker o banco fica em localhost (no Docker, em "influxdb"):
    $env:INFLUX_URL = "http://localhost:8086"
"""

from __future__ import annotations

import json
import logging
import os
import signal
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .agenda import Janelas, iniciar_agendador
from .banco import Banco
from .configuracao import ErroConfiguracao, carregar_config
from .demandas import Demanda, QuadroDeDemandas
from .ingestao import interpretar
from .limiares import montar_config_no, registros_limiares
from .mqtt_cliente import ClienteMqtt

# Mensagens que chegam o tempo todo: só aparecem no log com LOG_NIVEL=DEBUG
PERIODICAS = ("telemetria", "umidade", "status_no")

PASTA_SERVIDOR = Path(__file__).resolve().parents[1]
log = logging.getLogger("main")


def carregar_env(arquivo: Path) -> None:
    """Lê o .env da raiz (rodando fora do Docker). Não sobrescreve variáveis
    que já existem: no Docker quem as define é o docker-compose."""
    if not arquivo.exists():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        os.environ.setdefault(chave.strip(), valor.strip())


def exigir_env(nome: str) -> str:
    valor = os.environ.get(nome, "").strip()
    if not valor:
        raise SystemExit(f"variavel {nome} vazia ou ausente (confira o .env)")
    return valor


def main() -> None:
    carregar_env(PASTA_SERVIDOR.parent / ".env")
    logging.basicConfig(level=os.environ.get("LOG_NIVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)-7s %(name)-8s %(message)s")
    # O APScheduler loga cada execução em INFO: só os problemas interessam
    logging.getLogger("apscheduler").setLevel(logging.WARNING)

    arquivo_yaml = os.environ.get("ARQUIVO_CONFIG", str(PASTA_SERVIDOR / "config" / "estufas.yaml"))
    arquivo_ca = os.environ.get("ARQUIVO_CA", str(PASTA_SERVIDOR / "certs" / "emqx-ca.crt"))
    try:
        cfg = carregar_config(arquivo_yaml)
    except ErroConfiguracao as erro:
        raise SystemExit(f"estufas.yaml invalido: {erro}")   # falha cedo, com o motivo

    # Versão = horário Unix da subida: sempre maior que a anterior (D35)
    versao = int(time.time())
    configs = {e.id: json.dumps(montar_config_no(cfg, e, versao), separators=(",", ":"))
               for e in cfg.estufas}
    log.info("config carregada: modo %s, %d estufas, versao %d", cfg.modo, len(configs), versao)

    def ao_conectar(cliente: ClienteMqtt) -> None:
        for id_estufa, texto in configs.items():
            cliente.publicar(f"estufa/{id_estufa}/config", texto, qos=1, reter=True)
            log.info("config publicada (retida) em estufa/%d/config: %d bytes", id_estufa, len(texto))

    banco = Banco(url=exigir_env("INFLUX_URL"), token=exigir_env("INFLUX_TOKEN"),
                  org=exigir_env("INFLUX_ORG"), bucket=exigir_env("INFLUX_BUCKET"))
    try:
        banco.verificar()
    except Exception as erro:
        raise SystemExit(f"InfluxDB inacessivel em {os.environ['INFLUX_URL']}: {erro}")
    log.info("InfluxDB ok em %s (bucket %s)", os.environ["INFLUX_URL"], os.environ["INFLUX_BUCKET"])

    # Limiares no banco, para o Grafana desenhar as linhas de theta_liga e
    # theta_emerg (Fase 8). Regravados a cada hora: a retenção é de 30 dias.
    def gravar_limiares() -> None:
        registros = registros_limiares(cfg, versao)
        banco.gravar(registros, datetime.now(timezone.utc))
        log.info("limiares gravados: %d canteiros (versao %d)", len(registros), versao)

    gravar_limiares()

    # Demanda vence se o nó deixar de reenviar DUAS vezes seguidas
    quadro = QuadroDeDemandas(validade_s=2 * cfg.tempos["reenvio_demanda_s"])

    def ao_receber(msg) -> None:
        chegada = datetime.now(timezone.utc)   # o SERVIDOR carimba o horário (D06)
        resultado = interpretar(msg.topic, msg.payload, msg.retain)
        if resultado.descartada:
            # As próprias configs voltam pela assinatura estufa/#: não poluir o log
            nivel = logging.DEBUG if resultado.descartada == "publicada pelo servidor" else logging.WARNING
            log.log(nivel, "descartada %s: %s", msg.topic, resultado.descartada)
            return
        banco.gravar(resultado.registros, chegada)
        for r in resultado.registros:
            nivel = logging.DEBUG if r.measurement in PERIODICAS else logging.INFO
            log.log(nivel, "gravado %s %s %s", r.measurement, r.tags, r.campos)
            chave = (int(r.tags["estufa"]), int(r.tags.get("canteiro", 0)))
            if r.measurement == "demanda":   # vai para o quadro esperar a próxima janela
                aceita = quadro.registrar(Demanda(
                    estufa=chave[0], canteiro=chave[1],
                    theta=r.campos["theta"], theta_liga=r.campos["theta_liga"],
                    deficit=r.campos["deficit"], recebida_em=chegada.timestamp()))
                if not aceita:
                    log.info("demanda de e%dc%d ignorada: canteiro ja escalonado, esperando a valvula fechar",
                             *chave)
            elif r.measurement == "umidade":   # voltou a ficar úmido? cancela a demanda
                cancelada = quadro.observar_umidade(chave, r.campos["theta"])
                if cancelada:
                    log.info("demanda de e%dc%d cancelada: theta %.3f >= liga %.3f (umido de novo)",
                             *chave, r.campos["theta"], cancelada.theta_liga)
            elif (r.measurement == "valvula" and r.tags["origem"] == "comando"
                  and r.tags["estado"] in ("fechada", "rejeitado")):
                quadro.liberar(chave)   # fim da reserva: novas demandas voltam a valer

    cliente = ClienteMqtt(
        host=exigir_env("MQTT_HOST"), porta=int(os.environ.get("MQTT_PORT", "8883")),
        usuario=exigir_env("MQTT_USER"), senha=exigir_env("MQTT_PASS"),
        arquivo_ca=arquivo_ca, ao_conectar=ao_conectar, ao_receber=ao_receber)

    # Ctrl+C (Windows) ou "docker stop" (SIGTERM): sair de forma educada
    parar = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: parar.set())
    signal.signal(signal.SIGTERM, lambda *_: parar.set())

    cliente.conectar()

    janela_s = cfg.tempos["janela_s"]
    agendador, _ = iniciar_agendador(janela_s, lambda agendar: Janelas(
        cfg, quadro,
        publicar=lambda topico, texto: cliente.publicar(topico, texto, qos=1, reter=False),
        gravar=lambda registros: banco.gravar(registros, datetime.now(timezone.utc)),
        agendar=agendar,
        conectado=cliente.conectado,
        fuso=os.environ.get("FUSO_HORARIO", "America/Sao_Paulo"),
    ))
    agendador.add_job(gravar_limiares, "interval", hours=1, id="limiares", coalesce=True)
    log.info("escalonador: janela a cada %d s, das %s as %s; bomba %.0f L/h, sobreposicao %d s",
             janela_s, cfg.tempos["janela_inicio"], cfg.tempos["janela_fim"],
             cfg.bomba.capacidade_lh, cfg.bomba.sobreposicao_s)

    while not parar.wait(1):   # acorda a cada 1 s: o Ctrl+C funciona no Windows
        pass
    log.info("encerrando...")
    agendador.shutdown(wait=False)   # comandos ainda agendados são descartados
    cliente.encerrar()
    banco.fechar()


if __name__ == "__main__":
    main()
