# awbw-replay (libaw's replay tool) alone, for deploy/Dockerfile to copy in. deploy/relay.sh builds it
# only when the libaw files it's made from change, tagged battle-lab-replay:<hash of them>.
FROM rust:1.91-bookworm AS build
WORKDIR /src
COPY libaw/Cargo.toml libaw/Cargo.lock ./
COPY libaw/crates crates
COPY libaw/data data
COPY libaw/metrics metrics
RUN cargo build --release -p libaw-replay

FROM scratch
COPY --from=build /src/target/release/awbw-replay /awbw-replay
