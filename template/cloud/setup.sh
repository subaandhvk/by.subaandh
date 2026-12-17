#!/usr/bin/env bash
# One-time Google Cloud setup for the reels engine. Safe to run again: every step checks before it creates.
#
#   template/cloud/setup.sh [project] [bucket] [region]
#   defaults: subaandh-editor  by_subaandh  europe-west1   (by.subaandh shares ft.subaandh's project and service account)
#
# Creates:
#   - APIs: Cloud Storage, Google Sheets (tracker numbers), IAM
#   - bucket gs://<bucket>: private (public access prevention, uniform access), Autoclass (moves rarely used
#     media to cheaper storage by itself), soft delete kept at the default 7 days, cache/ deleted after 30 days
#   - service account ft-engine@<project>: object admin on that bucket only, no project-wide roles
#   - a key for it at ~/.config/ft-subaandh/engine-sa.json (chmod 600), outside the repo, only if none exists
# Then writes live/cloud.json.
set -euo pipefail
cd "$(dirname "$0")/../.."

PROJECT="${1:-subaandh-editor}"
BUCKET="${2:-by_subaandh}"
REGION="${3:-europe-west1}"
SA_NAME="ft-engine"
SA="${SA_NAME}@${PROJECT}.iam.gserviceaccount.com"
KEY_DIR="$HOME/.config/ft-subaandh"
KEY="$KEY_DIR/engine-sa.json"
G=(gcloud --project "$PROJECT" --quiet)

say() { printf '\033[1m▸ %s\033[0m\n' "$1"; }
ok()  { printf '  \033[32m✔\033[0m %s\n' "$1"; }

ACCOUNT="$(gcloud config get-value account 2>/dev/null)"
say "Project $PROJECT as $ACCOUNT"
"${G[@]}" projects describe "$PROJECT" --format="value(projectId)" >/dev/null

say "APIs"
"${G[@]}" services enable storage.googleapis.com sheets.googleapis.com iam.googleapis.com
ok "storage, sheets, iam"

say "Bucket gs://$BUCKET ($REGION)"
if "${G[@]}" storage buckets describe "gs://$BUCKET" --format="value(name)" >/dev/null 2>&1; then
  ok "exists"
else
  "${G[@]}" storage buckets create "gs://$BUCKET" --location="$REGION" \
    --uniform-bucket-level-access --public-access-prevention --enable-autoclass
  ok "created"
fi
LIFECYCLE="$(mktemp)"
cat > "$LIFECYCLE" <<'JSON'
{ "rule": [ { "action": { "type": "Delete" }, "condition": { "age": 30, "matchesPrefix": ["cache/"] } } ] }
JSON
"${G[@]}" storage buckets update "gs://$BUCKET" --lifecycle-file="$LIFECYCLE" >/dev/null
rm -f "$LIFECYCLE"
ok "private · Autoclass · cache/ expires after 30 days"

say "Service account $SA"
if "${G[@]}" iam service-accounts describe "$SA" >/dev/null 2>&1; then
  ok "exists"
else
  "${G[@]}" iam service-accounts create "$SA_NAME" --display-name="FT reels engine (bucket + tracker sheet, read/write media only)"
  ok "created"
fi
# New service accounts can take a few seconds to become visible to IAM.
for i in 1 2 3 4 5 6; do
  if "${G[@]}" storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA" \
       --role=roles/storage.objectAdmin >/dev/null 2>&1; then break; fi
  [ "$i" = 6 ] && { echo "could not grant bucket access to $SA" >&2; exit 1; }
  sleep 5
done
ok "roles/storage.objectAdmin on gs://$BUCKET only"

say "Key"
mkdir -p "$KEY_DIR" && chmod 700 "$KEY_DIR"
if [ -f "$KEY" ]; then
  ok "$KEY already exists (not replaced)"
else
  "${G[@]}" iam service-accounts keys create "$KEY" --iam-account="$SA"
  chmod 600 "$KEY"
  ok "$KEY (chmod 600)"
fi

say "live/cloud.json"
cat > live/cloud.json <<JSON
{
  "_help": "Where reel media is stored. README → Assets in Google Cloud Storage. The key file never goes in this repo.",
  "project": "$PROJECT",
  "bucket": "gs://$BUCKET",
  "credentials": "~/.config/ft-subaandh/engine-sa.json"
}
JSON
ok "written"
echo
echo "Next: npm run assets -- check"
echo "For tracker numbers, share the tracker sheet with $SA as Viewer."
