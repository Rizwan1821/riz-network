# RIZ Network

Check known loopback listeners from a terminal and inspect their sampled reachability in the browser. The recovery workflow creates an encrypted snapshot and verifies every restored file in a new directory.

![Real loopback connect results from a local listener and a reserved port with no listener](screenshots/desktop.png)

## Scriptable listener check

After installing the locked dependencies inside a Python 3.12 virtual environment, point the probe at an explicitly maintained inventory:

```sh
python -m pip install -r requirements.lock
python run.py probe --inventory examples/services.json --data ./local-ops
python run.py probe --inventory examples/services.json --data ./local-ops --json
```

![Terminal output from a listening endpoint and a reserved port with no listener](screenshots/probe-cli.png)

Each invocation records a sample in the same database the operator console reads. Exit code `0` means all unpaused endpoints sampled in the run accepted a TCP connection, or that there were no unpaused endpoints. Code `1` means at least one unpaused endpoint failed to connect. Code `2` indicates a configuration or storage error. The inventory accepts up to 24 named ports on IPv4 loopback. Give a changed endpoint a new name to keep its previous sample history separate.

## Inspect or rehearse recovery

```sh
python run.py --data ./local-ops --inventory examples/services.json
python run.py --demo --port 8784
```

Use the operator URL printed at startup. Expand a service to inspect timestamps, reachability and connect durations. The strip shows up to 20 recent samples and the retained percentage covers at most 100 samples. A successful TCP connect proves a listener accepted the connection. Application health and uptime between samples require separate checks.

Demo recovery writes a synthetic file. Create a snapshot, verify it and restore a copy. For a personal source, keep the passphrase file outside that source. For scheduled backup and restore procedures, see [deployment](docs/deployment.md). See also [tests](docs/testing.md) and [security boundaries](SECURITY.md).
