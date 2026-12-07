import assert from "node:assert/strict";
import test from "node:test";
import { filterProjects, parseProjectAssets, readProjectSnapshot } from "../web/app/project-library.mts";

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
    ? { id: "part-a", name: "Part A", revision: 0 } : path.endsWith("/assets") ? {} : [];
  await assert.rejects(readProjectSnapshot(malformedAssets, "part-a"), /assets response must be an array/);
  const malformedWorkflow: (path: string) => Promise<unknown> = async path => path.endsWith("/workflows")
    ? [{ id: "job-a", type: "SMART_GPU_RECONSTRUCTION", status: "PAUSED" }]
    : path === "/projects/part-a" ? { id: "part-a", name: "Part A", revision: 0 } : [];
  await assert.rejects(readProjectSnapshot(malformedWorkflow, "part-a"), /missing required fields/);
});

test("project snapshots reject incomplete project and asset records", async () => {
  const projectResponse = { id: "part-a", name: "Part A", revision: 3 };
  const malformedProject = async (path: string): Promise<unknown> => path === "/projects/part-a"
    ? { id: "part-a" } : [];
  const malformedAsset = async (path: string): Promise<unknown> => path === "/projects/part-a"
    ? projectResponse : path.endsWith("/assets") ? [{ asset_id: "asset-a" }] : [];

  await assert.rejects(readProjectSnapshot(malformedProject, "part-a"), /detail response is missing required fields/);
  await assert.rejects(readProjectSnapshot(malformedAsset, "part-a"), /asset response is missing required fields/);
});

test("saved scan assets are validated before they are selected", () => {
  const asset = { asset_id: "asset-a", original_name: "part.ply", calibrated: false };
  assert.deepEqual(parseProjectAssets([asset]), [asset]);
  assert.throws(() => parseProjectAssets([{ asset_id: "asset-a" }]), /asset response is missing required fields/);
});
