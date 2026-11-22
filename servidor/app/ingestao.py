"""Mensagem MQTT -> registros do InfluxDB (função PURA, sem rede nem banco).

Cada tópico de dado vira um "measurement" (como um DataFrame com índice de
tempo). Tags = colunas categóricas indexadas (estufa, canteiro, estado);
fields = valores medidos. Valor medido NUNCA vai em tag (explode o índice).

| Tópico                                  | Measurement | Tags                             |
|-----------------------------------------|-------------|----------------------------------|
| estufa/{e}/telemetria                   | telemetria  | estufa                           |
| estufa/{e}/canteiro/{c}/umidade         | umidade     | estufa, canteiro                 |
| estufa/{e}/canteiro/{c}/demanda         | demanda     | estufa, canteiro                 |
| estufa/{e}/canteiro/{c}/valvula/status  | valvula     | estufa, canteiro, estado, origem |
| estufa/{e}/status                       | status_no   | estufa                           |
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# Tópicos de DADOS: nunca deveriam vir retidos (D21)
TOPICOS_DE_DADOS = {"telemetria", "umidade", "demanda", "valvula/status"}

_RE_ESTUFA = re.compile(r"^estufa/(\d+)/(telemetria|status|config)$")
_RE_CANTEIRO = re.compile(r"^estufa/(\d+)/canteiro/(\d+)/(umidade|demanda|valvula|valvula/status)$")


@dataclass
class Registro:
    measurement: str
    tags: dict[str, str]
    campos: dict[str, float | int | str]


@dataclass
class Resultado:
    registros: list[Registro] = field(default_factory=list)
    descartada: str | None = None   # motivo, quando nada deve ser gravado


class MensagemInvalida(ValueError):
    pass


# --- leitura segura dos campos do JSON -------------------------------------

def _num(dados: dict, chave: str, obrigatorio: bool = True) -> float | None:
    v = dados.get(chave)
    if v is None and not obrigatorio:
        return None   # null no JSON (ex.: DHT22 falhou) = campo ausente no banco
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise MensagemInvalida(f"campo '{chave}' deveria ser numero, veio {v!r}")
    return float(v)   # sempre float: o InfluxDB recusa misturar int e float no mesmo field


def _int(dados: dict, chave: str) -> int:
    v = dados.get(chave)
    if isinstance(v, bool) or not isinstance(v, int):
        raise MensagemInvalida(f"campo '{chave}' deveria ser inteiro, veio {v!r}")
    return v


def _texto(dados: dict, chave: str, permitidos: tuple[str, ...] | None = None) -> str:
    v = dados.get(chave)
    if not isinstance(v, str) or not v:
        raise MensagemInvalida(f"campo '{chave}' deveria ser texto, veio {v!r}")
    if permitidos and v not in permitidos:
        raise MensagemInvalida(f"campo '{chave}' = {v!r} fora de {permitidos}")
    return v


def _json(payload: bytes) -> dict:
    try:
        dados = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as erro:
        raise MensagemInvalida(f"JSON invalido: {erro}") from erro
    if not isinstance(dados, dict):
        raise MensagemInvalida("JSON deveria ser um objeto {...}")
    return dados


# --- interpretação ---------------------------------------------------------

def interpretar(topico: str, payload: bytes, retida: bool) -> Resultado:
    """Diz o que gravar para uma mensagem (ou por que descartá-la)."""
    m_estufa = _RE_ESTUFA.match(topico)
    m_canteiro = _RE_CANTEIRO.match(topico)
    if not (m_estufa or m_canteiro):
        return Resultado(descartada=f"topico desconhecido: {topico}")

    if m_estufa:
        estufa, tipo = m_estufa.group(1), m_estufa.group(2)
        canteiro = None
    else:
        estufa, canteiro, tipo = m_canteiro.group(1), m_canteiro.group(2), m_canteiro.group(3)
        if not 1 <= int(canteiro) <= 3:
            return Resultado(descartada=f"canteiro fora de 1..3: {topico}")

    # Mensagens que o PRÓPRIO servidor publica (config e comando): não são dados
    if tipo in ("config", "valvula"):
        return Resultado(descartada="publicada pelo servidor")

    # D21: dado retido é lixo antigo (reentregue a cada conexão), não leitura nova
    if retida and tipo in TOPICOS_DE_DADOS:
        return Resultado(descartada="dado RETIDO (D21)")

    try:
        if tipo == "status":
            texto = payload.decode("utf-8", errors="replace").strip()
            if texto not in ("online", "offline"):
                raise MensagemInvalida(f"status deveria ser online/offline, veio {texto!r}")
            return Resultado([Registro("status_no", {"estufa": estufa},
                                       {"online": 1 if texto == "online" else 0})])

        dados = _json(payload)
        tags = {"estufa": estufa} if canteiro is None else {"estufa": estufa, "canteiro": canteiro}

        if tipo == "telemetria":
            campos = {
                "uptime_s": _int(dados, "uptime_s"),
                "versao_config": _int(dados, "versao_config"),
                "seq": _int(dados, "seq"),
                "contingencia": 1 if _texto(dados, "modo", ("normal", "contingencia")) == "contingencia" else 0,
            }
            for chave in ("temp_c", "umid_ar"):   # podem vir null (DHT22 falhou)
                valor = _num(dados, chave, obrigatorio=False)
                if valor is not None:
                    campos[chave] = valor
            return Resultado([Registro("telemetria", tags, campos)])

        if tipo == "umidade":
            return Resultado([Registro("umidade", tags, {
                "theta": _num(dados, "theta"), "raw": _int(dados, "raw"), "seq": _int(dados, "seq")})])

        if tipo == "demanda":
            return Resultado([Registro("demanda", tags, {
                "theta": _num(dados, "theta"), "theta_liga": _num(dados, "theta_liga"),
                "deficit": _num(dados, "deficit"), "seq": _int(dados, "seq")})])

        # valvula/status: estado e origem viram tags (poucos valores possíveis)
        tags["estado"] = _texto(dados, "estado", ("aberta", "fechada", "rejeitado"))
        tags["origem"] = _texto(dados, "origem", ("comando", "contingencia"))
        campos = {"id_cmd": _texto(dados, "id_cmd"), "seq": _int(dados, "seq")}
        if "aberta_s" in dados:
            campos["aberta_s"] = _num(dados, "aberta_s")
        if "motivo" in dados:
            campos["motivo"] = _texto(dados, "motivo")
        return Resultado([Registro("valvula", tags, campos)])

    except MensagemInvalida as erro:
        return Resultado(descartada=f"mensagem invalida: {erro}")
