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
async function render() {
  const s = await api("state"),
    m = s.metrics;
  $("role").textContent = "Local operator";
  const run = async (op, b = {}) => {
    const r = await api(op, b);
    await render();
    notify(r.note || "Probe history updated.");
  };
  const services = section(
    "Service reachability",
    button("Run local probes", () => run("probe")),
    s.services.length
      ? s.services.map((x) =>
          el(
            "article",
            { class: "row" },
            el("h3", {}, x.name),
            el(
              "p",
              {},
              el(
                "span",
                { class: "tag" },
                x.paused
                  ? "Paused"
                  : !x.last
                    ? "Unprobed"
                    : x.last.up
                      ? "Reachable"
                      : "Unreachable",
              ),
              "  127.0.0.1:" + x.port,
            ),
            el(
              "p",
              { class: "muted" },
              x.count
                ? x.uptime + "% successful across " + x.count + " probes"
                : "No observations yet.",
            ),
            button(x.paused ? "Resume monitoring" : "Pause monitoring", () =>
              run("toggle", { name: x.name }),
            ),
          ),
        )
      : empty("Add services to your local JSON inventory."),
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
      { class: "cards" },
      [
        ["Disk free", unit(m.disk_free)],
        ["Available memory", unit(m.memory_free)],
        ["1-minute load", m.load1 ?? "Unavailable"],
      ].map(([k, v]) => section(k, el("strong", { class: "metric" }, v))),
    ),
    el(
      "div",
      { class: "grid" },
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
