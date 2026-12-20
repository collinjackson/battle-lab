# The win-chance leaderboard's scoring job (deploy/predict/job.sh): libaw-arena's referee (for
# `arena predict`), its models and scripts, libaw's replay-zip reader and tables, and the job.
FROM rust:1.89-bookworm AS build
ARG ARENA_REF=main
RUN git clone https://github.com/collinjackson/libaw-arena /src && cd /src && git checkout $ARENA_REF
WORKDIR /src
# rust-toolchain.toml pins the toolchain; rustup installs it here
RUN cargo build --release --locked -p libaw-arena

FROM gcr.io/google.com/cloudsdktool/google-cloud-cli:slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/target/release/arena /opt/libaw-arena/arena
COPY --from=build /src/scripts /opt/libaw-arena/scripts
COPY --from=build /src/models /opt/libaw-arena/models
COPY libaw/tools/awbw_zip.py /opt/libaw-arena/libaw-tools/awbw_zip.py
COPY libaw/data /opt/libaw-arena/libaw-data
COPY house.py predict_exhibition.py run.py /opt/predict/
RUN mkdir -p /opt/server && ln -s /opt/predict/house.py /opt/server/house.py
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "-I", "/opt/predict/run.py"]
