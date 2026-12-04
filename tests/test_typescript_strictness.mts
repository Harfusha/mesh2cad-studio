import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import test from "node:test";
import { resolve } from "node:path";
import * as ts from "typescript";

test("only known browser entry files remain as first-party JavaScript", () => {
  const files = execFileSync(
    "git",
    ["ls-files", "-co", "--exclude-standard", "--", "*.js", "*.jsx", "*.mjs", "*.cjs"],
    { encoding: "utf8" },
  )
    .split(/\r?\n/)
    .filter(Boolean)
    .filter((file) => ts.sys.fileExists(file))
    .sort();

  assert.deepEqual(files, ["web/app.js"]);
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
