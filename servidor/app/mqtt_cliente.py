"""Conexão MQTT do servidor: TLS, usuário próprio, LWT e reconexão.

Embrulha o paho-mqtt 2.x para o resto do código não precisar saber dos
detalhes. Os callbacks do paho rodam numa THREAD própria (loop_start),
separada da thread principal do programa.
"""

from __future__ import annotations

import logging
import ssl
from typing import Callable

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

log = logging.getLogger("mqtt")

TOPICO_STATUS = "servidor/status"


class ClienteMqtt:
    def __init__(self, host: str, porta: int, usuario: str, senha: str, arquivo_ca: str,
                 ao_conectar: Callable[["ClienteMqtt"], None],
                 ao_receber: Callable[[mqtt.MQTTMessage], None]) -> None:
        self._host, self._porta = host, porta
        self._ao_conectar = ao_conectar
        self._ao_receber = ao_receber

        # Client ID próprio: diferente do MQTTX, que também usa o usuário "servidor"
        self._cliente = mqtt.Client(callback_api_version=CallbackAPIVersion.VERSION2,
                                    client_id="servidor-app", clean_session=True)
        self._cliente.username_pw_set(usuario, senha)
        # TLS verificando o certificado do broker com a CA do EMQX (nunca "inseguro")
        self._cliente.tls_set(ca_certs=arquivo_ca, cert_reqs=ssl.CERT_REQUIRED)
        # LWT: se o servidor cair sem avisar, o broker publica "offline" (retido)
        self._cliente.will_set(TOPICO_STATUS, "offline", qos=1, retain=True)
        self._cliente.reconnect_delay_set(min_delay=1, max_delay=30)

        self._cliente.on_connect = self._on_connect
        self._cliente.on_disconnect = self._on_disconnect
        self._cliente.on_message = self._on_message

    # --- callbacks do paho (assinaturas da API VERSION2) -----------------

    def _on_connect(self, cliente, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("conexao RECUSADA pelo broker: %s", reason_code)
            return
        log.info("CONECTADO a %s:%d (TLS com certificado verificado)", self._host, self._porta)
        # Sessão limpa: refazer tudo a CADA conexão (também nas reconexões)
        self.publicar(TOPICO_STATUS, "online", qos=1, reter=True)
        cliente.subscribe("estufa/#", qos=1)
        self._ao_conectar(self)

    def _on_disconnect(self, cliente, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.warning("conexao PERDIDA (%s); o paho tenta reconectar sozinho", reason_code)
        else:
            log.info("desconectado")

    def _on_message(self, cliente, userdata, msg):
        try:
            self._ao_receber(msg)
        except Exception:   # um erro numa mensagem não pode derrubar o servidor
            log.exception("erro ao tratar mensagem de %s", msg.topic)

    # --- API usada pelo resto do programa ---------------------------------

    def conectar(self) -> None:
        log.info("conectando a %s:%d como usuario do servidor...", self._host, self._porta)
        self._cliente.connect_async(self._host, self._porta, keepalive=30)
        self._cliente.loop_start()   # thread de rede em segundo plano

    def conectado(self) -> bool:
        return self._cliente.is_connected()

    def publicar(self, topico: str, payload: str, qos: int = 1, reter: bool = False):
        return self._cliente.publish(topico, payload, qos=qos, retain=reter)

    def encerrar(self) -> None:
        """Desligamento educado: avisa "offline" ANTES de sair (o LWT não dispara)."""
        info = self.publicar(TOPICO_STATUS, "offline", qos=1, reter=True)
        try:
            info.wait_for_publish(timeout=5)
            log.info("servidor/status = offline publicado")
        except (RuntimeError, ValueError) as erro:
            log.warning("nao consegui publicar offline (%s); o LWT nao vai disparar", erro)
        self._cliente.disconnect()
        self._cliente.loop_stop()
