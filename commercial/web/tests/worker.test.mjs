import { test } from "node:test";
import assert from "node:assert/strict";
import worker, { rangeFor } from "../worker.js";
test("private byte ranges, including Safari probing and suffixes", () => {
  assert.deepEqual(rangeFor("bytes=0-1", 4), { offset: 0, length: 2 });
  assert.deepEqual(rangeFor("bytes=-2", 4), { offset: 2, length: 2 });
  assert.deepEqual(rangeFor("bytes=2-", 4), { offset: 2, length: 2 });
  for (const raw of ["bytes=2-1", "bytes=-", "bytes=6-", "bytes=0-1,3-4"])
    assert.equal(rangeFor(raw, 4), null);
});
test("no R2 hit without a fresh permission check", async (t) => {
  let n = 0,
    allowed = false;
  const env = {
    API_ORIGIN: "https://example.test",
    WORKER_KEY: "x".repeat(32),
    PRIVATE_BOOKS: {
      async get(key, { range }) {
        assert.equal(key, "private.mp3");
        assert.equal(range.length, 2);
        n++;
        return { body: new Uint8Array([0, 5]) };
      },
    },
  };
  t.mock.method(globalThis, "fetch", async (url, { headers }) => {
    assert.equal(headers.get("X-Worker-Key"), env.WORKER_KEY);
    assert.match(url, /\/media-object$/);
    return allowed
      ? Response.json({ key: "private.mp3", size: 50 })
      : new Response(null, { status: 403 });
  });
  const req = new Request(
    "https://reader.test/api/v1/books/abc/chapters/3/audio",
    { headers: { Range: "bytes=0-1" } },
  );
  assert.equal((await worker.fetch(req, env)).status, 403);
  assert.equal(n, 0);
  allowed = true;
  const response = await worker.fetch(req, env);
  assert.equal(response.status, 206);
  assert.equal(n, 1);
  assert.equal(response.headers.get("Content-Range"), "bytes 0-1/50");
  assert.match(response.headers.get("Cache-Control"), /no-store/);
});

test("forward command keys without forwarding arbitrary headers", async (t) => {
  const key = "18d589c0-ec04-4033-b844-dc8cd99f6782";
  t.mock.method(globalThis, "fetch", async (_, { headers }) => {
    assert.equal(headers.get("Idempotency-Key"), key);
    assert.equal(headers.get("X-Worker-Key"), null);
    return Response.json({ ok: true });
  });
  const result = await worker.fetch(
    new Request("https://reader.test/api/v1/books", {
      method: "POST",
      headers: { "Idempotency-Key": key, "X-Worker-Key": "ignored" },
    }),
    { API_ORIGIN: "https://example.test" },
  );
  assert.equal(result.status, 200);
});
