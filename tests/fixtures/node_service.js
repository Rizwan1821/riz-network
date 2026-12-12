const http = require("node:http");
http.createServer((req, res) => {
  res.writeHead(process.env.APP_KIND === "node" ? 200 : 503);
  res.end("node");
}).listen(8080, "0.0.0.0");
