#!/bin/bash
# Runs as root on every boot of the editing VM (GCE startup script, set by template/cloud/vm/create.sh).
# Idempotent: installs only what is missing.
#
#   1. Docker, git, Tailscale
#   2. user "ft" (uid 1000, same as the image's user) with an SSH deploy key for the GitHub repo
#   3. the repo at /srv/ft (clone once, then fast-forward when the working tree is clean)
#   4. the engine image, rebuilt only when Dockerfile / requirements / lockfile / template/docker change
#   5. the dev container "ft-dev": repo mounted at /work, Claude Code with Remote Control, preview on
#      127.0.0.1:3002 → shared on the tailnet with `tailscale serve`
#   0. the idle stop, armed first: a timer every 5 minutes; after ft-idle-minutes (default 30) without activity
#      it powers off
#   3b. autosave: at every shutdown (idle stop included) the VM's work is pushed to GitHub: new commits to their
#      branch, uncommitted work as a snapshot on the branch "vm-autosave"
# Log: journalctl -u google-startup-scripts   (or: npm run vm -- log)
set -uo pipefail

meta() { curl -fsS -H "Metadata-Flavor: Google" "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1" 2>/dev/null || true; }
log() { echo "ft-startup: $*"; }

REPO="$(meta ft-repo)"
IDLE_MINUTES="$(meta ft-idle-minutes)"; IDLE_MINUTES="${IDLE_MINUTES:-30}"
SRC=/srv/ft
IMAGE=ft-reels:latest

# ---------------------------------------------------------------- 0. idle stop (first, so it is armed even if a later step fails)
install -d /var/lib/ft-idle
date +%s > /var/lib/ft-idle/last
cat > /usr/local/sbin/ft-idle-check <<'EOF'
#!/bin/bash
# Power off after IDLE_MINUTES without activity. Activity = any of:
#   Claude conversation written in the last 10 min · a build/render/transcription running in ft-dev ·
#   > 1 MB over Tailscale since the last check (someone watching the preview) · an SSH login ·
#   this boot script or an image build still running.
IDLE_MINUTES="${1:-30}"
STATE=/var/lib/ft-idle
now=$(date +%s); active=""
find /var/lib/docker/volumes/ft-home/_data/.claude/projects -name '*.jsonl' -mmin -10 2>/dev/null | grep -q . && active="claude"
docker top ft-dev -eo args 2>/dev/null | grep -Eq 'ffmpeg|hyperframes (render|snapshot)|transcribe\.py|assets/cli\.py|tracker/cli\.py' && active="${active} work"
bytes=$(( $(cat /sys/class/net/tailscale0/statistics/rx_bytes 2>/dev/null || echo 0) + $(cat /sys/class/net/tailscale0/statistics/tx_bytes 2>/dev/null || echo 0) ))
prev=$(cat "$STATE/bytes" 2>/dev/null || echo "$bytes"); echo "$bytes" > "$STATE/bytes"
[ $((bytes - prev)) -gt 1000000 ] && active="${active} tailnet"
[ -n "$(who)" ] && active="${active} ssh"
pgrep -f 'google_metadata_script_runner|docker build' >/dev/null && active="${active} setup"
if [ -n "$active" ]; then echo "$now" > "$STATE/last"; exit 0; fi
last=$(cat "$STATE/last" 2>/dev/null || echo "$now")
if [ $((now - last)) -ge $((IDLE_MINUTES * 60)) ]; then
  logger -t ft-idle "no activity for ${IDLE_MINUTES} min: powering off"
  systemctl poweroff
fi
EOF
chmod 755 /usr/local/sbin/ft-idle-check
cat > /etc/systemd/system/ft-idle.service <<EOF
[Unit]
Description=Stop the editing VM when idle
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/ft-idle-check $IDLE_MINUTES
EOF
cat > /etc/systemd/system/ft-idle.timer <<'EOF'
[Unit]
Description=Check every 5 minutes whether the editing VM is idle
[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload && systemctl enable --now ft-idle.timer >/dev/null
log "idle stop armed: ${IDLE_MINUTES} min"

# ---------------------------------------------------------------- 1. packages
if ! command -v docker >/dev/null || ! command -v git >/dev/null; then
  log "installing docker, git"
  apt-get update -q && apt-get install -yq --no-install-recommends docker.io git ca-certificates curl jq
  systemctl enable --now docker
fi
if ! command -v tailscale >/dev/null; then
  log "installing tailscale"
  curl -fsSL https://tailscale.com/install.sh | sh
fi

# ---------------------------------------------------------------- 2. user + deploy key
if ! id ft >/dev/null 2>&1; then
  useradd -m -u 1000 -s /bin/bash -G docker ft
fi
FT_UID="$(id -u ft)"; FT_GID="$(id -g ft)"
if [ ! -f /home/ft/.ssh/id_ed25519 ]; then
  sudo -u ft mkdir -p -m 700 /home/ft/.ssh
  sudo -u ft ssh-keygen -q -t ed25519 -N "" -C "ft-editor deploy key" -f /home/ft/.ssh/id_ed25519
  ssh-keyscan -t ed25519 github.com 2>/dev/null | sudo -u ft tee /home/ft/.ssh/known_hosts >/dev/null
fi

# ---------------------------------------------------------------- 3. repo
mkdir -p "$SRC" && chown ft:ft "$SRC"
if [ ! -d "$SRC/.git" ]; then
  if ! sudo -u ft git clone -q "$REPO" "$SRC" 2>/tmp/ft-clone.err; then
    log "could not clone $REPO. Add this deploy key to the GitHub repo (Settings → Deploy keys, allow write):"
    cat /home/ft/.ssh/id_ed25519.pub
    log "then run: sudo google_metadata_script_runner startup"
    exit 0
  fi
elif [ -z "$(sudo -u ft git -C "$SRC" status --porcelain)" ]; then
  sudo -u ft git -C "$SRC" pull -q --ff-only || log "git pull skipped (branch diverged)"
else
  log "working tree has changes: not pulling"
fi
sudo -u ft git -C "$SRC" config user.name >/dev/null || sudo -u ft git -C "$SRC" config user.name "ft-editor (VM)"
sudo -u ft git -C "$SRC" config user.email >/dev/null || sudo -u ft git -C "$SRC" config user.email "ft-editor@users.noreply.github.com"
install -d -o ft -g ft "$SRC/reels" "$SRC/live"

# ---------------------------------------------------------------- 3b. push the work to GitHub at every shutdown
# The idle stop, `npm run vm -- stop` and the console's Stop all shut down cleanly, so this runs before the network
# goes down. On demand: `npm run vm -- save`.
cat > /usr/local/sbin/ft-autosave <<'EOF'
#!/bin/bash
# Push the editing VM's work to GitHub. Runs as user ft.
#   1. commits on the current branch that GitHub doesn't have yet: pushed (fast-forward only, never forced)
#   2. uncommitted work (edits and new files; .gitignore respected, files over 20 MB left out): one snapshot commit
#      on top of the branch, force-pushed to the branch "vm-autosave". With nothing uncommitted, vm-autosave is the
#      branch itself. The working tree, the index and the branch are not touched.
set -uo pipefail
cd /srv/ft || exit 0
say() { logger -t ft-autosave "$*"; echo "ft-autosave: $*"; }
branch="$(git symbolic-ref -q --short HEAD)" || { say "detached HEAD: nothing pushed"; exit 0; }
if out="$(git push -q origin "HEAD:refs/heads/$branch" 2>&1)"; then
  say "$branch: on GitHub ($(git rev-parse --short HEAD))"
else
  say "$branch: not pushed (pull first if GitHub has newer commits): $(echo "$out" | grep -m1 -E 'rejected|error|fatal')"
fi
idx="$(mktemp)"; trap 'rm -f "$idx"' EXIT
cp .git/index "$idx"
export GIT_INDEX_FILE="$idx"
git add -u
skipped=()
while IFS= read -r -d '' f; do
  if [ "$(stat -c %s "$f" 2>/dev/null || echo 0)" -le 20971520 ]; then git add -- "$f"; else skipped+=("$f"); fi
done < <(git ls-files -z --others --exclude-standard)
tree="$(git write-tree)"
if [ "$tree" = "$(git rev-parse 'HEAD^{tree}')" ]; then
  snap="$(git rev-parse HEAD)"; what="nothing uncommitted"
else
  snap="$(git commit-tree "$tree" -p HEAD -m "VM autosave $(date -u +%FT%TZ): uncommitted work on $branch")"
  what="$(git diff --shortstat HEAD "$snap" | sed 's/^ *//')"
fi
if out="$(git push -q --force origin "$snap:refs/heads/vm-autosave" 2>&1)"; then
  say "vm-autosave: $what"
else
  say "vm-autosave: not pushed: $(echo "$out" | head -1)"; exit 1
fi
[ ${#skipped[@]} -eq 0 ] || say "left out (over 20 MB): ${skipped[*]}"
EOF
chmod 755 /usr/local/sbin/ft-autosave
cat > /etc/systemd/system/ft-autosave.service <<'EOF'
[Unit]
Description=Push the editing VM's work to GitHub at shutdown
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
User=ft
ExecStart=/bin/true
ExecStop=/usr/local/sbin/ft-autosave
TimeoutStopSec=60

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload && systemctl enable ft-autosave.service >/dev/null 2>&1 && systemctl start ft-autosave.service
log "autosave at shutdown armed (branch vm-autosave)"

# ---------------------------------------------------------------- 4. image
HASH="$(cd "$SRC" && cat Dockerfile .dockerignore requirements.txt package-lock.json template/docker/* | sha256sum | cut -c1-16)"
if [ "$(docker image inspect -f '{{index .Config.Labels "ft.hash"}}' "$IMAGE" 2>/dev/null)" != "$HASH" ]; then
  log "building $IMAGE ($HASH), ≈ 10–15 min the first time"
  DOCKER_BUILDKIT=1 docker build -q -t "$IMAGE" --label "ft.hash=$HASH" "$SRC" || { log "image build failed"; exit 1; }
  docker image prune -f >/dev/null
fi

# ---------------------------------------------------------------- 5. dev container
# The preview is reached from your devices at https://<this VM's tailnet name>; HyperFrames only answers requests
# for host names it is told about, so that name is passed in.
TS_HOST=""
if tailscale status >/dev/null 2>&1; then
  TS_HOST="$(tailscale status --json | jq -r .Self.DNSName | sed 's/\.$//')"
fi
docker volume create ft-home >/dev/null
docker run --rm --user 0 -v ft-home:/home/dev --entrypoint chown "$IMAGE" "$FT_UID:$FT_GID" /home/dev
docker rm -f ft-dev >/dev/null 2>&1 || true
# ssh looks for keys in the user's passwd home (/home/node for uid 1000 in the image), not $HOME: point git at the
# mounted deploy key and GitHub's host key, or every push from the container fails ("Host key verification failed").
docker run -d --name ft-dev --init --restart no \
  --user "$FT_UID:$FT_GID" -e HOME=/home/dev \
  -e GIT_SSH_COMMAND="ssh -i /home/dev/.ssh/id_ed25519 -o UserKnownHostsFile=/home/dev/.ssh/known_hosts -o IdentitiesOnly=yes" \
  -v "$SRC:/work" -v ft-home:/home/dev -v /home/ft/.ssh:/home/dev/.ssh:ro \
  -e FT_CREDENTIALS=metadata -e HYPERFRAMES_PREVIEW_HOST=0.0.0.0 \
  -e HYPERFRAMES_PREVIEW_ALLOWED_HOSTS="$TS_HOST" -e FT_PREVIEW_URL="${TS_HOST:+https://$TS_HOST}" \
  -p 127.0.0.1:3002:3002 \
  "$IMAGE" dev
log "dev container started"
if [ -n "$TS_HOST" ]; then
  if out=$(timeout 20 tailscale serve --bg 3002 2>&1); then
    log "preview shared on the tailnet: https://$TS_HOST"
  else
    log "preview not shared: $(echo "$out" | tr '\n' ' ')"
  fi
else
  log "tailscale not logged in yet: run 'sudo tailscale up' once"
fi

log "ready"
