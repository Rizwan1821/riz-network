import { chromium } from "playwright-core";
import assert from "node:assert/strict";

const port = Number(process.argv[2]);
assert(Number.isInteger(port) && port >= 1024 && port < 65536);
const site = "http://127.0.0.1:" + port;
const browser = await chromium.launch({executablePath: process.env.RIZ_TEST_CHROME});
try {
  const page = await browser.newPage();
  const unexpected = [];
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === site) return route.continue();
    unexpected.push(url.origin);
    return route.abort();
  });
  await page.goto(site, {timeout: 8000});
  await page.getByText("Node API ready", {exact: true}).waitFor({timeout: 5000});
  assert.deepEqual(unexpected, []);
} finally {
  await browser.close();
}
