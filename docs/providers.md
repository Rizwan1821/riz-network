# Read-only provider checks

Use a trusted installation and PATH. The command does not install software, authenticate a user, edit network configuration, advertise routes, change policy or expose an application. It is separate from the web console. No provider is required to run the standalone checks or hosting tools.

| Command | Evidence |
|---|---|
| python providers.py | Local platform, Docker socket path and relevant program presence. Engine permissions remain untested. |
| python providers.py tailscale | Client version and help for JSON status, Serve status and Funnel status. |
| python providers.py tailscale --inspect | Read client backend state. When running, report visible and online peer counts, reported key expiry and MagicDNS setting when present. |
| python providers.py headscale | Server CLI version, node listing, route listing, config check and policy read command discovery. |
| python providers.py headscale --inspect | Read authorized node inventory via the CLI's existing configuration. Show counts only. |

The available field describes the CLI adapter. Check inspection separately. A blocked inspection returns status 1 even if CLI support was detected. An offline or login-required client can successfully report its state. No account capability is inferred from help output. A Tailscale client may be connected to another control server. Its presence alone does not identify the coordinator.

Adding --devices to an inspection includes device names, addresses and provider-specific route fields. Tailscale reports only visible peers. Online status reflects control-plane state. A path hint for an active peer is a snapshot, not a latency or connectivity test. Idle peers have unknown paths. Headscale node data does not establish a direct or relayed path. Private identifiers can appear on screen in this mode. No provider responses are stored. Authentication URLs, raw endpoints, key objects, usernames and CLI diagnostics are excluded. Each CLI call has a five-second timeout and a 2 MiB output cap.

## Compatibility and operations

The parser attempts stable even-minor Tailscale 1.52–1.106 and Headscale 0.29.x subject to command discovery and output checks. Other versions fail closed until checked against their release schema. Local binary checks used Tailscale 1.106.5 and Headscale 0.29.8. Both returned real version and help output. No connected daemon or configured server was available. Connected responses were tested with synthetic fixtures. No live connectivity, ACL, account privilege, Serve or Funnel validation is claimed.

A Headscale operator must maintain a coordination server, trusted TLS, client enrollment, DNS, access rules, backups and version-compatible upgrades. Keep the server database and secrets separate from this console. Use provider-specific backup procedures for running databases. Do not copy them while they are changing. The current adapter does not provision a server, manage policy or assume support for Tailscale-hosted services. Network changes require separate approval and a tested rollback path.

A hosts-file alias works only where configured. Private DNS and MagicDNS names depend on the network and resolver. A provider-assigned ts.net name does not register a public .riz, .sai or .swrn domain. Global names require appropriate public DNS delegation. Connectivity, hosting, registration and provider plan costs depend on the deployment.

## References

- [Tailscale CLI](https://tailscale.com/docs/reference/tailscale-cli) and [status schema](https://github.com/tailscale/tailscale/blob/v1.106.5/ipn/ipnstate/ipnstate.go)
- [Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) and [Funnel](https://tailscale.com/docs/reference/tailscale-cli/funnel)
- [Headscale documentation](https://headscale.net/stable/) and [node schema](https://github.com/juanfont/headscale/blob/v0.29.8/proto/headscale/v1/node.proto)

## Local check history

For an optional history on POSIX systems, create a dedicated directory under a trusted, private parent. Use the same operating-system account for each invocation.

```sh
mkdir -m 700 "$HOME/riz-provider-history"
python providers.py tailscale --audit-dir "$HOME/riz-provider-history"
python providers.py headscale --audit-dir "$HOME/riz-provider-history"
python providers.py --history --audit-dir "$HOME/riz-provider-history"
```

Add `--inspect` to a provider command only when authorized to read its status. A requested check that cannot run, including a missing program, reports blocked. CLI discovery requires the complete subcommand and corresponding machine-readable flag. CLI support alone says nothing about permissions.

Only invocations with an audit directory write an event. The local SQLite file retains the newest 200 check outcomes, with UTC time, provider, CLI availability and inspection status. Device names, addresses, credentials and error text are excluded. Reading history does not run a provider. A storage error returns code 2. A read-only check may already have run when writing fails. The file is plaintext and owner-editable. It is a troubleshooting record, unsuitable for independent proof of past network state. Logical expiry cannot guarantee secure erasure from the filesystem or prior backups. On Windows omit the audit directory.
