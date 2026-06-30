import { Router } from "express";
import http from "http";

const router = Router();

/**
 * GET /api/radio
 * Proxies the internal Icecast stream to the outside world.
 * Listeners connect here; the bot pushes audio to Icecast internally.
 */
router.get("/radio", (req, res) => {
  const icecastUrl = "http://localhost:8765/stream";

  const proxy = http.get(icecastUrl, (streamRes) => {
    // Forward audio headers from Icecast
    const contentType = streamRes.headers["content-type"] ?? "audio/mpeg";
    res.setHeader("Content-Type", contentType);
    res.setHeader("Cache-Control", "no-cache, no-store");
    res.setHeader("Connection", "keep-alive");
    res.setHeader("Transfer-Encoding", "chunked");
    res.setHeader("Access-Control-Allow-Origin", "*");

    if (streamRes.headers["icy-name"])
      res.setHeader("icy-name", streamRes.headers["icy-name"] as string);
    if (streamRes.headers["icy-br"])
      res.setHeader("icy-br", streamRes.headers["icy-br"] as string);

    res.status(200);
    streamRes.pipe(res);

    streamRes.on("error", () => res.end());
  });

  proxy.on("error", () => {
    if (!res.headersSent) {
      res.status(503).json({ error: "Radio station offline — start the Icecast workflow first." });
    }
  });

  // Clean up when listener disconnects
  req.on("close", () => proxy.destroy());
});

export default router;
