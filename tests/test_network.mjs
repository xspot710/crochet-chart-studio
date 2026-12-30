import { test, afterEach } from "node:test";
import assert from "node:assert/strict";
import { ConnectionError, fetchJSON, fetchResponse } from "../static/network.mjs";

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });

test("stopped server gives actionable connection error", async () => {
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  await assert.rejects(fetchJSON("/api/generate"), error => {
    assert.ok(error instanceof ConnectionError);
    assert.match(error.message, /python app\.py/);
    assert.match(error.message, /重試/);
    return true;
  });
});

test("superseded requests remain aborts, not connection errors", async () => {
  const error = new DOMException("Aborted", "AbortError");
  globalThis.fetch = async () => { throw error; };
  await assert.rejects(fetchJSON("/api/generate"), actual => actual === error);
});

test("validation errors preserve server explanation", async () => {
  globalThis.fetch = async () => Response.json({error:"請使用小於 15 MB 的圖片。"}, {status:413});
  await assert.rejects(fetchJSON("/api/generate"), /15 MB/);
});

test("HTML server failures do not leak JSON parsing errors", async () => {
  globalThis.fetch = async () => new Response("<html>Server error</html>", {status:500});
  await assert.rejects(fetchJSON("/api/generate"), /500/);
});

test("a restart permits the same upload payload to be retried", async () => {
  const body = new FormData();
  body.append("image", new Blob(["image-data"]), "test.png");
  const options = {method:"POST", body};
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  await assert.rejects(fetchJSON("/api/generate", options), ConnectionError);
  globalThis.fetch = async (url, passed) => {
    assert.equal(passed.body, body);
    assert.equal(passed.body.get("image").name, "test.png");
    return Response.json({width:40,height:40});
  };
  assert.deepEqual(await fetchJSON("/api/generate", options), {width:40,height:40});
});

test("binary downloads remain supported", async () => {
  globalThis.fetch = async () => new Response(new Uint8Array([1,2,3]));
  const response = await fetchResponse("/api/export/png");
  assert.equal((await response.blob()).size, 3);
});

test("invalid success JSON has a readable error", async () => {
  globalThis.fetch = async () => new Response("<html>unexpected</html>");
  await assert.rejects(fetchJSON("/api/generate"), /資料不完整/);
});
