FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

# See template/.devcontainer/Dockerfile.jinja for the full explanation — the base
# image bakes in a Yarn apt source whose signature no longer verifies against
# Yarn's current keyring (frozen since the image's 2025-07-10 publish, predates
# Yarn's 2026-01 key rotation). Dropping it here too since chassis's own devcontainer
# is just as exposed on a fresh clone as any stamped project.
RUN rm -f /etc/apt/sources.list.d/yarn.list

# manual-pin (update SHA256 below together with OCR_VERSION)
ARG OCR_VERSION=1.14.17
ARG OCR_X86_SHA256=6004b50f365deda63ed80fd58989c1e903b8fd707b663673892d4c201754d23a
ARG OCR_ARM64_SHA256=bd8a0d82c20abfb1ef25ae76a79405dbcd597f04c33180902bce5dc70c5670b4

RUN set -eux; \
    arch="$(uname -m)"; \
    case "$arch" in \
      x86_64) ocr_arch=amd64; ocr_sha="${OCR_X86_SHA256}" ;; \
      aarch64|arm64) ocr_arch=arm64; ocr_sha="${OCR_ARM64_SHA256}" ;; \
      *) echo "unsupported arch: $arch" >&2; exit 1 ;; \
    esac; \
    tmp="$(mktemp -d)"; \
    curl --proto '=https' --tlsv1.2 -fsSL --retry 5 --retry-all-errors \
      "https://github.com/alibaba/open-code-review/releases/download/v${OCR_VERSION}/opencodereview-linux-${ocr_arch}" -o "$tmp/ocr"; \
    echo "${ocr_sha}  $tmp/ocr" | sha256sum -c -; \
    install -m 0755 "$tmp/ocr" /usr/local/bin/ocr; \
    rm -rf "$tmp"
