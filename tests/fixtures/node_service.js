const http = require("node:http");
const client = require("node:fs").readFileSync(__dirname + "/client.js");
http.createServer((req, res) => {
  if (req.url === "/health") {
    res.writeHead(process.env.APP_KIND === "node" ? 200 : 503);
    return res.end("node");
  }
  if (req.url === "/" && req.method === "GET") {
    res.writeHead(200, {"Content-Type": "text/html; charset=utf-8",
      "Content-Security-Policy": "default-src 'self'; base-uri 'none'"});
    return res.end('<!doctype html><title>Fixture</title><div id="root"></div><script src="/client.js"></script>');
  }
  if (req.url === "/client.js" && req.method === "GET") {
    res.writeHead(200, {"Content-Type": "text/javascript"});
    return res.end(client);
  }
  if (req.url === "/api/version" && req.method === "POST") {
    res.writeHead(200, {"Content-Type": "application/json"});
    return res.end(JSON.stringify({version: "Node API ready"}));
  }
  res.writeHead(404);
  res.end();
}).listen(Number(process.env.PORT || 8080), process.env.BIND || "127.0.0.1");
