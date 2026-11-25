"""Métricas da prova de conceito (seção 9.2 do plano), a partir do InfluxDB.

    .venv\\Scripts\\python tools/metricas.py --desde 2026-11-24T22:49:00Z
    .venv\\Scripts\\python tools/metricas.py --desde -24h --saida docs/evidencias/fase9/06-metricas.md

Lê INFLUX_TOKEN/ORG/BUCKET do .env da raiz (nunca imprime o token) e usa o
banco em http://localhost:8086 (fora do Docker).

Estrutura: funções PURAS (testadas em tools/test_metricas.py) fazem as contas;
`main` só consulta o banco e formata o relatório.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

# --- funções puras --------------------------------------------------------------


def latencias_grupo1(janelas: dict[int, float], aberturas: list[tuple[float, str]],
                     limite_s: float = 10.0) -> list[float]:
    """Segundos entre a janela (= publicação do comando do 1º grupo) e o
    status "aberta" gravado. `aberturas` = (instante, id_cmd "j{n}-e{e}c{c}").
    Aberturas a mais de `limite_s` da janela são dos grupos seguintes
    (agendados de propósito com atraso) e ficam de fora."""
    saida = []
    for instante, id_cmd in aberturas:
        if not id_cmd.startswith("j") or "-" not in id_cmd:
            continue   # testes manuais (teste-dup-02...) e contingência
        try:
            numero = int(id_cmd[1:id_cmd.index("-")])
        except ValueError:
            continue
        if numero in janelas:
            atraso = instante - janelas[numero]
            if 0 <= atraso <= limite_s:
                saida.append(atraso)
    return saida


def resumo(valores: list[float]) -> dict[str, float]:
    """Mediana, p95 e máximo (p95 pelo método "nearest rank")."""
    if not valores:
        return {}
    ordenados = sorted(valores)
    p95 = ordenados[max(0, -(-95 * len(ordenados) // 100) - 1)]
    return {"n": len(ordenados), "mediana": statistics.median(ordenados), "p95": p95,
            "maximo": ordenados[-1]}


@dataclass(frozen=True)
class Entrega:
    recebidas: int
    esperadas: int
    reinicios: int

    @property
    def perdidas(self) -> int:
        return self.esperadas - self.recebidas

    @property
    def taxa(self) -> float:
        return self.recebidas / self.esperadas if self.esperadas else 1.0


def entrega_por_seq(seqs_em_ordem_de_chegada: list[int]) -> Entrega:
    """Quantas mensagens o nó numerou e quantas chegaram ao banco.

    O nó incrementa o `seq` a cada TENTATIVA de publicar; sem conexão ele
    nem tenta (as leituras ficam sem número). Então os buracos medem as
    mensagens que o nó tentou enviar e não chegaram ao banco (publicação
    que falhou na hora da queda, servidor parado - D35), e NÃO o tempo em
    que o nó ficou fora do ar.
    Dentro de um trecho sem
    reinício, esperadas = max - min + 1. Quando o seq CAI muito (reinício,
    D17), começa um trecho novo. Repetidos contam uma vez."""
    if not seqs_em_ordem_de_chegada:
        return Entrega(0, 0, 0)
    trechos: list[set[int]] = [set()]
    anterior = None
    for s in seqs_em_ordem_de_chegada:
        if anterior is not None and s < anterior - 5:   # queda grande = reinício
            trechos.append(set())
        trechos[-1].add(s)
        anterior = s
    recebidas = sum(len(t) for t in trechos)
    esperadas = sum(max(t) - min(t) + 1 for t in trechos)
    return Entrega(recebidas, esperadas, len(trechos) - 1)


def bytes_mqtt(topico: str, payload: str, qos: int) -> int:
    """Tamanho aproximado de um PUBLISH no fio: cabeçalho fixo (2) +
    tamanho do tópico (2) + tópico + id do pacote (2, só QoS 1) + payload,
    mais ~29 B de registro TLS. O PUBACK do QoS 1 soma mais 4 + 29."""
    publish = 2 + 2 + len(topico) + (2 if qos else 0) + len(payload) + 29
    return publish + (4 + 29 if qos else 0)


def trafego_mensal_bytes(bytes_por_leitura: int, intervalo_s: int, estufas: int,
                         copias: int = 2, dias: int = 30) -> int:
    """Bytes por mês no broker: cada publicação entra (nó -> broker) e sai
    para cada assinante (`copias` = 1 entrada + 1 saída para o servidor)."""
    leituras = dias * 86400 // intervalo_s
    return bytes_por_leitura * leituras * estufas * copias


# Mensagens de UMA leitura (formato real do contrato, valores típicos)
LEITURA = [
    ("estufa/1/telemetria",
     '{"temp_c":27.0,"umid_ar":60.0,"modo":"normal","uptime_s":1524,"versao_config":1795560593,"seq":227}', 0),
    ("estufa/1/canteiro/1/umidade", '{"theta":0.050,"raw":0,"seq":228}', 0),
    ("estufa/1/canteiro/2/umidade", '{"theta":0.050,"raw":0,"seq":229}', 0),
    ("estufa/1/canteiro/3/umidade", '{"theta":0.050,"raw":0,"seq":230}', 0),
]


# --- parte com efeitos (banco) ---------------------------------------------------


def carregar_env() -> None:
    arquivo = RAIZ / ".env"
    if arquivo.exists():
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.strip().startswith("#"):
                chave, _, valor = linha.partition("=")
                os.environ.setdefault(chave.strip(), valor.strip())


def consultar(api, bucket: str, desde: str, corpo: str):
    inicio = desde if desde.startswith("-") else f"time(v: \"{desde}\")"
    return api.query(f'from(bucket: "{bucket}") |> range(start: {inicio})\n{corpo}')


def main() -> None:
    from influxdb_client import InfluxDBClient   # só aqui: os testes não precisam do banco

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--desde", default="-24h", help='"-24h" ou um instante RFC3339 em UTC')
    parser.add_argument("--saida", help="grava o relatório (Markdown) neste arquivo")
    args = parser.parse_args()

    carregar_env()
    bucket = os.environ["INFLUX_BUCKET"]
    with InfluxDBClient(url="http://localhost:8086", token=os.environ["INFLUX_TOKEN"],
                        org=os.environ["INFLUX_ORG"]) as cliente:
        api = cliente.query_api()

        janelas = {int(r.get_value()): r.get_time().timestamp()
                   for t in consultar(api, bucket, args.desde,
                                      '|> filter(fn: (r) => r._measurement == "janela" and r._field == "numero")')
                   for r in t.records}
        aberturas = [(r.get_time().timestamp(), r.get_value())
                     for t in consultar(api, bucket, args.desde,
                                        '|> filter(fn: (r) => r._measurement == "valvula" and r._field == "id_cmd")\n'
                                        '|> filter(fn: (r) => r.estado == "aberta" and r.origem == "comando")')
                     for r in t.records]
        entregas = {}
        for estufa in ("1", "2"):
            tabelas = consultar(api, bucket, args.desde,
                                '|> filter(fn: (r) => r._field == "seq" and r.estufa == "' + estufa + '")\n'
                                '|> group() |> sort(columns: ["_time"])')
            seqs = [int(r.get_value()) for t in tabelas for r in t.records]
            if seqs:
                entregas[estufa] = (entrega_por_seq(seqs), len(seqs))

    lat = resumo(latencias_grupo1(janelas, aberturas))
    irrigacoes = sum(1 for _, i in aberturas if i.startswith("j"))
    por_leitura = sum(bytes_mqtt(t, p, q) for t, p, q in LEITURA)

    linhas = [f"# Métricas da prova de conceito (desde {args.desde})", ""]
    linhas += ["## Latência comando -> válvula aberta (1º grupo de cada janela)", ""]
    if lat:
        linhas.append(f"- {lat['n']} aberturas: mediana {lat['mediana']:.2f} s, p95 {lat['p95']:.2f} s, "
                      f"máximo {lat['maximo']:.2f} s")
    else:
        linhas.append("- sem janelas no período")
    linhas += ["", "## Partidas da bomba", "",
               f"- janelas executadas (= partidas): {len(janelas)}",
               f"- irrigações comandadas pelo escalonador: {irrigacoes}",
               f"- sem agrupamento seriam {irrigacoes} partidas; economia de "
               f"{(1 - len(janelas) / irrigacoes) * 100:.0f}%" if irrigacoes else "- sem irrigações",
               "", "## Entrega de mensagens ao banco (pelo seq de cada nó)", ""]
    for estufa, (e, n) in entregas.items():
        linhas.append(f"- estufa {estufa}: {e.recebidas} de {e.esperadas} numeradas "
                      f"({e.taxa * 100:.1f}%), {e.perdidas} faltando, {e.reinicios} reinício(s)")
    linhas += ["", "## Tráfego estimado no EMQX (2 estufas, nó -> broker -> servidor)", "",
               f"- uma leitura (telemetria + 3 umidades): ~{por_leitura} B no fio, com TLS"]
    for nome, intervalo in (("demo (10 s)", 10), ("real (300 s)", 300)):
        mb = trafego_mensal_bytes(por_leitura, intervalo, estufas=2) / 1e6
        linhas.append(f"- modo {nome}: ~{mb:,.0f} MB/mês ({mb / 1000 * 100:.0f}% da cota gratuita de 1 GB)")
    linhas.append("- minutos de sessão: 3 clientes x 43.200 min/mês = 129.600 (13% de 1 milhão)")

    texto = "\n".join(linhas) + "\n"
    sys.stdout.reconfigure(encoding="utf-8")   # acentos certos no terminal do Windows
    print(texto)
    if args.saida:
        Path(args.saida).write_text(texto, encoding="utf-8")
        print(f"(gravado em {args.saida})")


if __name__ == "__main__":
    main()
