import assert from "node:assert/strict";
import test from "node:test";
import type { ApiRequestError, createApiClient as CreateApiClient } from "../web/app/api-client.mts";

const { createApiClient } = await import(new URL("../web/dist/app/api-client.mjs", import.meta.url).href) as {
  createApiClient: typeof CreateApiClient;
};

test("JSON requests preserve the API URL and same-origin security boundary", async () => {
  let observedUrl = "";
  let observedInit: RequestInit | undefined;
  const api = createApiClient(async (input, init) => {
    observedUrl = String(input);
    observedInit = init;
    return new Response('{"saved":true}', { status: 200 });
  });

  assert.deepEqual(await api("/projects", "POST", { name: "part" }), { saved: true });
  assert.equal(observedUrl, "/api/v1/projects");
  assert.equal(observedInit?.method, "POST");
  assert.equal(observedInit?.credentials, "same-origin");
  assert.equal(new Headers(observedInit?.headers).get("content-type"), "application/json");
  assert.equal(observedInit?.body, JSON.stringify({ name: "part" }));
});

test("binary requests omit JSON headers and malformed success bodies become empty records", async () => {
  let observedInit: RequestInit | undefined;
  const api = createApiClient(async (_input, init) => {
    observedInit = init;
    return new Response("not-json", { status: 200 });
  });
  const bytes = new Uint8Array([1, 2, 3]);

  assert.deepEqual(await api("/upload", "POST", bytes, true), {});
  assert.equal(observedInit?.body, bytes);
  assert.equal(new Headers(observedInit?.headers).has("content-type"), false);
});

test("HTTP errors retain status and parsed response data", async () => {
  const api = createApiClient(async () => new Response('{"detail":"conflict"}', { status: 409 }));

  await assert.rejects(api("/projects/p"), (error: unknown) => {
    assert.equal((error as ApiRequestError).status, 409);
    assert.deepEqual((error as ApiRequestError).data, { detail: "conflict" });
    return true;
  });
});

test("timed requests abort and report a timeout error", async () => {
  let aborted = false;
  const api = createApiClient((_input, init) => new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener("abort", () => {
      aborted = true;
      reject(new Error("aborted"));
    }, { once: true });
  }));

  await assert.rejects(api("/slow", "GET", null, false, 5), (error: unknown) => {
    assert.equal((error as Error).name, "TimeoutError");
    return true;
  });
  assert.equal(aborted, true);
});
