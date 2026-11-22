# Imagem do serviço Python (Fase 5).  Construída pelo docker-compose:
#   docker compose up -d --build servidor
#
# A config (estufas.yaml) e a CA do EMQX NÃO entram na imagem: são montadas
# pelo compose. Assim, mudar o YAML pede só um restart, sem reconstruir.

FROM python:3.12-slim

# Sem arquivos .pyc e com log imediato (sem buffer): o "docker compose logs"
# mostra as linhas na hora em que são escritas.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /servidor

# 1) Dependências primeiro: esta camada só é refeita quando o requirements.txt
#    muda. Mudar o código não reinstala as bibliotecas (build bem mais rápido).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Depois, o código
COPY app ./app

# Não rodar como root dentro do contêiner (menos estrago se algo der errado)
RUN useradd --create-home --uid 1000 irrigacao
USER irrigacao

# Forma "exec" (lista): o Python é o processo 1 e recebe o SIGTERM do
# "docker stop" direto, então o main.py publica "offline" antes de sair.
CMD ["python", "-m", "app.main"]
