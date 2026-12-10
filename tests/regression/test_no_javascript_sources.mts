import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import test from "node:test";

const repositoryRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

test("repository tracks no JavaScript source files", () => {
  const trackedPaths = execFileSync("git", ["ls-files", "-z"], {
    cwd: repositoryRoot,
    encoding: "utf8",
  })
    .split("\0")
    .filter((filePath) => filePath.length > 0);
  const javascriptPaths = trackedPaths.filter((filePath) =>
    /\.(?:cjs|js|jsx|mjs)$/iu.test(filePath),
  );

  assert.deepEqual(javascriptPaths, []);
});
