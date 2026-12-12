# Private application hosting on Linux

Use the foreground supervisor for a reviewed, stateless local application packaged as a Docker image. It serves one application per terminal. It needs a local Linux Docker Engine with the default Unix socket, IPv4 bridge routing and resource controls, plus Nginx on PATH. Docker Desktop, rootless network forwarding and remote engines have not been validated. Use a dedicated disposable host for the first trial.

## Prepare a release

1. Build and review the image separately on an isolated builder. Never build an untrusted checkout under the account that operates the console. Transfer the reviewed image to the application host. This supervisor does not accept Dockerfiles, shell commands, arbitrary mount paths, remote URLs or tags.
2. Use an image that works as UID and GID 65532 on a read-only filesystem. Listen on all container interfaces on an unprivileged port. Implement a fast HEAD /health returning 2xx only when ready. The container has a small ephemeral /tmp, no persistent volumes and no external network requirement. Bundle dependencies and static assets at build time. Node, Flask and FastAPI can use this contract. For React, serve the production build and its local API from the same image. The supervisor never executes npm or pip on the host.
3. As an unprivileged application operator, get the immutable image ID with `docker image inspect --format '{{.Id}}' your-reviewed-image`. Create an owner-only file outside the repository, for example `~/private/riz-app.json`, under umask 077. Replace the example image value with the complete ID. Use mode 0600 and one link.

```json
{"image":"sha256:REPLACE_WITH_64_LOWERCASE_HEX_DIGITS","port":8080,"environment":{"APP_MODE":"private"}}
```

The manifest is limited to 16 KiB. Environment names begin with APP_ and use uppercase letters, digits and underscores. Up to 32 printable ASCII values of 1–1024 characters are accepted. No expansion occurs. Values travel to Docker through standard input. Docker administrators can inspect the environment. Use narrowly scoped application credentials and keep the file private. Never supply host, console or network-provider credentials.

## Operate

```sh
python apps.py --manifest ~/private/riz-app.json --port 8786
python apps.py --manifest ~/private/riz-app.json --port 8786 --control
```

The first command validates and summarizes the manifest without starting Docker or Nginx. The second waits for local terminal input. Use the exact URL http://127.0.0.1:8786/ after start. A private listener is accessible to other local users. Applications requiring confidentiality must implement their own authentication. Do not forward this listener.

| Terminal command | Effect |
|---|---|
| preview | Re-read the manifest and print the image, port mapping and variable count. |
| start | Check the local port and deploy the initial release. |
| status | Check the active proxy and health endpoint. Report active, fallback and pending cleanup names. |
| deploy | Read the current manifest, create an isolated candidate, check its health and validate the Nginx config before cutover. |
| restart | Replace the active instance using its in-memory release definition. |
| rollback | Recheck the previous running instance and switch back. |
| logs | Return up to 200 recent events and request outcomes. |
| cleanup | Retry only failed cleanup. Keep the live and rollback instances running. |
| stop or remove | Stop the proxy first. Remove the managed containers and networks. Retry outstanding cleanup. |
| quit | Shut down and exit. EOF and Ctrl+C also trigger cleanup. |

Cutover restarts the dedicated proxy and can interrupt connections. A candidate failure before cutover leaves the old instance active. If the new proxy fails, the supervisor attempts to restart the old configuration. Check status after a failure. Rollback keeps one earlier container running, so both versions can perform work. Avoid background workers, irreversible migrations or shared writable state. Allow capacity for three instances during a replacement. Keep the previous manifest and immutable image for restart after a crash.

If Docker loses a create or remove reply, the live supervisor reconciles the exact generated name and ownership label. Only one matching full ID is accepted. A conflicting result keeps cleanup pending and blocks deployment. Review the resources on the host before retrying with `cleanup`. An empty lookup cannot rule out a late daemon operation.

A daemon outage or forced termination may leave resources. Record the instance names printed by status. Review exact matching `riz.instance` labels in Docker before manual cleanup. Never prune the whole daemon. No persistent service, public route or external provider is configured. The console's existing HTTP inventory can check the local port and /health independently.

## Boundaries

The application supervisor has Docker privileges. Use a separate OS account from the web console, with no console data access. The supervisor does not accept browser commands. The private Nginx process receives generated configuration only. The daemon creates an internal bridge per instance with no published container port or host bind mounts. An internal bridge still permits access to the bridge host. Keep privileged host listeners off bridge interfaces. Containers share the host kernel. Treat Docker access as privileged and use only reviewed images.

The proxy emits response code and elapsed seconds to a bounded in-memory journal. The supervisor adds deployment events with a random instance name and UTC time. Request paths, headers, bodies, engine diagnostics and application stdout/stderr are excluded. Docker logging is disabled. Logs disappear when the process exits. The host is designed for trusted operators and private HTTP applications, without automatic public exposure or WebSocket configuration.

## Browser access and the React example

Type the exact loopback URL into the address bar. The proxy checks the Host header, rejects a supplied Origin other than its own HTTP origin, and accepts Fetch Metadata only for same-origin requests or direct navigation. Other local ports, framed use and links from other sites may now return 403. Serve the client and API on the same port and use relative API paths. This configuration is deliberately local. It cannot be reused unmodified behind a remote ingress.

Command-line clients can omit these browser headers. Local processes can still reach the application. The app must enforce its own authentication, authorization and request forgery protections. Never place mutually untrusted applications on a reused origin. Browsers can retain cookies and local storage across deployments.

The synthetic example in tests/fixtures builds a React client separately. Its Node service handles the page, bundle, health check and a same-origin POST. To exercise just that example on a disposable Linux runner, use Node 24 and Chrome. In tests/fixtures run `npm ci --ignore-scripts --no-audit`, `npm audit`, and `npm run build`. Run `APP_KIND=node node node_service.js` and in another terminal run `RIZ_TEST_CHROME="$(command -v google-chrome)" node browser.mjs 8080` from the same directory. Stop the example with Ctrl+C. That direct check omits Docker and Nginx. The Linux workflow builds the test image, runs the same browser assertion through the supervisor, then exercises failed deployment and rollback. React and browser tooling are test-only dependencies.
