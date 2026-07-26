import assert from "node:assert/strict";
import test from "node:test";

async function render() {
  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  const { default: worker } = await import(workerUrl.href);

  return worker.fetch(
    new Request("http://localhost/", {
      headers: { accept: "text/html" },
    }),
    {
      ASSETS: {
        fetch: async () => new Response("Not found", { status: 404 }),
      },
    },
    {
      waitUntil() {},
      passThroughOnException() {},
    },
  );
}

test("server-renders the Apex Live dashboard shell", async () => {
  const response = await render();
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);

  const html = await response.text();
  assert.match(html, /<title>Apex Live — Formula Racing Dashboard<\/title>/i);
  assert.match(html, /Apex Live/i);
  assert.match(html, /Sectors \/ Mini Sectors/i);
  assert.match(html, /<span>BEST<\/span><span>LAST<\/span>/i);
  assert.match(html, /Weather/i);
  assert.match(html, /Race Control/i);
  assert.match(html, /System Log/i);
  assert.match(html, /Display delay in seconds/i);
  assert.match(html, /CHAMP\./i);
  assert.match(html, /No demo fallback/i);
  assert.match(html, /Waiting for meeting/i);
  assert.doesNotMatch(html, /Hungarian Grand Prix|Hungaroring/i);
  assert.doesNotMatch(html, /Broadcast sync|Demo feed|track-stage/i);
  assert.doesNotMatch(html, /codex-preview|react-loading-skeleton/i);
});
