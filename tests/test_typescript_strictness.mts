import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import test from "node:test";
import { resolve } from "node:path";
import * as ts from "typescript";

test("no first-party JavaScript source remains", () => {
  const files = execFileSync(
    "git",
    ["ls-files", "-co", "--exclude-standard", "--", "*.js", "*.jsx", "*.mjs", "*.cjs"],
    { encoding: "utf8" },
  )
    .split(/\r?\n/)
    .filter(Boolean)
    .filter((file) => ts.sys.fileExists(file))
    .sort();

  assert.deepEqual(files, []);
});

test("HTML loads only compiled JavaScript and has no inline scripts", () => {
  const violations: string[] = [];

  for (const file of ts.sys.readDirectory(resolve("web"), [".html"], ["dist/**"])) {
    const text = ts.sys.readFile(file);
    if (text === undefined) continue;

    for (const match of text.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
      const attributes = match[1];
      const body = match[2];
      assert.ok(attributes !== undefined);
      assert.ok(body !== undefined);
      const source = /\bsrc\s*=\s*(["'])([^"']+)\1/i.exec(attributes)?.[2];
      if (
        source === undefined ||
        !source.startsWith("/studio/dist/") ||
        !/\.(?:mjs|js)$/.test(source) ||
        body.trim() !== ""
      ) {
        violations.push(file);
      }
    }
    if (/\son[a-z][\w:-]*\s*=|\bjavascript\s*:/i.test(text)) violations.push(file);
  }

  assert.deepEqual(violations, []);
});

test("first-party TypeScript sources avoid explicit any", () => {
  const violations: string[] = [];

  for (const directory of ["web", "tests", "scripts"]) {
    const excludes = directory === "web" ? ["dist/**"] : undefined;
    for (const file of ts.sys.readDirectory(resolve(directory), [".ts", ".mts"], excludes)) {
      const text = ts.sys.readFile(file);
      if (text === undefined) continue;

      const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
      const visit = (node: ts.Node): void => {
        if (node.kind === ts.SyntaxKind.AnyKeyword) {
          const { line } = source.getLineAndCharacterOfPosition(node.getStart(source));
          violations.push(`${file}:${line + 1}`);
        }
        ts.forEachChild(node, visit);
      };
      visit(source);
    }
  }

  assert.deepEqual(violations, []);
});
