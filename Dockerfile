# KernelAgent as a container, for any Linux distribution with Docker or Podman.
#   docker build -t kernelagent .        (the built web UI in frontend/dist/ is committed)
#   docker compose up -d                 (see compose.yaml)
FROM registry.suse.com/bci/python:3.12

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/kernelagent backend/kernelagent
COPY backend/skills backend/skills
COPY backend/profiles backend/profiles
COPY frontend/dist frontend/dist
COPY LICENSE ./

# The `kernelagent` command, for docker exec; and an unprivileged user that owns only the data folder.
RUN printf '#!/bin/sh\nexec python3 -m kernelagent.cli "$@"\n' > /usr/local/bin/kernelagent \
    && chmod 755 /usr/local/bin/kernelagent \
    && echo "kernelagent:x:10001:10001:KernelAgent:/data:/sbin/nologin" >> /etc/passwd \
    && echo "kernelagent:x:10001:" >> /etc/group \
    && mkdir -p /data && chown 10001:10001 /data && chmod 700 /data

# Inside the container KernelAgent has to listen on all addresses; publish the port on 127.0.0.1 only.
# ALLOWED_HOSTS keeps the Host header check on: add your own name there if you put a proxy in front.
ENV PYTHONPATH=/app/backend \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/data \
    KERNELAGENT_HOME=/data \
    KERNELAGENT_HOST=0.0.0.0 \
    KERNELAGENT_ALLOWED_HOSTS=localhost

USER 10001:10001
VOLUME /data
EXPOSE 8010
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/api/health', timeout=4)"
ENTRYPOINT ["kernelagent"]
CMD ["serve", "--no-browser"]
