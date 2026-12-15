// The bucket has no public hostname. The API authorizes every range separately.
const privateHeaders = {
  "Cache-Control": "private, no-store",
  "Cross-Origin-Resource-Policy": "same-origin",
  "X-Content-Type-Options": "nosniff",
};
export function rangeFor(raw, size) {
  if (!raw) return { offset: 0, length: size };
  const [, start, end] = /^bytes=(\d{0,16})-(\d{0,16})$/.exec(raw) || [];
  if (!start && !end) return null;
  const offset = start ? Number(start) : Math.max(0, size - Number(end));
  const last = start && end ? Math.min(size - 1, Number(end)) : size - 1;
  return offset <= last ? { offset, length: last - offset + 1 } : null;
}
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) return env.ASSETS.fetch(request);
    const headers = new Headers();
    for (const name of [
      "Authorization",
      "Idempotency-Key",
      "Content-Type",
      "Range",
      "Stripe-Signature",
      "Cookie",
    ]) {
      if (request.headers.has(name))
        headers.set(name, request.headers.get(name));
    }
    const proxy = (path, init) =>
      fetch(new URL(env.API_ORIGIN).origin + path, {
        headers,
        redirect: "manual",
        ...init,
      });
    const audio = /^\/api\/v1\/books\/[a-f0-9-]+\/chapters\/\d+\/audio$/.test(
      url.pathname,
    );
    if (audio && ["GET", "HEAD"].includes(request.method)) {
      if (!env.WORKER_KEY || env.WORKER_KEY.length < 32)
        return new Response(null, { status: 503 });
      headers.set("X-Worker-Key", env.WORKER_KEY);
      const check = await proxy(url.pathname.replace(/audio$/, "media-object"));
      if (check.status !== 200)
        return new Response(null, {
          status: check.status,
          headers: privateHeaders,
        });
      const { key, size } = await check.json();
      const raw = request.headers.get("Range");
      const selection = rangeFor(raw, size);
      if (!selection)
        return new Response(null, {
          status: 416,
          headers: { ...privateHeaders, "Content-Range": "bytes */" + size },
        });
      const { offset, length } = selection;
      const responseHeaders = {
        ...privateHeaders,
        "Content-Type": "audio/mpeg",
        "Content-Length": String(length),
        "Accept-Ranges": "bytes",
      };
      if (raw)
        responseHeaders["Content-Range"] =
          "bytes " + offset + "-" + (offset + length - 1) + "/" + size;
      let stream = null;
      if (request.method !== "HEAD") {
        const object = await env.PRIVATE_BOOKS.get(key, { range: selection });
        if (!object)
          return new Response(null, { status: 404, headers: privateHeaders });
        stream = object.body;
      }
      return new Response(stream, {
        status: raw ? 206 : 200,
        headers: responseHeaders,
      });
    }
    const upstream = await proxy(url.pathname + url.search, {
      method: request.method,
      body: request.body,
    });
    const response = new Response(upstream.body, upstream);
    for (const [key, value] of Object.entries(privateHeaders))
      response.headers.set(key, value);
    return response;
  },
};
