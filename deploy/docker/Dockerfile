# Image unique pour tous les composants Python EdgeSLO (multi-architecture :
# docker buildx build --platform linux/amd64,linux/arm64 ...).
# Aucun secret dans l'image : NODE_SECRET / NODE_SECRETS / ADMIN_TOKEN
# sont injectés à l'exécution via le fichier .env généré par Ansible.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY slo ./slo

# moindre privilège : utilisateur non root
RUN useradd --uid 10001 --create-home edgeslo && mkdir -p /data && chown edgeslo /data
USER edgeslo
VOLUME ["/data"]

# la commande est choisie par docker-compose (edge_gateway, cloud_api, ...)
CMD ["python", "-m", "edgeslo.cloud_api"]
