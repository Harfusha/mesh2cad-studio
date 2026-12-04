import assert from "node:assert/strict";
import test from "node:test";
import { filterProjects, readProjectSnapshot } from "../web/app/project-library.mts";

test("project search normalizes accents and case while preserving project records", () => {
  const project = { id: "part-a", name: "Motoru příruba" };
  assert.deepEqual(filterProjects([project], "MOTORU priruba"), [project]);
  assert.deepEqual(filterProjects([project], "missing"), []);
});

test("project search rejects malformed API lists", () => {
  assert.throws(() => filterProjects({}, "part"), /Project list response must be an array/);
  assert.throws(() => filterProjects([{ id: "missing-name" }], "part"), /missing its name/);
});

test("project snapshots reject malformed arrays and workflow records", async () => {
  const malformedAssets: (path: string) => Promise<unknown> = async path => path === "/projects/part-a"
    ? { id: "part-a" } : path.endsWith("/assets") ? {} : [];
  await assert.rejects(readProjectSnapshot(malformedAssets, "part-a"), /assets response must be an array/);
  const malformedWorkflow: (path: string) => Promise<unknown> = async path => path.endsWith("/workflows")
    ? [{ id: "job-a", type: "SMART_GPU_RECONSTRUCTION", status: "PAUSED" }]
    : path === "/projects/part-a" ? { id: "part-a" } : [];
  await assert.rejects(readProjectSnapshot(malformedWorkflow, "part-a"), /missing required fields/);
});
