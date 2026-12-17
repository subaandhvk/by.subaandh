"""Tests for reel media sync, against a local folder standing in for the bucket. Run: npm run test:assets"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from store import DirStore, StoreError, load_config, md5_file, open_store  # noqa: E402
from sync import Checksums, is_media, local_media, local_path, plan  # noqa: E402

ROOT = HERE.parents[1]


class Basics(unittest.TestCase):
    def test_media_filter(self):
        self.assertTrue(is_media("hook_1.mov"))
        self.assertTrue(is_media("vo_1.WAV"))
        self.assertFalse(is_media("hook_placeholder.mp4"))
        self.assertFalse(is_media("vo_placeholder.words.json"))
        self.assertFalse(is_media(".DS_Store"))
        self.assertFalse(is_media("notes.txt"))

    def test_config_never_uses_default_login(self):
        os.environ["FT_CLOUD_CONFIG"] = "/nonexistent.json"
        try:
            os.environ["FT_BUCKET"] = "gs://some-bucket"
            os.environ.pop("FT_CREDENTIALS", None)
            with self.assertRaises(StoreError):
                open_store(load_config())
        finally:
            for k in ("FT_CLOUD_CONFIG", "FT_BUCKET"):
                os.environ.pop(k, None)


class Sync(unittest.TestCase):
    """A throwaway reel under reels/ and a folder store in a temp dir, driven through the real CLI."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.rid = "zz-test-assets"
        self.reel = ROOT / "reels" / self.rid
        shutil.rmtree(self.reel, ignore_errors=True)
        for d in ("takes", "vo", "broll", "build"):
            (self.reel / d).mkdir(parents=True)
        (self.reel / "reel.json").write_text('{"title": "t", "beats": []}')
        (self.reel / "takes" / "hook_1.mov").write_bytes(b"take one")
        (self.reel / "takes" / "hook_placeholder.mp4").write_bytes(b"fake")
        (self.reel / "vo" / "vo_1.wav").write_bytes(b"voice")
        (self.reel / "build" / f"{self.rid}_final.mp4").write_bytes(b"render v1")
        self.env = {**os.environ, "FT_CLOUD_CONFIG": "/nonexistent.json", "FT_BUCKET": str(self.tmp / "bucket"),
                    "XDG_CACHE_HOME": str(self.tmp / "cache")}
        self.env.pop("FT_CREDENTIALS", None)

    def tearDown(self):
        shutil.rmtree(self.reel, ignore_errors=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *a):
        r = subprocess.run([sys.executable, str(HERE / "cli.py"), *a], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def obj(self, rel):
        return self.tmp / "bucket" / "reels" / self.rid / rel

    def test_push_pull_round_trip(self):
        out = self.cli("push", self.rid)
        self.assertIn("3 file(s) to upload", out)
        self.assertIn("1 placeholder file(s) not uploaded", out)
        self.assertEqual(self.obj("takes/hook_1.mov").read_bytes(), b"take one")
        self.assertEqual(self.obj(f"renders/{self.rid}_final.mp4").read_bytes(), b"render v1")
        self.assertFalse(self.obj("takes/hook_placeholder.mp4").exists())

        # Media added in the bucket (e.g. from the phone) comes down; local media is never deleted.
        self.obj("broll/beach.mov").parent.mkdir(parents=True, exist_ok=True)
        self.obj("broll/beach.mov").write_bytes(b"from phone")
        (self.reel / "vo" / "vo_1.wav").unlink()
        out = self.cli("pull", self.rid)
        self.assertIn("2 file(s) to download", out)
        self.assertEqual((self.reel / "broll" / "beach.mov").read_bytes(), b"from phone")
        self.assertEqual((self.reel / "vo" / "vo_1.wav").read_bytes(), b"voice")
        self.assertTrue((self.reel / "takes" / "hook_placeholder.mp4").exists())
        self.assertIn("up to date", self.cli("pull", self.rid, "--auto"))

    def test_conflicts_need_force(self):
        self.cli("push", self.rid)
        time.sleep(0.01)
        (self.reel / "takes" / "hook_1.mov").write_bytes(b"re-exported take")
        out = self.cli("pull", self.rid)
        self.assertIn("differs from the bucket: kept the local file", out)
        self.assertEqual((self.reel / "takes" / "hook_1.mov").read_bytes(), b"re-exported take")
        out = self.cli("push", self.rid)
        self.assertIn("left the bucket's copy", out)
        self.assertEqual(self.obj("takes/hook_1.mov").read_bytes(), b"take one")
        self.cli("push", self.rid, "--force")
        self.assertEqual(self.obj("takes/hook_1.mov").read_bytes(), b"re-exported take")

    def test_new_render_always_replaces_the_old_one(self):
        self.cli("push", self.rid)
        (self.reel / "build" / f"{self.rid}_final.mp4").write_bytes(b"render v2")
        self.cli("push", self.rid)
        self.assertEqual(self.obj(f"renders/{self.rid}_final.mp4").read_bytes(), b"render v2")

    def test_status_and_link(self):
        self.cli("push", self.rid)
        (self.reel / "broll" / "new.mov").write_bytes(b"new")
        out = self.cli("status", self.rid)
        self.assertIn("broll/new.mov", out)
        self.assertIn("local only → push", out)
        self.assertIn("in sync", out)
        self.assertIn("file://", self.cli("link", self.rid))

    def test_episode_folders(self):
        d = ROOT / "episodes" / "zz-test-assets-ep"
        shutil.rmtree(d, ignore_errors=True)
        try:
            (d / "camera").mkdir(parents=True)
            (d / "episode.json").write_text('{"id": "zz-test-assets-ep", "title": "t"}')
            (d / "camera" / "A001.mov").write_bytes(b"camera one")
            (d / "takes").mkdir()                       # not an episode folder: ignored
            (d / "takes" / "x.mov").write_bytes(b"ignored")
            out = self.cli("push", "zz-test-assets-ep")
            self.assertIn("1 file(s) to upload", out)
            obj = self.tmp / "bucket" / "episodes" / "zz-test-assets-ep" / "camera" / "A001.mov"
            self.assertEqual(obj.read_bytes(), b"camera one")
            (d / "camera" / "A001.mov").unlink()
            self.cli("pull", "zz-test-assets-ep")
            self.assertEqual((d / "camera" / "A001.mov").read_bytes(), b"camera one")
            self.assertIn("episode", self.cli("ls"))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_checksum_cache(self):
        f = self.reel / "takes" / "hook_1.mov"
        sums = Checksums(self.tmp / "md5.json")
        self.assertEqual(sums.get(f), md5_file(f))
        sums.save()
        self.assertEqual(Checksums(self.tmp / "md5.json").get(f), md5_file(f))
        items = plan(self.reel, DirStore(self.tmp / "empty").list("reels/"), sums)
        self.assertEqual({i.name.split("/", 2)[2] for i in items}, {"takes/hook_1.mov", "vo/vo_1.wav"})
        self.assertEqual(set(local_media(self.reel)), {f"reels/{self.rid}/takes/hook_1.mov", f"reels/{self.rid}/vo/vo_1.wav"})

    def test_nested_broll(self):
        sub = self.reel / "broll" / "insta360"
        sub.mkdir(parents=True)
        (sub / "ride.mp4").write_bytes(b"ride")
        (self.reel / "broll" / ".hidden").mkdir()
        (self.reel / "broll" / ".hidden" / "x.mp4").write_bytes(b"x")
        (self.reel / "takes" / "sub").mkdir()
        (self.reel / "takes" / "sub" / "t.mov").write_bytes(b"t")
        names = set(local_media(self.reel))
        self.assertIn(f"reels/{self.rid}/broll/insta360/ride.mp4", names)
        self.assertNotIn(f"reels/{self.rid}/broll/.hidden/x.mp4", names)
        self.assertNotIn(f"reels/{self.rid}/takes/sub/t.mov", names)
        self.assertEqual(local_path(self.reel, f"reels/{self.rid}/broll/insta360/ride.mp4"), sub / "ride.mp4")
        self.assertIsNone(local_path(self.reel, f"reels/{self.rid}/broll/../takes/hook_1.mov"))
        self.assertIsNone(local_path(self.reel, f"reels/{self.rid}/takes/sub/t.mov"))


if __name__ == "__main__":
    unittest.main()
