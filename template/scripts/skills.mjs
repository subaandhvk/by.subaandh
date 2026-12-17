#!/usr/bin/env node
// Claude Code skills, pinned in template/skills/skills.json.
//   npm run skills -- check                 what is installed, and at which commit
//   npm run skills -- install [<name>...]   install or update to the pinned commit (all by default)
//   npm run skills -- remove <name>         remove one this command installed
// A skill folder this command did not install is never touched (it has no .ft-skill.json).
// An entry with "local": "<folder in this repo>" instead of repo/commit is this repo's own skill: it is copied
// from that folder, and its "commit" is a hash of the folder's files, so a change there shows as an update.
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const LOCK = path.join(ROOT, "template", "skills", "skills.json");
const CACHE = path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"), "ft-subaandh", "skills");
const MARK = ".ft-skill.json";

const say = (s) => console.log(s);
const die = (s) => { console.error(`✖ ${s}`); process.exit(1); };
const git = (cwd, ...a) => execFileSync("git", a, { cwd, stdio: ["ignore", "pipe", "pipe"] }).toString().trim();

export function targetDir(s, root = ROOT, home = os.homedir()) {
  return s.target === "user" ? path.join(home, ".claude", "skills", s.name) : path.join(root, ".claude", "skills", s.name);
}

/** SKILL.md frontmatter with `disable-model-invocation: true` (manual skills), added once. */
export function manualOnly(md) {
  const m = md.match(/^---\n([\s\S]*?)\n---/);
  if (!m) throw new Error("SKILL.md has no frontmatter");
  if (/^disable-model-invocation:/m.test(m[1])) return md.replace(/^disable-model-invocation:.*$/m, "disable-model-invocation: true");
  return md.replace(/^---\n/, "---\ndisable-model-invocation: true\n");
}

function readLock() {
  const lock = JSON.parse(fs.readFileSync(LOCK, "utf8"));
  for (const s of lock.skills) {
    if (s.local) {
      if (!fs.existsSync(path.join(ROOT, s.local, "SKILL.md"))) die(`${s.name}: no SKILL.md in ${s.local}`);
      s.commit = localHash(path.join(ROOT, s.local));
      s.repo = s.local;
    } else if (!/^[0-9a-f]{40}$/.test(s.commit)) die(`${s.name}: commit must be a full 40-character sha`);
    if (!["project", "user"].includes(s.target)) die(`${s.name}: target must be project or user`);
    if (!["auto", "manual"].includes(s.invoke)) die(`${s.name}: invoke must be auto or manual`);
  }
  return lock.skills;
}

/** A hash of a folder's files (names and contents), as a 40-character "commit" for a local skill. */
export function localHash(dir) {
  const h = crypto.createHash("sha1");
  const walk = (d) => {
    for (const n of fs.readdirSync(d).sort()) {
      if (n === "__pycache__" || n.startsWith(".")) continue;
      const p = path.join(d, n);
      if (fs.statSync(p).isDirectory()) walk(p);
      else h.update(path.relative(dir, p)).update("\0").update(fs.readFileSync(p));
    }
  };
  walk(dir);
  return h.digest("hex");
}

function marker(dir) {
  try { return JSON.parse(fs.readFileSync(path.join(dir, MARK), "utf8")); } catch { return null; }
}

/** A checkout of repo@commit limited to the paths needed, cached per repo. */
function checkout(s) {
  const dir = path.join(CACHE, s.repo.replace(/^https:\/\/github\.com\//, "").replace(/[^A-Za-z0-9._-]+/g, "__"));
  if (!fs.existsSync(path.join(dir, ".git"))) {
    fs.mkdirSync(dir, { recursive: true });
    git(dir, "init", "-q");
    git(dir, "remote", "add", "origin", s.repo);
  }
  const paths = s.path === "." ? (s.include || null) : [s.path];
  git(dir, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", s.commit);
  if (paths) { git(dir, "sparse-checkout", "init", "--no-cone"); git(dir, "sparse-checkout", "set", "--no-cone", ...paths.map((p) => `/${p}`)); }
  else if (fs.existsSync(path.join(dir, ".git", "info", "sparse-checkout"))) git(dir, "sparse-checkout", "disable");
  git(dir, "checkout", "-q", "--force", s.commit);
  return dir;
}

function install(s, force) {
  const dest = targetDir(s);
  const mk = marker(dest);
  if (fs.existsSync(dest) && !mk && !force) return say(`  ${s.name.padEnd(22)} left alone: ${dest} exists and was not installed by this command (--force to replace)`);
  if (mk && mk.commit === s.commit && mk.invoke === s.invoke) return say(`  ${s.name.padEnd(22)} up to date (${s.commit.slice(0, 7)})`);
  const src = s.local ? path.join(ROOT, s.local) : checkout(s);
  const from = s.local || s.path === "." ? src : path.join(src, s.path);
  if (!fs.existsSync(path.join(from, "SKILL.md"))) die(`${s.name}: no SKILL.md at ${s.repo} ${s.path} @ ${s.commit.slice(0, 7)}`);
  fs.rmSync(dest, { recursive: true, force: true });
  fs.mkdirSync(dest, { recursive: true });
  const items = s.path === "." && s.include ? s.include : fs.readdirSync(from);
  for (const it of items) {
    if (it === ".git" || it === "__pycache__") continue;
    const p = path.join(from, it);
    if (fs.existsSync(p)) fs.cpSync(p, path.join(dest, it), { recursive: true });
  }
  const md = path.join(dest, "SKILL.md");
  if (s.invoke === "manual") fs.writeFileSync(md, manualOnly(fs.readFileSync(md, "utf8")));
  fs.writeFileSync(path.join(dest, MARK), JSON.stringify({ name: s.name, repo: s.repo, commit: s.commit, invoke: s.invoke,
    installed: new Date().toISOString().slice(0, 10) }, null, 2) + "\n");
  say(`  ${s.name.padEnd(22)} installed ${s.commit.slice(0, 7)} → ${path.relative(ROOT, dest).startsWith("..") ? dest.replace(os.homedir(), "~") : path.relative(ROOT, dest)}${s.invoke === "manual" ? "  (manual: /" + s.name + ")" : ""}`);
}

function check(skills) {
  let bad = 0;
  for (const s of skills) {
    const mk = marker(targetDir(s));
    const state = !fs.existsSync(targetDir(s)) ? "missing" : !mk ? "not installed by this command"
      : mk.commit !== s.commit ? `at ${mk.commit.slice(0, 7)}, pinned ${s.commit.slice(0, 7)}` : mk.invoke !== s.invoke ? "invoke setting changed" : "ok";
    if (state !== "ok") bad++;
    say(`  ${s.name.padEnd(22)} ${s.invoke.padEnd(6)} ${s.target.padEnd(7)} ${state}`);
  }
  if (bad) say(`\n${bad} to install or update: npm run skills -- install`);
  return bad;
}

function main(argv) {
  const [cmd = "check", ...rest] = argv;
  const force = rest.includes("--force");
  const names = rest.filter((a) => !a.startsWith("--"));
  const skills = readLock();
  const pick = names.length ? names.map((n) => skills.find((s) => s.name === n) || die(`unknown skill "${n}". Known: ${skills.map((s) => s.name).join(", ")}`)) : skills;
  if (cmd === "check") process.exitCode = check(pick) ? 1 : 0;
  else if (cmd === "install") { for (const s of pick) install(s, force); say("\nRestart Claude Code (or start a new session) to load new skills."); }
  else if (cmd === "remove") {
    if (!names.length) die("usage: npm run skills -- remove <name>");
    for (const s of pick) {
      const d = targetDir(s);
      if (!marker(d)) { say(`  ${s.name} left alone: not installed by this command`); continue; }
      fs.rmSync(d, { recursive: true, force: true });
      say(`  ${s.name} removed`);
    }
  } else die("usage: npm run skills -- check | install [<name>...] [--force] | remove <name>");
}

if (process.argv[1] && fs.realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) main(process.argv.slice(2));
