#!/usr/bin/env bash
# Create the on-demand editing VM. Safe to run again: every step checks before it creates.
#
#   template/cloud/vm/create.sh [project] [zone] [machine type]
#   defaults: subaandh-editor  europe-west1-b  e2-standard-4 (4 vCPU, 16 GB)
#
# What it makes:
#   - network ft-net with one subnet and ONE inbound rule: SSH from Google's IAP range only (no public ports;
#     the phone reaches the VM over Tailscale, which needs no inbound rule)
#   - VM ft-editor: Debian 12, 50 GB disk, runs as the ft-engine service account (bucket access, no key file),
#     startup script template/cloud/vm/startup.sh (Docker, Tailscale, repo, image, dev container, idle stop)
# Costs while running ≈ an e2-standard-4 per hour; while stopped only the disk. It stops itself when idle
# (startup.sh, ft-idle-minutes, default 30).
# Needs template/cloud/setup.sh to have run first (service account + bucket).
set -euo pipefail
cd "$(dirname "$0")/../../.."

PROJECT="${1:-subaandh-editor}"
ZONE="${2:-europe-west1-b}"
MACHINE="${3:-e2-standard-4}"
REGION="${ZONE%-*}"
NAME="ft-editor"
NET="ft-net"
SUBNET="ft-net-${REGION}"
SA="ft-engine@${PROJECT}.iam.gserviceaccount.com"
REPO="$(git remote get-url origin)"
G=(gcloud --project "$PROJECT" --quiet)

say() { printf '\033[1m▸ %s\033[0m\n' "$1"; }
ok()  { printf '  \033[32m✔\033[0m %s\n' "$1"; }

say "Project $PROJECT as $(gcloud config get-value account 2>/dev/null)"
"${G[@]}" iam service-accounts describe "$SA" --format="value(email)" >/dev/null \
  || { echo "Service account $SA not found: run template/cloud/setup.sh first." >&2; exit 1; }

say "APIs"
"${G[@]}" services enable compute.googleapis.com iap.googleapis.com
ok "compute, iap"

say "Network $NET"
if ! "${G[@]}" compute networks describe "$NET" >/dev/null 2>&1; then
  "${G[@]}" compute networks create "$NET" --subnet-mode=custom
fi
if ! "${G[@]}" compute networks subnets describe "$SUBNET" --region="$REGION" >/dev/null 2>&1; then
  "${G[@]}" compute networks subnets create "$SUBNET" --network="$NET" --region="$REGION" \
    --range=10.10.0.0/24 --enable-private-ip-google-access
fi
if ! "${G[@]}" compute firewall-rules describe "$NET-allow-iap-ssh" >/dev/null 2>&1; then
  "${G[@]}" compute firewall-rules create "$NET-allow-iap-ssh" --network="$NET" --direction=INGRESS \
    --action=ALLOW --rules=tcp:22 --source-ranges=35.235.240.0/20 --target-tags="$NAME"
fi
ok "only inbound rule: SSH from IAP (35.235.240.0/20)"

say "VM $NAME ($MACHINE, $ZONE)"
if "${G[@]}" compute instances describe "$NAME" --zone="$ZONE" >/dev/null 2>&1; then
  "${G[@]}" compute instances add-metadata "$NAME" --zone="$ZONE" \
    --metadata-from-file=startup-script=template/cloud/vm/startup.sh --metadata="ft-repo=$REPO"
  ok "exists: startup script updated"
else
  "${G[@]}" compute instances create "$NAME" --zone="$ZONE" --machine-type="$MACHINE" \
    --subnet="$SUBNET" --tags="$NAME" \
    --image-family=debian-12 --image-project=debian-cloud \
    --boot-disk-size=50GB --boot-disk-type=pd-balanced \
    --service-account="$SA" --scopes=cloud-platform \
    --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring \
    --metadata-from-file=startup-script=template/cloud/vm/startup.sh \
    --metadata="ft-repo=$REPO,ft-idle-minutes=30,enable-oslogin=TRUE"
  ok "created"
fi

cat <<EOF

The first boot installs Docker and Tailscale and prints a GitHub deploy key (≈ 3 min). Follow it with:
  npm run vm -- log
Then the one-time steps (README → Editing VM → Setup):
  npm run vm -- ssh          # sudo tailscale up · add the deploy key to GitHub · rerun the startup script
                             # (clones the repo, builds the image ≈ 10–15 min) · docker exec -it ft-dev ft login
EOF
