"""Gravação no InfluxDB 2 (a parte "suja": rede e banco)."""

from __future__ import annotations

import logging
from datetime import datetime

from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS

from .ingestao import Registro

log = logging.getLogger("banco")


class Banco:
    def __init__(self, url: str, token: str, org: str, bucket: str) -> None:
        self._cliente = InfluxDBClient(url=url, token=token, org=org)
        # Síncrono: cada gravação termina antes da próxima mensagem. Simples e
        # suficiente para poucas mensagens por segundo.
        self._escrita = self._cliente.write_api(write_options=SYNCHRONOUS)
        self._bucket, self._org = bucket, org

    def verificar(self) -> None:
        """Falha cedo se o banco não responder (ex.: Docker parado, token errado)."""
        if not self._cliente.ping():
            raise ConnectionError("InfluxDB nao respondeu ao ping")

    def gravar(self, registros: list[Registro], quando: datetime) -> None:
        """Grava com o horário de CHEGADA ao servidor (D06): um relógio só."""
        pontos = []
        for r in registros:
            ponto = Point(r.measurement).time(quando, WritePrecision.MS)
            for chave, valor in r.tags.items():
                ponto = ponto.tag(chave, valor)
            for chave, valor in r.campos.items():
                ponto = ponto.field(chave, valor)
            pontos.append(ponto)
        self._escrita.write(bucket=self._bucket, org=self._org, record=pontos)

    def fechar(self) -> None:
        self._cliente.close()
