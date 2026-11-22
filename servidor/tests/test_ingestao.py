"""Testes da interpretação das mensagens (contrato 4.1 a 4.5) -> InfluxDB."""

import json

import pytest

from app.ingestao import interpretar


def msg(dados) -> bytes:
    return json.dumps(dados).encode()


# --- caminho feliz: um teste por tópico ------------------------------------

def test_telemetria():
    r = interpretar("estufa/1/telemetria", msg({"temp_c": 27.0, "umid_ar": 60.0, "modo": "normal",
                                                 "uptime_s": 40, "versao_config": 1, "seq": 6}), False)
    assert r.descartada is None
    reg = r.registros[0]
    assert reg.measurement == "telemetria"
    assert reg.tags == {"estufa": "1"}
    assert reg.campos == {"temp_c": 27.0, "umid_ar": 60.0, "uptime_s": 40,
                          "versao_config": 1, "seq": 6, "contingencia": 0}


def test_telemetria_com_dht_falhando_omite_os_campos_do_ar():
    r = interpretar("estufa/1/telemetria", msg({"temp_c": None, "umid_ar": None, "modo": "contingencia",
                                                 "uptime_s": 5, "versao_config": 0, "seq": 1}), False)
    campos = r.registros[0].campos
    assert "temp_c" not in campos and "umid_ar" not in campos   # null = sem leitura
    assert campos["contingencia"] == 1


def test_umidade_theta_sempre_float():
    r = interpretar("estufa/2/canteiro/3/umidade", msg({"theta": 0, "raw": 0, "seq": 2}), False)
    reg = r.registros[0]
    assert (reg.measurement, reg.tags) == ("umidade", {"estufa": "2", "canteiro": "3"})
    assert isinstance(reg.campos["theta"], float)   # o InfluxDB não aceita int e float no mesmo field


def test_demanda():
    r = interpretar("estufa/1/canteiro/1/demanda",
                    msg({"theta": 0.081, "theta_liga": 0.2, "deficit": 0.119, "seq": 5}), False)
    assert r.registros[0].campos == {"theta": 0.081, "theta_liga": 0.2, "deficit": 0.119, "seq": 5}


def test_valvula_fechada_e_rejeitada():
    fechada = interpretar("estufa/1/canteiro/2/valvula/status",
                          msg({"id_cmd": "t01", "estado": "fechada", "origem": "comando",
                               "aberta_s": 20, "seq": 22}), False).registros[0]
    assert fechada.tags == {"estufa": "1", "canteiro": "2", "estado": "fechada", "origem": "comando"}
    assert fechada.campos == {"id_cmd": "t01", "seq": 22, "aberta_s": 20.0}

    rejeitada = interpretar("estufa/1/canteiro/1/valvula/status",
                            msg({"id_cmd": "t04", "estado": "rejeitado", "origem": "comando",
                                 "motivo": "valvula_ocupada", "seq": 45}), False).registros[0]
    assert rejeitada.campos["motivo"] == "valvula_ocupada"


@pytest.mark.parametrize("texto, online", [(b"online", 1), (b"offline", 0), (b"online\r\n", 1)])
def test_status_do_no_retido_vale(texto, online):
    # status é retido DE PROPÓSITO (LWT): não pode ser descartado
    r = interpretar("estufa/1/status", texto, retida=True)
    assert r.registros[0].measurement == "status_no"
    assert r.registros[0].campos == {"online": online}


# --- descartes (testes negativos) ------------------------------------------

def test_dado_retido_e_descartado_d21():
    r = interpretar("estufa/1/canteiro/1/demanda",
                    msg({"theta": 0.1, "theta_liga": 0.2, "deficit": 0.1, "seq": 1}), retida=True)
    assert r.registros == [] and "RETIDO" in r.descartada


@pytest.mark.parametrize("topico", ["estufa/1/config", "estufa/1/canteiro/2/valvula"])
def test_mensagens_do_proprio_servidor_nao_sao_gravadas(topico):
    assert interpretar(topico, b"{}", False).descartada == "publicada pelo servidor"


@pytest.mark.parametrize("topico", ["estufa/1/outra_coisa", "casa/1/telemetria",
                                    "estufa/x/telemetria", "estufa/1/canteiro/7/umidade"])
def test_topico_desconhecido_ou_fora_da_faixa(topico):
    assert interpretar(topico, b"{}", False).registros == []


@pytest.mark.parametrize("payload, trecho", [
    (b"{quebrado", "JSON invalido"),
    (b"[1, 2]", "objeto"),
    (msg({"raw": 10, "seq": 1}), "theta"),                     # campo faltando
    (msg({"theta": "0.2", "raw": 10, "seq": 1}), "theta"),     # texto no lugar de número
    (msg({"theta": True, "raw": 10, "seq": 1}), "theta"),      # bool não é número
])
def test_umidade_invalida_e_descartada(payload, trecho):
    r = interpretar("estufa/1/canteiro/1/umidade", payload, False)
    assert r.registros == [] and trecho in r.descartada


def test_valvula_com_estado_desconhecido_e_descartada():
    r = interpretar("estufa/1/canteiro/1/valvula/status",
                    msg({"id_cmd": "x", "estado": "meio_aberta", "origem": "comando", "seq": 1}), False)
    assert r.registros == [] and "estado" in r.descartada


def test_status_com_texto_estranho_e_descartado():
    assert interpretar("estufa/1/status", b'{"id_cmd":"t03"}', True).registros == []
