import {
  $,
  el,
  api,
  form,
  field,
  input,
  select,
  button,
  section,
  empty,
  notify,
  attempt,
  download,
} from "./client.js";
const unit = (x) =>
  x == null ? "Unavailable" : (x / 1073741824).toFixed(1) + " GiB";
let selected = null;
async function render() {
  const s = await api("state"),
    m = s.metrics;
  $("role").textContent = "Local operator";
  const run = async (op, b = {}) => {
    const r = await api(op, b);
    await render();
    notify(r.note || "Probe history updated.");
  };
  const tables = s.services.map((service) => {
    const status = service.paused ? "Paused" : !service.last ? "Unprobed"
      : service.alerts.length ? "Alert"
      : service.last.up ? "Passed" : "Failed";
    const samples = service.samples.slice(0, 20).reverse();
    const strip = el("div", { class: "samples", "aria-hidden": "true" },
      samples.map((sample) => el("span", { class: sample.up ? "up" : "down" })));
    return el("details", { class: "service", open: service.name === selected || null },
      el("summary", {},
        el("strong", {}, service.name),
        el("code", {}, service.check.toUpperCase() + " 127.0.0.1:" + service.port),
        el("span", {}, status),
        strip),
      el("div", { class: "service-detail" },
        service.alerts.map((alert) => el("p", { role: "status" }, alert)),
        service.path ? el("p", {}, "HEAD ", el("code", {}, service.path)) : null,
        service.last?.expires
          ? el("p", {}, "Certificate expires " + new Date(service.last.expires * 1000).toISOString())
          : null,
        service.count
          ? el("p", {}, service.uptime + "% passed across " + service.count + " samples")
          : empty("No samples recorded."),
        button(service.paused ? "Resume monitoring" : "Pause monitoring", () =>
          run("toggle", { name: service.name })),
        service.samples.length ? el("table", {},
          el("caption", {}, "Check results, newest first"),
          el("thead", {}, el("tr", {}, ["Observed", "Result", "Duration"].map(
            (label) => el("th", { scope: "col" }, label)))),
          el("tbody", {}, service.samples.slice(0, 20).map((sample) =>
            el("tr", {}, el("td", {}, el("time", { datetime: sample.at }, sample.at)),
              el("td", {}, sample.result || (sample.up ? "Reachable" : "Unreachable")),
              el("td", {}, sample.ms.toFixed(2) + " ms"))))) : null));
  });
  tables.forEach((table, i) => table.addEventListener("toggle", () => {
    if (table.open) selected = s.services[i].name;
    else if (selected === s.services[i].name) selected = null;
  }));
  const services = section(
    "Loopback service inventory",
    button("Run local probes", () => run("probe")),
    s.services.length ? tables : empty("Add services to your local JSON inventory."),
  );
  const snapshots = section(
    "Recovery shelf",
    s.ready
      ? button("Create encrypted snapshot", () => run("backup"))
      : empty("Start with --source and --key-file to enable backups."),
    s.snapshots.length
      ? s.snapshots.map((n) =>
          el(
            "div",
            { class: "row" },
            el("p", {}, n),
            el(
              "div",
              { class: "actions" },
              button("Verify", () => run("verify", { name: n })),
              button("Restore new copy", () => run("restore", { name: n })),
            ),
          ),
        )
      : empty("No snapshots yet."),
  );
  $("app").replaceChildren(
    el(
      "div",
      { class: "host-readings" },
      [
        ["Disk free", unit(m.disk_free)],
        ["Available memory", unit(m.memory_free)],
        ["1-minute load", m.load1 ?? "Unavailable"],
      ].map(([k, v]) => section(k, el("strong", { class: "metric" }, v))),
    ),
    el(
      "div",
      { class: "ops-flow" },
      el(
        "div",
        {},
        services,
        s.services.length
          ? el(
              "details",
              { class: "panel" },
              el("summary", {}, "Record a deployment"),
              form(
                "Record release",
                [
                  field(
                    "Service",
                    select(
                      "name",
                      s.services.map((x) => x.name),
                    ),
                  ),
                  field(
                    "Version or change",
                    input("note", "text", { required: true }),
                  ),
                ],
                (b) => run("release", b),
              ),
            )
          : null,
      ),
      el(
        "div",
        {},
        snapshots,
        s.containers.length
          ? section(
              "Reported container state",
              s.containers.map((x) =>
                el(
                  "p",
                  {},
                  x.name +
                    " · " +
                    x.state +
                    " · " +
                    (x.stale ? "stale snapshot" : x.at),
                ),
              ),
            )
          : null,
        section(
          "Operations log",
          button("Export report", () =>
            download("operations.json", JSON.stringify(s, null, 2)),
          ),
          s.log.length
            ? s.log.map((x) =>
                el(
                  "div",
                  { class: "row" },
                  el("small", {}, x.at),
                  el("p", {}, x.item + " · " + x.note),
                ),
              )
            : empty("No operator actions yet."),
        ),
      ),
    ),
  );
}
attempt(render);
