"""Where tracker data comes from: the live Google Sheet (default) or a folder of CSV exports.

Config: live/tracker.json, with environment overrides
  FT_TRACKER_SHEET_ID      spreadsheet id (the long id in the sheet's URL)
  FT_TRACKER_CREDENTIALS   (or FT_CREDENTIALS, shared with the media bucket) path to a service-account key file,
                           or "metadata" on a server with an attached
                           service account. Never falls back to the machine's default Google login.
  FT_TRACKER_SOURCE        a folder of <tab>.csv files to use instead of the sheet (tests, offline exports)
"""
import csv
import datetime as dt
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "live" / "tracker.json"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
API = "https://sheets.googleapis.com/v4/spreadsheets"


class TrackerError(Exception):
    pass


def load_config(path=CONFIG):
    path = Path(os.environ.get("FT_TRACKER_CONFIG") or path)
    if not path.exists():
        raise TrackerError(f"{path} is missing.")
    cfg = json.loads(path.read_text(encoding="utf8"))
    if os.environ.get("FT_CREDENTIALS"):
        cfg["credentials"] = os.environ["FT_CREDENTIALS"]
    for key, env in (("sheet_id", "FT_TRACKER_SHEET_ID"), ("credentials", "FT_TRACKER_CREDENTIALS"), ("source", "FT_TRACKER_SOURCE")):
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    return cfg


def open_source(cfg):
    if cfg.get("source"):
        folder = Path(os.path.expanduser(cfg["source"]))
        return CsvSource(folder if folder.is_absolute() else ROOT / folder)
    return SheetSource(cfg.get("sheet_id"), cfg.get("credentials"))


# ---------------------------------------------------------------- sources
class CsvSource:
    """One <tab>.csv per tab, e.g. 'NW History.csv'. Cells stay strings; the layout says how to read them."""

    def __init__(self, folder):
        if not folder.is_dir():
            raise TrackerError(f"tracker source folder {folder} does not exist")
        self.folder = folder

    def describe(self):
        return f"csv:{self.folder}"

    def tabs(self):
        return sorted(p.stem for p in self.folder.glob("*.csv"))

    def read(self, names):
        out = {}
        for n in names:
            p = self.folder / f"{n}.csv"
            if not p.exists():
                raise TrackerError(f"tab '{n}' not found: no {p}. Tabs: {', '.join(self.tabs()) or 'none'}")
            with p.open(encoding="utf-8-sig", newline="") as f:
                out[n] = [row for row in csv.reader(f)]
        return out


class SheetSource:
    """Google Sheets API, read-only scope. Numbers come back unformatted and dates as serial numbers."""

    def __init__(self, sheet_id, credentials):
        if not sheet_id:
            raise TrackerError('No sheet set. Put the spreadsheet id in live/tracker.json "sheet_id" '
                               "(or FT_TRACKER_SHEET_ID). README → Tracker numbers has the setup.")
        if not credentials:
            raise TrackerError('No credentials set: live/tracker.json "credentials" must point at a service-account key file.')
        self.sheet_id = sheet_id
        self.credentials = credentials
        self._session = None

    def describe(self):
        return "google-sheet"

    def session(self):
        if self._session:
            return self._session
        try:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account
        except ImportError:
            raise TrackerError("google-auth is not installed. Run ./setup.sh (or .venv/bin/pip install -r requirements.txt).")
        if self.credentials == "metadata":
            creds, _ = google.auth.default(scopes=SCOPES)
        else:
            key = Path(os.path.expanduser(self.credentials))
            if not key.exists():
                raise TrackerError(f"service-account key not found at {key}. Run template/cloud/setup.sh (README → Tracker numbers).")
            creds = service_account.Credentials.from_service_account_file(str(key), scopes=SCOPES)
            self.account = getattr(creds, "service_account_email", "the service account")
        self._session = AuthorizedSession(creds)
        return self._session

    def _get(self, url, params):
        import requests
        try:
            r = self.session().get(url, params=params, timeout=30)
        except requests.exceptions.SSLError as e:
            raise TrackerError(f"TLS error reaching Google ({e.__class__.__name__}). Behind a proxy? Set REQUESTS_CA_BUNDLE "
                               "(README → Troubleshooting).")
        except requests.exceptions.ConnectionError as e:
            raise TrackerError(f"could not reach Google Sheets: {e}")
        if r.status_code == 403:
            who = getattr(self, "account", "the service account")
            raise TrackerError(f"Google refused access (403). Share the sheet with {who} as Viewer, and enable the "
                               f"Google Sheets API in that service account's project.\n  {r.text[:300]}")
        if r.status_code == 404:
            raise TrackerError("sheet not found (404): check sheet_id in live/tracker.json.")
        if r.status_code == 400:
            raise TrackerError(f"Google rejected the request (400), usually a tab name that does not exist:\n  {r.text[:300]}")
        r.raise_for_status()
        return r.json()

    def tabs(self):
        j = self._get(f"{API}/{self.sheet_id}", {"fields": "sheets.properties.title"})
        return [s["properties"]["title"] for s in j.get("sheets", [])]

    def read(self, names):
        q = lambda n: "'" + n.replace("'", "''") + "'"
        params = [("ranges", q(n)) for n in names] + [
            ("valueRenderOption", "UNFORMATTED_VALUE"), ("dateTimeRenderOption", "SERIAL_NUMBER"), ("majorDimension", "ROWS")]
        j = self._get(f"{API}/{self.sheet_id}/values:batchGet", params)
        return {n: vr.get("values", []) for n, vr in zip(names, j.get("valueRanges", []))}


# ---------------------------------------------------------------- reading cells
_NUM_US = re.compile(r"^-?\d{1,3}(,\d{3})*(\.\d+)?$")
_NUM_EU = re.compile(r"^-?\d{1,3}(\.\d{3})*(,\d+)?$")
_NUM_PLAIN = re.compile(r"^-?\d+([.,]\d+)?$")
SERIAL_EPOCH = dt.date(1899, 12, 30)


def blank(v):
    return v is None or (isinstance(v, str) and v.strip() == "")


def to_number(v, where):
    if isinstance(v, bool):
        raise TrackerError(f"{where}: expected a number, got {v!r}")
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[€$£₹\s  ]", "", str(v))
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if _NUM_PLAIN.match(s):
        n = float(s.replace(",", "."))
    elif _NUM_US.match(s):
        n = float(s.replace(",", ""))
    elif _NUM_EU.match(s):
        n = float(s.replace(".", "").replace(",", "."))
    else:
        raise TrackerError(f"{where}: {v!r} is not a number")
    return -n if neg else n


def to_date(v, order, where):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return SERIAL_EPOCH + dt.timedelta(days=int(v))
    s = str(v).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", s)
    if m:
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        d, mo = (a, b) if order == "dmy" else (b, a)
        try:
            return dt.date(y, mo, d)
        except ValueError:
            pass
    raise TrackerError(f"{where}: {v!r} is not a date (expected YYYY-MM-DD or a {order} date)")


class Table:
    """Rows of one tab, read through the column names in the layout."""

    def __init__(self, name, rows, header_row=1):
        if len(rows) < header_row:
            raise TrackerError(f"tab '{name}' has no header row {header_row}")
        self.name = name
        self.header = [str(h).strip() for h in rows[header_row - 1]]
        self.rows = rows[header_row:]
        self.first_row = header_row + 1

    def index(self, col, section, key):
        if col not in self.header:
            raise TrackerError(f"live/tracker.json layout.{section}.{key} = {col!r}, but tab '{self.name}' has no such column. "
                               f"Columns: {', '.join(h for h in self.header if h) or 'none'}")
        return self.header.index(col)

    def cells(self, cols):
        """[(sheet row number, {key: raw cell})] for every row that is not entirely blank in `cols`."""
        idx = {k: i for k, i in cols.items()}
        out = []
        for n, row in enumerate(self.rows, start=self.first_row):
            cell = {k: (row[i] if i < len(row) else None) for k, i in idx.items()}
            if all(blank(v) for v in cell.values()):
                continue
            out.append((n, cell))
        return out
