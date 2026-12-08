import http from "node:http";
import net from "node:net";

const LISTEN_PORT = Number(process.env.PORT || 10000);
const BACKEND_PORT = Number(process.env.BACKEND_PORT || 8000);
const WEB_PORT = Number(process.env.WEB_PORT || 3001);

function isBackendPath(url = "") {
  return url === "/health" || url.startsWith("/health?") || url.startsWith("/api/v1/");
}

const server = http.createServer((req, res) => {
  const targetPort = isBackendPath(req.url || "") ? BACKEND_PORT : WEB_PORT;
  const proxyReq = http.request(
    {
      hostname: "127.0.0.1",
      port: targetPort,
      path: req.url,
      method: req.method,
      headers: {
        ...req.headers,
        host: req.headers.host || `127.0.0.1:${targetPort}`,
      },
    },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 502, proxyRes.headers);
      proxyRes.pipe(res);
    }
  );

  proxyReq.on("error", (err) => {
    if (!res.headersSent) {
      res.writeHead(502, { "Content-Type": "application/json" });
    }
    res.end(JSON.stringify({ status: "starting", detail: err.message }));
  });

  req.pipe(proxyReq);
});

server.on("upgrade", (req, clientSocket, head) => {
  const targetPort = isBackendPath(req.url || "") ? BACKEND_PORT : WEB_PORT;
  const upstream = net.connect(targetPort, "127.0.0.1", () => {
    const reqLine = `${req.method} ${req.url} HTTP/${req.httpVersion}\r\n`;
    const headerLines = Object.entries(req.headers)
      .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`)
      .join("\r\n");
    upstream.write(`${reqLine}${headerLines}\r\n\r\n`);
    if (head && head.length) upstream.write(head);
    clientSocket.pipe(upstream).pipe(clientSocket);
  });

  upstream.on("error", () => clientSocket.destroy());
  clientSocket.on("error", () => upstream.destroy());
});

server.listen(LISTEN_PORT, "0.0.0.0", () => {
  console.log(
    `[PulseDesk Gateway] Listening on 0.0.0.0:${LISTEN_PORT} -> API :${BACKEND_PORT}, Web :${WEB_PORT}`
  );
});
