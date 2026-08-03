# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

# This image is only for native linux/amd64 resource measurement. It is not a
# participant submission image and must not be pushed before third-party review.
FROM python:3.11.15-slim-bookworm@sha256:b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba AS artifact-fetch

ARG CANDIDATE_KEY
ARG EXPECTED_MANIFEST_SHA256

COPY benchmarks/encoder_candidates/candidate_manifest.py \
     benchmarks/encoder_candidates/download_artifacts.py \
     benchmarks/encoder_candidates/candidates.json \
     /opt/fetch/

RUN python3 /opt/fetch/download_artifacts.py \
      --manifest /opt/fetch/candidates.json \
      --candidate "${CANDIDATE_KEY}" \
      --output-directory /opt/encoder-artifacts \
      --expected-manifest-sha256 "${EXPECTED_MANIFEST_SHA256}"

FROM python:3.11.15-slim-bookworm@sha256:b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba

ARG CANDIDATE_KEY
ARG EXPECTED_MANIFEST_SHA256
ARG EXPECTED_DEPENDENCY_LOCK_SHA256
ARG EXPECTED_BUILD_INPUTS_SHA256
ARG REQUIREMENTS_LOCK

LABEL org.opencontainers.image.title="OSSP encoder candidate resource measurement" \
      org.opencontainers.image.description="Measurement-only, networkless runtime for one pinned encoder candidate" \
      org.opencontainers.image.licenses="NOASSERTION" \
      org.opencontainers.image.vendor="SK TELECOM CO., LTD." \
      io.sktelecom.ossp.measurement-only="true" \
      io.sktelecom.ossp.encoder-candidate="${CANDIDATE_KEY}" \
      io.sktelecom.ossp.encoder-build-inputs-sha256="${EXPECTED_BUILD_INPUTS_SHA256}"

ENV ENCODER_CANDIDATE_KEY="${CANDIDATE_KEY}" \
    EXPECTED_MANIFEST_SHA256="${EXPECTED_MANIFEST_SHA256}" \
    EXPECTED_DEPENDENCY_LOCK_SHA256="${EXPECTED_DEPENDENCY_LOCK_SHA256}" \
    EXPECTED_BUILD_INPUTS_SHA256="${EXPECTED_BUILD_INPUTS_SHA256}" \
    MKL_NUM_THREADS=2 \
    NUMEXPR_NUM_THREADS=2 \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=2 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TOKENIZERS_PARALLELISM=false \
    TMPDIR=/tmp

COPY benchmarks/encoder_candidates/${REQUIREMENTS_LOCK} /opt/benchmark/requirements.lock

RUN printf '%s  %s\n' \
      "${EXPECTED_DEPENDENCY_LOCK_SHA256}" \
      /opt/benchmark/requirements.lock \
      | sha256sum --check --strict - \
    && python3 -m pip install \
      --disable-pip-version-check \
      --no-cache-dir \
      --only-binary=:all: \
      --require-hashes \
      --requirement /opt/benchmark/requirements.lock

COPY benchmarks/encoder_candidates/candidate_manifest.py \
     benchmarks/encoder_candidates/download_artifacts.py \
     benchmarks/encoder_candidates/runner.py \
     benchmarks/encoder_candidates/candidates.json \
     /opt/benchmark/
COPY --from=artifact-fetch /opt/encoder-artifacts /opt/encoder-artifacts

RUN chmod -R a-w /opt/benchmark /opt/encoder-artifacts

WORKDIR /opt/benchmark
USER 65532:65532

ENTRYPOINT ["python3", "/opt/benchmark/runner.py"]
