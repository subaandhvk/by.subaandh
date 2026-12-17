#!/usr/bin/env node
// The engine as a Linux container (Dockerfile at the repo root).
//
//   npm run image                                   build by-reels:latest for this machine's architecture
//   npm run image -- --platform linux/amd64         build for a typical cloud server
//   npm run image -- run <npm script> [args]        run inside the image, e.g.  run all example --quality draft
//                                                   mounts reels/ and live/, the key dir read-only, a cache volume
//
// Networks that intercept TLS (a company gateway) need their certificate while building. It is taken from
// FT_EXTRA_CA (a PEM file) or, on macOS, from the certificates installed in the System keychain, and passed as a
// BuildKit secret: used during the build only, never stored in the image. --no-extra-ca turns this off.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { ROOT, fail, cli, log, color } from "./lib/util.mjs";

const IMAGE = process.env.FT_IMAGE || "by-reels:latest";
const KEY_DIR = path.join(os.homedir(), ".config", "ft-subaandh");

function docker(args, opts = {}) {
  const r = spawnSync("docker", args, { stdio: "inherit", cwd: ROOT, ...opts });
  if (r.error) fail(`Could not run docker: ${r.error.message}. Is Docker running?`);
  return r.status ?? 1;
}

function extraCA(argv) {
  if (argv.includes("--no-extra-ca")) return null;
  if (process.env.FT_EXTRA_CA) {
    if (!fs.existsSync(process.env.FT_EXTRA_CA)) fail(`FT_EXTRA_CA=${process.env.FT_EXTRA_CA} does not exist`);
    return { file: process.env.FT_EXTRA_CA, cleanup: () => {} };
  }
  if (process.platform !== "darwin") return null;
  const r = spawnSync("security", ["find-certificate", "-a", "-p", "/Library/Keychains/System.keychain"], { encoding: "utf8" });
  const pem = r.status === 0 ? r.stdout : "";
  const n = (pem.match(/BEGIN CERTIFICATE/g) || []).length;
  if (!n) return null;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ft-ca-"));
  const file = path.join(dir, "extra-ca.pem");
  fs.writeFileSync(file, pem, { mode: 0o600 });
  log(color.dim(`  build-time CA: ${n} certificate(s) from the macOS System keychain (not stored in the image)`));
  return { file, cleanup: () => fs.rmSync(dir, { recursive: true, force: true }) };
}

function build(argv) {
  const pi = argv.indexOf("--platform");
  const platform = pi >= 0 ? argv[pi + 1] : null;
  const ca = extraCA(argv);
  const args = ["build", "-t", IMAGE, "--progress", "plain"];
  if (platform) args.push("--platform", platform);
  if (ca) args.push("--secret", `id=extra_ca,src=${ca.file}`);
  args.push(".");
  log(color.bold(`▸ docker ${args.join(" ")}`));
  try {
    const status = docker(args, { env: { ...process.env, DOCKER_BUILDKIT: "1" } });
    if (status !== 0) fail("docker build failed (see above).");
  } finally {
    ca?.cleanup();
  }
  log(color.green(`\n✔ ${IMAGE}`) + `   try: npm run image -- run test`);
}

function runIn(argv) {
  if (!argv.length) fail("usage: npm run image -- run <npm script> [args]   e.g. run all example --quality draft");
  const args = ["run", "--rm", "--init"];
  if (process.stdin.isTTY && process.stdout.isTTY) args.push("-it");
  args.push("-v", `${path.join(ROOT, "reels")}:/app/reels`, "-v", `${path.join(ROOT, "live")}:/app/live`,
    "-v", "by-reels-cache:/home/node/.cache");
  if (fs.existsSync(path.join(KEY_DIR, "engine-sa.json"))) {
    args.push("-v", `${KEY_DIR}:/secrets:ro`, "-e", "FT_CREDENTIALS=/secrets/engine-sa.json");
  }
  for (const k of ["FT_BUCKET", "FT_TRACKER_SHEET_ID", "REEL_WHISPER_MODEL"]) if (process.env[k]) args.push("-e", k);
  // On Linux hosts, write files as the calling user, not the image's user.
  if (process.platform === "linux") args.push("--user", `${process.getuid()}:${process.getgid()}`, "-e", "HOME=/tmp");
  args.push(IMAGE, ...argv);
  process.exit(docker(args));
}

cli(async () => {
  const argv = process.argv.slice(2);
  if (argv[0] === "run") return runIn(argv.slice(1));
  return build(argv);
});
