# photo-to-plan image: the server that holds the plan, the Python program it asks for the rest, and Pillow. Non-root.
# Built and published by the CI (.github/workflows/ci.yml) as ghcr.io/mtx26/photo-to-plan.
# Made to run with a read-only root file system: it writes only in the folder of the place it is given, and in /tmp.
FROM python:3.13-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72 AS base

# the pictures of `beside`, the adjustments and the 3D sooner: the compiler stays in this stage
FROM base AS quick
RUN apt-get update -q && apt-get install -yq --no-install-recommends gcc libc6-dev
COPY photo_to_plan/*.c photo_to_plan/*.h /
RUN gcc -O2 -ffp-contract=off -shared -fPIC /quick.c /adjust.c /faces.c /places.c -o /_quick.so -lm

FROM rust:1.92.0-slim-bookworm@sha256:f1f73538ebe623fd3673a35aff3df358ae1084c64c55646516e5b17b321b6c9b AS server
COPY server /server
WORKDIR /server
RUN cargo build --release --locked --bins

FROM base AS python
RUN useradd --system --uid 10005 --no-create-home --shell /usr/sbin/nologin plan
RUN pip install --no-cache-dir pillow==13.0.0
COPY photo_to_plan /app/photo_to_plan
COPY --from=quick /_quick.so /app/photo_to_plan/
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN python -c "from photo_to_plan import quick; assert quick.LIB"
# many threads: by default each keeps the memory it gave back for itself, and the editor takes twice as much
ENV MALLOC_ARENA_MAX=2
# decoded photos: by default the memory of a large one, once given back, is kept for the next, and the editor holds 150 MB more
ENV MALLOC_TRIM_THRESHOLD_=131072
USER plan
WORKDIR /tmp
ENTRYPOINT ["python", "-m", "photo_to_plan"]

FROM python
COPY --from=server /server/target/release/photo-to-plan /usr/local/bin/
ENTRYPOINT ["photo-to-plan"]
