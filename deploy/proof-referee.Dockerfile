# The referee of games with proven turns (libaw-zkbench realturn/referee; server/proof_games.py), for deploy/Dockerfile to copy in. It's built from
# the public repos at the commits the proven program is pinned to, so a newer libaw in the relay changes nothing here.
# deploy/relay.sh builds it once, tagged with the hash of this file.
FROM rust:1.97-bookworm AS build
WORKDIR /src
RUN git clone -q https://github.com/collinjackson/libaw-zkbench && git -C libaw-zkbench checkout -q eb78aa9e828d52b131a2ec945a3f4caafc85f824 && libaw-zkbench/realturn/kit/setup.sh
RUN cargo build --release --locked --manifest-path libaw-zkbench/realturn/referee/Cargo.toml --bin proof-referee

FROM scratch
COPY --from=build /src/libaw-zkbench/realturn/referee/target/release/proof-referee /proof-referee
