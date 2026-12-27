FROM quay.io/pypa/manylinux_2_28_x86_64:2026.12.26-1@sha256:277f0f39fe27975b3e40beaab66f459089f574bd0429b84baa319052a9fada8a AS builder

ARG RUST_VERSION
ARG RUSTUP_VERSION=1.29.4
ARG RUSTUP_SHA256=dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13
ENV PATH="/root/.cargo/bin:/opt/python/cp314-cp314/bin:${PATH}"

RUN curl --fail --location --silent --show-error \
      "https://static.rust-lang.org/rustup/archive/${RUSTUP_VERSION}/x86_64-unknown-linux-gnu/rustup-init" \
      --output /tmp/rustup-init \
    && echo "${RUSTUP_SHA256}  /tmp/rustup-init" | sha256sum --check \
    && chmod +x /tmp/rustup-init \
    && /tmp/rustup-init -y --profile minimal --default-toolchain "${RUST_VERSION}" \
    && rm /tmp/rustup-init

WORKDIR /src
COPY build-requirements.txt /tmp/build-requirements.txt
RUN python -m pip install --no-cache-dir --require-hashes -r /tmp/build-requirements.txt
COPY . /src
RUN maturin build --release --locked \
      --compatibility manylinux_2_28 \
      --interpreter /opt/python/cp314-cp314/bin/python \
      --out /out

FROM scratch AS wheel-export
COPY --from=builder /out/ /
