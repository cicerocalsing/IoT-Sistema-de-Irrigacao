"""Preenche as senhas e o token VAZIOS do .env com valores aleatórios.

Uso (na raiz do projeto):  py -3.13 tools/gerar_segredos.py

- Só mexe nas chaves listadas em CHAVES e só se estiverem vazias:
  nunca sobrescreve um valor que já existe.
- Não imprime os valores gerados, só o nome e o tamanho.
- O .env fica fora do Git (.gitignore).
"""

import secrets
from pathlib import Path

ARQUIVO = Path(".env")
CHAVES = {
    "INFLUX_ADMIN_PASS": 24,   # tamanho em caracteres
    "INFLUX_TOKEN": 48,
    "GRAFANA_ADMIN_PASS": 24,
}


def gerar(tamanho: int) -> str:
    # token_urlsafe usa letras, números, "-" e "_": seguro em .env e em URLs
    return secrets.token_urlsafe(tamanho)[:tamanho]


def main() -> None:
    if not ARQUIVO.exists():
        raise SystemExit("Nao achei o .env. Rode na raiz do projeto "
                         "(copie antes: Copy-Item .env.example .env).")

    linhas = ARQUIVO.read_text(encoding="utf-8").splitlines()
    preenchidas = []
    for i, linha in enumerate(linhas):
        chave, sep, valor = linha.partition("=")
        chave = chave.strip()
        if sep and chave in CHAVES and valor.strip() == "":
            linhas[i] = f"{chave}={gerar(CHAVES[chave])}"
            preenchidas.append(chave)

    ARQUIVO.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    for chave in CHAVES:
        situacao = "preenchida agora" if chave in preenchidas else "ja tinha valor (mantida)"
        print(f"{chave}: {situacao}")


if __name__ == "__main__":
    main()
