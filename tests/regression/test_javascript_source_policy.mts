import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
import { test } from "node:test";

test("repository tracks no handwritten JavaScript sources", () => {
  const trackedPaths = execFileSync("git", ["ls-files", "-z"], {
    encoding: "utf8",
  })
    .split("\0")
    .filter(Boolean);
  const javascriptSources = trackedPaths.filter((path) =>
    /\.(?:js|jsx|mjs|cjs)$/iu.test(path),
  );

  assert.deepEqual(
    javascriptSources,
    [],
    `Tracked JavaScript sources found: ${javascriptSources.join(", ")}`,
  );
});
