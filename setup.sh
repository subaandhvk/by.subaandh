#!/usr/bin/env bash
# One-time setup on a new computer:  ./setup.sh
# Checks node / ffmpeg (+zscale) / python3, then installs npm + Python deps locally (node_modules/, .venv/).
set -u
cd "$(dirname "$0")"

ok()   { printf "  \033[32m✔\033[0m %s\n" "$1"; }
bad()  { printf "  \033[31m✖\033[0m %s\n" "$1"; MISSING+=("$2"); }
MISSING=()

echo "Checking tools…"

# Node 22+ (HyperFrames 0.9.94 requires >=22; the scripts themselves only need 18+)
if command -v node >/dev/null 2>&1; then
  NODE_MAJOR=$(node -p 'process.versions.node.split(".")[0]')
  if [ "$NODE_MAJOR" -ge 22 ]; then ok "node $(node -v)"; else bad "node $(node -v) — need 22+ (HyperFrames requirement)" "brew install node@22 && brew link --overwrite --force node@22"; fi
else bad "node not found" "brew install node@22 && brew link --overwrite --force node@22"; fi

# ffmpeg + ffprobe with zscale (HLG → SDR)
if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
  if ffmpeg -hide_banner -filters 2>/dev/null | grep -q " zscale "; then ok "ffmpeg $(ffmpeg -version | head -1 | awk '{print $3}') with zscale"
  else bad "ffmpeg has no zscale filter (needed for HLG→SDR)" "brew uninstall ffmpeg; brew tap homebrew-ffmpeg/ffmpeg && brew install homebrew-ffmpeg/ffmpeg/ffmpeg --with-zimg"; fi
else bad "ffmpeg/ffprobe not found" "brew install ffmpeg   # if zscale is missing afterwards: brew tap homebrew-ffmpeg/ffmpeg && brew install homebrew-ffmpeg/ffmpeg/ffmpeg --with-zimg"; fi

# python3 3.9–3.13 (whisperx)
if command -v python3 >/dev/null 2>&1; then
  PYV=$(python3 -c 'import sys;print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
  if python3 -c 'import sys;sys.exit(0 if (3,9)<=sys.version_info[:2]<=(3,13) else 1)'; then ok "python3 $PYV"
  else bad "python3 $PYV — whisperx needs 3.9–3.13" "brew install python@3.12"; fi
else bad "python3 not found" "brew install python@3.12"; fi

command -v zip >/dev/null 2>&1 && ok "zip" || bad "zip not found (npm run pack)" "brew install zip"

if [ ${#MISSING[@]} -gt 0 ]; then
  echo
  echo "Install the missing pieces, then run ./setup.sh again:"
  command -v brew >/dev/null 2>&1 || echo '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"   # Homebrew'
  for c in "${MISSING[@]}"; do echo "  $c"; done
  exit 1
fi

echo
echo "Installing npm packages (npm ci)…"
npm ci --no-audit --no-fund || { echo "npm ci failed"; exit 1; }

echo
echo "Installing Python packages into .venv (whisperx; first time takes a few minutes)…"
PY=python3
if command -v python3.12 >/dev/null 2>&1; then PY=python3.12; fi
[ -x .venv/bin/python ] || "$PY" -m venv .venv || { echo "could not create .venv"; exit 1; }
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements.txt || { echo "pip install failed (behind a corporate proxy? see README → Troubleshooting)"; exit 1; }
.venv/bin/python -c "import whisperx" && ok "whisperx"

echo
echo "Fetching the headless Chrome used for rendering…"
HYPERFRAMES_TELEMETRY=0 npx --no-install hyperframes browser ensure >/dev/null && ok "chrome for hyperframes"

echo
printf "\033[32mReady.\033[0m Try:  npm run placeholders -- example && npm run all -- example\n"
