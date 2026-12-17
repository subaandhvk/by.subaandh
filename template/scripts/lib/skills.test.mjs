import { test } from "node:test";
import assert from "node:assert/strict";
import { manualOnly, targetDir } from "../skills.mjs";

test("skills: manual skills get disable-model-invocation once", () => {
  const md = "---\nname: x\ndescription: y\n---\n# body\n";
  const once = manualOnly(md);
  assert.match(once, /^---\ndisable-model-invocation: true\nname: x\n/);
  assert.equal(manualOnly(once), once);
  assert.equal(manualOnly("---\nname: x\ndisable-model-invocation: false\n---\n"), "---\nname: x\ndisable-model-invocation: true\n---\n");
  assert.throws(() => manualOnly("# no frontmatter"));
});

test("skills: project skills go in the repo, user skills in the home folder", () => {
  assert.equal(targetDir({ name: "a", target: "project" }, "/r", "/h"), "/r/.claude/skills/a");
  assert.equal(targetDir({ name: "b", target: "user" }, "/r", "/h"), "/h/.claude/skills/b");
});
