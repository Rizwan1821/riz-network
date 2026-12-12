# Operating RIZ Network

## Linux

Use a maintained Python 3.12 installation with venv support. From the project directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python run.py --demo --port 8784
```

On Windows, use the equivalent commands in the README. Select the extracted repository directory in **VS Code → File → Open Folder**. The integrated terminal opens in that directory.

## Configuration

For personal use create a dedicated source folder and a separate private key file with a single link, at most 64 KiB and at least 12 passphrase characters. Run `python run.py --port 8784 --source PATH_TO_SOURCE --key-file PATH_TO_KEY --inventory examples/services.json`. Configure optional read-only container observations with `--container-state FILE`. The input is an array of objects with `name`, `state`, and an ISO `at` timestamp with a UTC offset. Observations older than five minutes are marked stale.

The default store is under `~/.local/share/riz-network/demo` or `~/.local/share/riz-network/personal`. Pass `--data PATH` to choose another private directory. A mode marker prevents accidental opening of a demo store as a personal store. A different port can be supplied at startup. A stable port is preferable for browser persistence.

## Backup and update

Close the process with Ctrl+C. Back up the entire private data directory and any separately configured input/workspace directories that you need. Put backups on a separate protected device. Keep recovery credentials separately where applicable. Test restoration into a fresh directory before replacing working data.

Check out a new release in a separate directory, install its locked dependencies, and run the tests. Launch it with a copy of your data and a different port. Preserve the previous version and its matching backup for rollback. No paid service is needed to run the local workflow.

## Troubleshooting

If a browser shows an access error, open the full link from the current terminal. If the port is already in use, select another port or close the previous instance. If a role cannot view a record, check the launch role and the record's visibility. For permission or disk errors, choose a private writable data directory and confirm available disk space.

## Scheduling and access

Run a single verified backup manually with the same Python environment:

```sh
.venv/bin/python scheduled.py --source /path/to/source --repo /path/to/snapshots --key-file /path/to/private-passphrase
```

The example user service and timer in **examples/** call this command daily. Adjust their paths for your installation, copy both into `~/.config/systemd/user/`, then use `systemctl --user daemon-reload` and `systemctl --user enable --now riz-backup.timer`. Check `systemctl --user list-timers` and `journalctl --user -u riz-backup.service` after the first run. The user manager must be running. On Windows, Task Scheduler can run the same command with the venv Python executable. The published release tested the one-shot command. Installation of a persistent host timer is an operator step.

Add `--interval 60` to sample configured ports every minute while the console is running. Use the same-port SSH forward `ssh -L 8784:127.0.0.1:8784 user@your-host` for a host you administer, then open the original loopback launcher URL locally. The host process must use port 8784. Protect the bearer link. The console does not configure SSH or firewall rules.

## Loopback checks

Use a regular UTF-8 inventory file up to 64 KiB, with at most 24 entries. The only supported fields are name, port, check, path, alert_after and warn_days. Remove any custom metadata before upgrading. Port must be an integer from 1 to 65535. Legacy decimal strings are accepted. The HTTP path defaults to / and permits at most 192 ASCII letters, digits, dots, slashes, underscores and hyphens with no dot segments, query, fragment or double slash. The failure threshold defaults to 1 and accepts 1–100. HTTPS renewal warnings default to 14 days and accept 0–365.

The service inventory is supplied at launch. The browser cannot choose a destination. Checks run sequentially with a 350 ms TCP connect timeout, a separate three-second TLS handshake timeout, a one-second HTTP deadline and an 8 KiB header limit. Only the status line and complete header boundary are checked. No proxy, redirect, custom credentials or request body is used. Choose a fast, side-effect-free local readiness endpoint. Response headers and content are discarded. The per-sample expiry in JSON is Unix time in seconds for a verified certificate. HTTPS uses localhost as the TLS name and HTTP host, with no remote DNS lookup for the connection.

Stop the console before upgrade and copy its private data directory. The first launch adds a details table and an index. Existing TCP history remains keyed by service name. HTTP histories include protocol, port and path in the key, so route changes leave prior samples separate. To roll back, restore the earlier inventory and run the previous version against the saved copy. A pause applies to the service name across protocols. Changing a threshold re-evaluates retained samples.

## Static host

Use Python 3.12 and an ordinary unprivileged account. Run the host and management console under separate OS users for isolation. Keep build output stable and read-only to the hosting account while staging. The operator owns the manifest. Keep source trees, secrets, uploaded code, workspaces and the console data directory outside the build directory.

The terminal initially stages the listed assets without binding a port. An invalid manifest fails before startup. A port conflict leaves the other process untouched. No system service, firewall rule, reverse proxy or public endpoint is created.

| Command | Result |
|---|---|
| start | Bind 127.0.0.1 on the selected unprivileged port and serve the staged files. |
| status | Show the active digest, size, port, running state, rollback availability and HTTP status counts. |
| preview | Read the current manifest and files and compute a proposed digest without activating it. |
| deploy | Re-read the complete build. A successful validation swaps the in-memory snapshot and keeps one previous copy. A failed read preserves both copies. |
| rollback | Restore the previous successful snapshot once. Files on disk remain unchanged. |
| stop | Disconnect clients and release the listener. Keep staged data in this process. |
| restart | Stop and bind again with the same snapshot. If the port is unavailable the host stays stopped. |
| quit | Stop serving and discard both snapshots. EOF and Ctrl+C also stop the host. |

The manifest is a JSON list up to 64 KiB. List up to 256 files and 8 MiB total. Include a nonempty index.html. Use relative, slash-separated ASCII names up to 192 characters. Supported types are HTML, CSS, JS, ICO, PNG, JPG, JPEG, WebP and WOFF2. Hidden files, hard links, symbolic links, junctions, path traversal and unsupported types are rejected. Each digest covers ordered names and file hashes. Compare the deployed digest with the preview when files may have changed. Keep a separate on-disk copy of a known working build for recovery across process exits.

Point an HTTP inventory check at / on the same port to observe status. The console cannot issue host commands. The host prints action summaries to the terminal and counts responses without recording URLs, cookies or headers. Redirect output to a private file for a session log. No persistent deployment history is created by the host itself.
