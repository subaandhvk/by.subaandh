#!/usr/bin/env node
// npm run assets -- <command> …   → template/assets/cli.py (reel media in Google Cloud Storage; no command = help)
// npm run test:assets              → the sync tests, against a local folder standing in for the bucket
import path from "node:path";
import { run, pythonBin } from "./lib/util.mjs";

const argv = process.argv.slice(2);
const args = argv[0] === "--test"
  ? ["-m", "unittest", "discover", "-s", path.join("template", "assets"), "-p", "test_*.py"]
  : [path.join("template", "assets", "cli.py"), ...argv];
const r = run(pythonBin(), args, { inherit: true, allowFail: true });
process.exit(r.status ?? 1);
