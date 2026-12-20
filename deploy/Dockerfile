# battle-lab: the page, the board socket and the season (server/app.py). Built by deploy/relay.sh
# from this repo, with awbw-replay from the REPLAY image (deploy/replay.Dockerfile, built from libaw).
ARG REPLAY
FROM ${REPLAY} AS replay

FROM python:3.13-slim-bookworm
ENV PYTHONUNBUFFERED=1 AWBW_REPLAY_BIN=/usr/local/bin/awbw-replay LIBAW_WEB=/srv/app/vendor/libaw
WORKDIR /srv/app
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=replay /awbw-replay /usr/local/bin/awbw-replay
COPY app/server server
COPY app/web web
COPY app/vendor vendor
CMD ["python3", "-I", "server/app.py"]
