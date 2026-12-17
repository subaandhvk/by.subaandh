// Strict CSV loader: columns from schema.json "x-reel.data". Fails on missing or non-numeric values. Never interpolates.
import fs from "node:fs";
import path from "node:path";

function parseLine(line) {
  const out = [];
  let cur = "", q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (q) {
      if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; }
      else if (ch === '"') q = false;
      else cur += ch;
    } else if (ch === '"') q = true;
    else if (ch === ",") { out.push(cur); cur = ""; }
    else cur += ch;
  }
  out.push(cur);
  return out.map((s) => s.trim());
}

const NUMERIC = /^-?\d+(\.\d+)?$/;

/**
 * @param spec { columns: {name: "number"|"string"}, min_rows?, max_rows? }
 * @returns array of row objects with numbers parsed.
 */
export function loadCSV(file, spec) {
  const name = path.basename(file);
  const lines = fs.readFileSync(file, "utf8").replace(/^﻿/, "").split(/\r?\n/).filter((l) => l.trim() !== "");
  if (!lines.length) throw new Error(`${name} is empty`);
  const header = parseLine(lines[0]).map((h) => h.toLowerCase());
  for (const col of Object.keys(spec.columns)) {
    if (!header.includes(col)) throw new Error(`${name}: missing column "${col}" (header: ${header.join(", ")})`);
  }
  const rows = [];
  for (let li = 1; li < lines.length; li++) {
    const cells = parseLine(lines[li]);
    const row = {};
    for (const [col, type] of Object.entries(spec.columns)) {
      const raw = cells[header.indexOf(col)];
      if (raw == null || raw === "") throw new Error(`${name} line ${li + 1}: missing value for "${col}" — fill it in from your records (values are never interpolated)`);
      if (type === "number") {
        if (!NUMERIC.test(raw)) throw new Error(`${name} line ${li + 1}: "${col}" = "${raw}" is not a plain number (use 1234.56 — no currency signs, spaces or thousands separators)`);
        row[col] = Number(raw);
      } else row[col] = raw;
    }
    rows.push(row);
  }
  if (spec.min_rows && rows.length < spec.min_rows) throw new Error(`${name}: needs at least ${spec.min_rows} rows (has ${rows.length})`);
  if (spec.max_rows && rows.length > spec.max_rows) throw new Error(`${name}: at most ${spec.max_rows} rows (has ${rows.length})`);
  return rows;
}
