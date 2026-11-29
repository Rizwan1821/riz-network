export const $ = (id) => document.getElementById(id);
const address = new URLSearchParams(location.hash.slice(1));
if (address.has("session")) {
  sessionStorage.setItem("session", address.get("session"));
  history.replaceState(null, "", location.pathname);
}
export async function api(action, data = {}) {
  const response = await fetch("/api/" + action, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Session": sessionStorage.getItem("session") || "",
    },
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed");
  if (action === "state") $("role").dataset.mode = result.mode;
  return result;
}
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else if (key === "checked" || key === "disabled")
      node[key] = Boolean(value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== undefined && child !== null && child !== false)
      node.append(child instanceof Node ? child : String(child));
  }
  return node;
}
let fieldNumber = 0;
export function field(label, input) {
  const id = "field-label-" + ++fieldNumber;
  input.setAttribute("aria-labelledby", id);
  return el("label", {}, el("span", { id }, label), input);
}
export const input = (name, type = "text", attrs = {}) =>
  el("input", { name, type, ...attrs });
export const select = (name, values) =>
  el(
    "select",
    { name },
    values.map((v) => {
      const [value, label] = Array.isArray(v) ? v : [v, v];
      return el("option", { value }, label);
    }),
  );
export const area = (name, attrs = {}) =>
  el("textarea", { name, rows: 3, ...attrs });
export function notify(message, error = false) {
  const status = $("status");
  status.textContent = message;
  status.className = error ? "error" : "";
}
export async function attempt(fn) {
  try {
    await fn();
  } catch (error) {
    notify(error.message, true);
  }
}
export function button(label, fn, style = "secondary") {
  return el(
    "button",
    {
      type: "button",
      class: style,
      onclick: (event) => {
        const btn = event.currentTarget;
        btn.disabled = true;
        attempt(fn).finally(() => {
          btn.disabled = false;
        });
      },
    },
    label,
  );
}
export function form(label, controls, submit) {
  const node = el(
    "form",
    {},
    controls,
    el("button", { type: "submit" }, label),
  );
  node.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(node));
    const send = node.querySelector("button[type=submit]");
    send.disabled = true;
    attempt(() => submit(data, node)).finally(() => {
      send.disabled = false;
    });
  });
  return node;
}
export function download(name, value, type = "application/json") {
  const url = URL.createObjectURL(new Blob([value], { type }));
  const link = el("a", { href: url, download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
export async function encode(file, limit = 5000000) {
  if (!file || !file.size || file.size > limit)
    throw new Error("Select a file within the displayed size limit.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 16384)
    binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return btoa(binary);
}
export function section(title, ...children) {
  return el("section", { class: "panel" }, el("h2", {}, title), children);
}
export function empty(message) {
  return el("p", { class: "muted" }, message);
}
