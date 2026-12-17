#!/usr/bin/env node
// npm run numbers -- <command> …   → template/tracker/cli.py (tracker numbers for reels; run without a command for help)
// npm run test:numbers             → the tracker tests, on synthetic data
import path from "node:path";
import { run, pythonBin } from "./lib/util.mjs";

const argv = process.argv.slice(2);
const args = argv[0] === "--test"
  ? ["-m", "unittest", "discover", "-s", path.join("template", "tracker"), "-p", "test_*.py"]
  : [path.join("template", "tracker", "cli.py"), ...argv];
const r = run(pythonBin(), args, { inherit: true, allowFail: true });
process.exit(r.status ?? 1);
