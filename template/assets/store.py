"""Where reel media is stored: a Google Cloud Storage bucket, or a plain folder (tests, offline mirror).

Config: live/cloud.json, with environment overrides
  FT_BUCKET        gs://<bucket>, or a folder path / file:///path for a local store
  FT_CREDENTIALS   path to a service-account key file, or "metadata" on a server with an attached service account.
                   Never falls back to this computer's default Google login.
  FT_CLOUD_CONFIG  another config file (tests)

Both stores speak the same small interface: list(prefix), download(name, dest), upload(src, name, md5, ...),
signed_url(name, hours), describe(). Object names are bucket paths like reels/<id>/takes/hook_1.mov.
"""
import base64
import datetime as dt
import hashlib
import json
import mimetypes
import os
import shutil
import warnings
from dataclasses import dataclass
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning, module="google")

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "live" / "cloud.json"
mimetypes.add_type("video/quicktime", ".mov")
mimetypes.add_type("audio/wav", ".wav")
mimetypes.add_type("image/heic", ".heic")


class StoreError(Exception):
    pass


@dataclass
class Remote:
    size: int
    md5: str            # base64, as Cloud Storage reports it
    generation: int = 0


def md5_file(path, chunk=8 << 20):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return base64.b64encode(h.digest()).decode()


def load_config(path=CONFIG):
    path = Path(os.environ.get("FT_CLOUD_CONFIG") or path)
    cfg = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    if os.environ.get("FT_BUCKET"):
        cfg["bucket"] = os.environ["FT_BUCKET"]
    if os.environ.get("FT_CREDENTIALS"):
        cfg["credentials"] = os.environ["FT_CREDENTIALS"]
    return cfg


def configured(cfg):
    return bool(cfg.get("bucket"))


def open_store(cfg):
    b = cfg.get("bucket")
    if not b:
        raise StoreError("No bucket configured: run template/cloud/setup.sh (writes live/cloud.json), or set FT_BUCKET.")
    if b.startswith("gs://"):
        return GcsStore(b[5:].strip("/"), cfg.get("credentials"), cfg.get("project"))
    p = Path(b[7:] if b.startswith("file://") else os.path.expanduser(b))
    return DirStore(p if p.is_absolute() else ROOT / p)


# ---------------------------------------------------------------- local folder
class DirStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def describe(self):
        return f"folder {self.root}"

    def identity(self):
        return "local files"

    def list(self, prefix):
        out = {}
        base = self.root / prefix
        if base.exists():
            for p in base.rglob("*"):
                if p.is_file():
                    out[p.relative_to(self.root).as_posix()] = Remote(p.stat().st_size, md5_file(p))
        return out

    def download(self, name, dest):
        src = self.root / name
        if not src.exists():
            raise StoreError(f"{name} not found in {self.describe()}")
        tmp = Path(str(dest) + ".part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)

    def upload(self, src, name, md5, replace=None):
        dst = self.root / name
        if replace is None and dst.exists():
            raise StoreError(f"{name} appeared in the store meanwhile; run status again")
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(dst) + ".part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)

    def signed_url(self, name, hours):
        p = self.root / name
        if not p.exists():
            raise StoreError(f"{name} not found in {self.describe()}")
        return p.as_uri()


# ---------------------------------------------------------------- Google Cloud Storage
class GcsStore:
    def __init__(self, bucket, credentials, project=None):
        if not credentials:
            raise StoreError('No credentials: live/cloud.json "credentials" must point at the service-account key '
                             "(template/cloud/setup.sh creates it), or be \"metadata\" on a server.")
        self.bucket_name = bucket
        self.credentials = credentials
        self.project = project
        self._bucket = None
        self._creds = None

    def describe(self):
        return f"gs://{self.bucket_name}"

    def _client(self):
        if self._bucket is not None:
            return self._bucket
        try:
            import google.auth
            from google.cloud import storage
            from google.oauth2 import service_account
        except ImportError:
            raise StoreError("google-cloud-storage is not installed. Run ./setup.sh (or .venv/bin/pip install -r requirements.txt).")
        if self.credentials == "metadata":
            creds, project = google.auth.default(scopes=["https://www.googleapis.com/auth/devstorage.read_write"])
            self.project = self.project or project
        else:
            key = Path(os.path.expanduser(self.credentials))
            if not key.exists():
                raise StoreError(f"service-account key not found at {key}. Run template/cloud/setup.sh.")
            creds = service_account.Credentials.from_service_account_file(str(key))
            self.project = self.project or creds.project_id
        self._creds = creds
        self._bucket = storage.Client(project=self.project, credentials=creds).bucket(self.bucket_name)
        return self._bucket

    def identity(self):
        self._client()
        return getattr(self._creds, "service_account_email", None) or "the machine's service account"

    def _call(self, fn, what):
        from google.api_core import exceptions as gx
        try:
            return fn()
        except gx.Forbidden as e:
            raise StoreError(f"{what}: access denied (403). {self.identity()} needs roles/storage.objectAdmin on "
                             f"{self.describe()} (template/cloud/setup.sh grants it).\n  {e.message}")
        except gx.NotFound as e:
            raise StoreError(f"{what}: not found (404): {e.message}")
        except gx.PreconditionFailed:
            raise StoreError(f"{what}: the object changed in the bucket meanwhile; run status again")
        except Exception as e:
            if "SSL" in type(e).__name__ or "SSL" in str(e)[:200]:
                raise StoreError(f"{what}: TLS error reaching Google. Behind a proxy? See README → Troubleshooting.")
            raise

    def list(self, prefix):
        b = self._client()
        blobs = self._call(lambda: list(b.client.list_blobs(b, prefix=prefix)), f"listing {prefix}")
        # Names ending in "/" are folder markers (made in the Console or by `assets mkdir`), not media.
        return {x.name: Remote(int(x.size or 0), x.md5_hash or "", int(x.generation or 0))
                for x in blobs if not x.name.endswith("/")}

    def download(self, name, dest):
        blob = self._client().blob(name)
        tmp = Path(str(dest) + ".part")
        try:
            self._call(lambda: blob.download_to_filename(str(tmp), checksum="md5", timeout=600), f"downloading {name}")
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)

    def upload(self, src, name, md5, replace=None):
        """replace=None → only if the object does not exist yet; replace=<generation> → only that version."""
        blob = self._client().blob(name)
        blob.content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        blob.md5_hash = md5
        gen = 0 if replace is None else replace
        self._call(lambda: blob.upload_from_filename(str(src), checksum="md5", if_generation_match=gen, timeout=600),
                   f"uploading {name}")

    def signed_url(self, name, hours):
        blob = self._client().blob(name)
        if not self._call(lambda: blob.exists(), f"checking {name}"):
            raise StoreError(f"{name} is not in {self.describe()}. Push it first: npm run assets -- push <id>")
        kw = {}
        if self.credentials == "metadata":
            import google.auth.transport.requests
            self._creds.refresh(google.auth.transport.requests.Request())
            kw = {"service_account_email": self._creds.service_account_email, "access_token": self._creds.token}
        return blob.generate_signed_url(version="v4", expiration=dt.timedelta(hours=hours), method="GET", **kw)
