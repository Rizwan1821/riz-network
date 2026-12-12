# RIZ Network

Check local TCP listeners, HTTP readiness and HTTPS certificate expiry from a terminal. Inspect individual checks and alerts in a private browser session. The recovery workflow creates an encrypted snapshot and verifies every restored file in a new directory.

![Real loopback connect results from a local listener and a reserved port with no listener](screenshots/desktop.png)

## Scriptable listener check

After installing the locked dependencies inside a Python 3.12 virtual environment, point the probe at an explicitly maintained inventory:

```sh
python -m pip install -r requirements.lock
python run.py probe --inventory examples/services.json --data ./local-ops
python run.py probe --inventory examples/services.json --data ./local-ops --json
```

![Terminal output from a listening endpoint and a reserved port with no listener](screenshots/probe-cli.png)

Each invocation records a sample in the same database the operator console reads. Exit code `0` means every sampled endpoint passed its configured check, or that there were no unpaused endpoints. Code `1` means at least one unpaused endpoint failed its check. Code `2` indicates a configuration or storage error. The inventory accepts up to 24 named ports on IPv4 loopback. Give a changed endpoint a new name to keep its previous sample history separate.

## Application health

Existing name and port entries continue to use TCP. To check application readiness, specify a read-only route that accepts HEAD. For example, save the following as a private inventory and substitute your own local ports.

```json
[
  {"name":"API", "port":8080, "check":"http", "path":"/ready", "alert_after":2},
  {"name":"Private web", "port":8443, "check":"https", "path":"/health", "warn_days":14}
]
```

All connections go to 127.0.0.1. HTTPS requires a certificate valid for localhost under the Python environment's default trust store. Only a 2xx response passes. Redirects are never followed. A certificate renewal warning leaves a passing status intact. Invalid certificates fail the check. The CLI returns 1 on the first failed check even if the alert threshold is higher.

The last 100 samples per check determine failure streaks. Alerts appear in the command output and when the dashboard loads or refreshes. There is no external delivery. Pausing preserves history and suppresses alerts. See [deployment](docs/deployment.md) for limits and upgrade steps.

## Check a local name

Run `python resolve.py localhost --expect 127.0.0.1 --expect ::1` if you expect both IPv4 and IPv6 loopback. Omit the second address on IPv4-only hosts. The JSON result lists missing and unexpected addresses. Exit status is 0 for an exact match, 1 for a mismatch, resolution failure or three-second timeout, and 2 for invalid arguments.

Use only names you administer. This explicit terminal command uses the OS resolver, which may consult a hosts file, configured DNS servers or a private network. It never connects to returned addresses or changes the service inventory. The result describes this host's view. Local aliases such as portfolio.riz do not register a public domain or prove global reachability.

## Host a private application

[Run a reviewed application image](docs/private-apps.md) with a loopback Nginx proxy, per-release Docker isolation, health checks, bounded logs and rollback. The Linux supervisor runs separately from the web console.

## Host a static build locally

Use a dedicated directory containing only reviewed public assets. Add a UTF-8 file named `site.json` there listing the files to serve, for example `["index.html","app.css","app.js"]`. Use external scripts and stylesheets. Run the host separately from the private management console.

```sh
python host.py --root ./public --port 8080
python host.py --root ./public --port 8080 --control
```

The first command validates the build without opening a listener. The second waits for a terminal command. Type `start` and visit **http://127.0.0.1:8080/**. After editing your build, type `preview`, then `deploy`. Check the build digest and page. Type `rollback` to restore the previous in-memory build or `quit` to remove the listener. [Controls and limits](docs/deployment.md#static-host)

## Inspect or rehearse recovery

```sh
python run.py --data ./local-ops --inventory examples/services.json
python run.py --demo --port 8784
```

Use the operator URL printed at startup. Expand a service to inspect timestamps, check results and durations. The strip shows up to 20 recent samples and the retained percentage covers at most 100 samples. A successful TCP connect proves a listener accepted the connection. Application health and uptime between samples require separate checks.

Demo recovery writes a synthetic file. Create a snapshot, verify it and restore a copy. For a personal source, keep the passphrase file outside that source. For scheduled backup and restore procedures, see [deployment](docs/deployment.md). See also [tests](docs/testing.md) and [security boundaries](SECURITY.md).

## Optional network providers

`python providers.py` reports standalone prerequisites without contacting a provider. Use `python providers.py tailscale` or `python providers.py headscale` to check a trusted CLI installation. Add `--inspect` only for a network you administer. Add `--devices` only in a private terminal to view device and route details. [Provider support and limits](docs/providers.md)
