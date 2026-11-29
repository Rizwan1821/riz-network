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

For personal use create a dedicated source folder and a separate private key file. Run `python run.py --port 8784 --source PATH_TO_SOURCE --key-file PATH_TO_KEY --inventory examples/services.json`. Configure optional read-only container observations with `--container-state FILE`. The input is an array of objects with `name`, `state`, and an ISO `at` timestamp with a UTC offset. Observations older than five minutes are marked stale.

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
