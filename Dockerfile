# syntax=docker/dockerfile:1.7
# by.subaandh reels engine: the whole pipeline in one Linux image (amd64 and arm64).
#   validate → whisperx transcript → ffmpeg voice/video → HyperFrames render (headless Chrome) → mix + master
#
# Build:  npm run image                 (adds this network's TLS-gateway certificate as a build-time secret if needed)
# Run:    npm run image -- run all example --quality draft
#
# The image holds the engine only: template/, starters, node_modules, the Python venv, Chrome and the models.
# Reels (reels/<id>), live/ (private figures) and credentials are mounted at run time, never copied in.
# Browser and ffmpeg pins follow HyperFrames' own render image (node_modules/hyperframes/dist/docker/Dockerfile.render).

FROM node:22.23.5-bookworm-slim

ARG TARGETARCH
ARG CHROME_HEADLESS_SHELL=158.0.8127.88
ARG PLAYWRIGHT_VERSION=1.61.1
ARG FFMPEG_RELEASE=https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-02-28-12-59
ARG FFMPEG_BUILD=ffmpeg-n8.0.1-66-g27b8d1a017
ARG FFMPEG_SHA256_AMD64=26d2ecd0cefba99f9d1ea92252a3a4f743a58df4c1c3cf9f8bbaaa40b1fca5b0
ARG FFMPEG_SHA256_ARM64=d72cc324cb65dd92a9ffe699cc95ccbacfef4def8d3ad9fe2b5164a6a71b9595

ENV DEBIAN_FRONTEND=noninteractive \
    CONTAINER=true \
    HF_HOME=/opt/models/hf \
    TORCH_HOME=/opt/models/torch \
    PLAYWRIGHT_BROWSERS_PATH=/opt/browsers \
    PYTHONDONTWRITEBYTECODE=1 \
    HYPERFRAMES_TELEMETRY=0

# with-ca: trusts an extra CA (BuildKit secret "extra_ca") for one command, on networks that intercept TLS.
# The secret is mounted only while that command runs; it is never written into a layer.
COPY template/docker/with-ca /usr/local/bin/

# System libraries for headless Chrome, Python 3.11 (+ OpenMP for PyTorch) for whisperx, fonts for fallback text.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl xz-utils unzip python3 python3-venv libgomp1 \
      libgbm1 libnss3 libatk-bridge2.0-0 libdrm2 libxcomposite1 libxdamage1 libxrandr2 libcups2 libasound2 \
      libpangocairo-1.0-0 libxshmfence1 libgtk-3-0 fontconfig fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* && fc-cache -f

# One pinned static ffmpeg 8 per architecture (with zscale, needed for HDR → SDR), checksum-verified.
RUN --mount=type=secret,id=extra_ca \
    case "$TARGETARCH" in \
      amd64) FF_ARCH=linux64;    FF_SHA256="$FFMPEG_SHA256_AMD64" ;; \
      arm64) FF_ARCH=linuxarm64; FF_SHA256="$FFMPEG_SHA256_ARM64" ;; \
      *) echo "unsupported TARGETARCH '$TARGETARCH'" >&2; exit 1 ;; \
    esac \
    && with-ca curl -fsSL -o /tmp/ffmpeg.tar.xz "$FFMPEG_RELEASE/$FFMPEG_BUILD-$FF_ARCH-gpl-8.0.tar.xz" \
    && echo "$FF_SHA256  /tmp/ffmpeg.tar.xz" | sha256sum -c - \
    && tar -xJf /tmp/ffmpeg.tar.xz -C /usr/local/bin --strip-components=2 --wildcards '*/bin/ffmpeg' '*/bin/ffprobe' \
    && rm /tmp/ffmpeg.tar.xz \
    && ffmpeg -hide_banner -filters | grep -q " zscale " \
    && ffmpeg -hide_banner -encoders | grep -q libx264

# Pinned chrome-headless-shell: chrome-for-testing on amd64, Playwright's build on arm64
# (chrome-for-testing has no linux-arm64 build, and Debian's chromium crashes on arm64).
RUN --mount=type=secret,id=extra_ca \
    if [ "$TARGETARCH" = "amd64" ]; then \
      with-ca npx --yes @puppeteer/browsers install chrome-headless-shell@${CHROME_HEADLESS_SHELL} --path /opt/browsers; \
    else \
      with-ca npx --yes playwright-core@${PLAYWRIGHT_VERSION} install chromium-headless-shell; \
    fi \
    && SHELL_PATH=$(find /opt/browsers \( -name chrome-headless-shell -o -name headless_shell \) -type f | head -1) \
    && [ -n "$SHELL_PATH" ] && echo "$SHELL_PATH" > /etc/ft-chrome-path \
    && rm -rf /root/.npm

WORKDIR /app

# Node packages (HyperFrames) from the lockfile.
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=extra_ca with-ca npm ci --no-audit --no-fund && rm -rf /root/.npm

# Python packages: exactly the frozen list (--no-deps, so nothing unpinned sneaks in), CPU-only PyTorch (the CUDA
# builds are several GB and unused). Without torchcodec: it has no Linux arm64 build at this version, and pyannote
# only warns when it is missing (on macOS it fails to load too; transcription passes audio in memory).
COPY requirements.txt ./
RUN --mount=type=secret,id=extra_ca \
    python3 -m venv .venv \
    && with-ca .venv/bin/pip install --no-cache-dir --upgrade pip \
    && grep -v '^torchcodec==' requirements.txt > /tmp/requirements.txt \
    && with-ca .venv/bin/pip install --no-cache-dir --no-deps --timeout 300 --retries 10 --resume-retries 20 \
         --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple \
         -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && { .venv/bin/pip check | grep -v torchcodec || true; }

# Bake the transcription models in, so runs need no model downloads (and work offline).
COPY template/docker/warm_models.py /tmp/warm_models.py
RUN --mount=type=secret,id=extra_ca \
    HF_HUB_DISABLE_XET=1 with-ca .venv/bin/python /tmp/warm_models.py && rm /tmp/warm_models.py \
    && chown -R node:node /opt/models

# Editing-session tools for `ft dev` on the VM: tmux keeps Claude Code's Remote Control running, git and ssh let it
# commit and push reel edits. (Claude Code itself installs into the mounted home volume, so it can update itself.)
RUN apt-get update && apt-get install -y --no-install-recommends tmux git openssh-client \
    && rm -rf /var/lib/apt/lists/*

# The engine itself. Reels, live/ and credentials come in as mounts (npm run image -- run …).
# (Late in the file so editing the engine or the entry point does not redo the installs above.)
COPY template/docker/ft /usr/local/bin/
COPY template ./template
RUN mkdir -p reels live && chown node:node reels live

ENV HF_HUB_OFFLINE=1
USER node
ENTRYPOINT ["ft"]
CMD ["help"]
