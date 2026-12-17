#!/usr/bin/env node
// npm run all -- <id>   =  build + render
import { cli, reelIdFromArgs } from "./lib/util.mjs";
import { build } from "./build.mjs";
import { render } from "./render.mjs";

cli(async () => {
  const { id, dir } = reelIdFromArgs();
  const qi = process.argv.indexOf("--quality");
  await build(id, dir);
  await render(id, dir, { quality: qi > 0 ? process.argv[qi + 1] : undefined });
});
