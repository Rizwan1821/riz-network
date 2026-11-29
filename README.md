# RIZ Network

A compact console polls explicitly listed loopback services, records sampled reachability and host resource readings, and runs an encrypted recovery drill for a small directory. Restoration writes into a new folder and checks the bytes of every restored file.

![RIZ Network running locally with demonstration data](screenshots/desktop.png)

## Try the demo

Install Python 3.12. Open a terminal in this repository. These PowerShell commands also work in the VS Code terminal.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe run.py --demo --port 8784
```

Open the complete local link printed in the terminal. It includes a temporary role credential. The demonstration data stays in a separate folder from personal records.

1. Run local probes and inspect each configured port. Reachability depends on what is running on your machine.
2. Create an encrypted snapshot and select **Verify**. Select **Restore new copy**. The new directory is under your data folder’s `restored/` directory.
3. Open the operations log or download the JSON report. A deployment record is a note entered by the operator.

## Personal setup

For personal use create a dedicated source folder and a separate private key file. Run `python run.py --port 8784 --source PATH_TO_SOURCE --key-file PATH_TO_KEY --inventory examples/services.json`. Configure optional read-only container observations with `--container-state FILE`. The input is an array of objects with `name`, `state`, and an ISO `at` timestamp with a UTC offset. Observations older than five minutes are marked stale.

## Implementation and scope

The process makes TCP connections only to 127.0.0.1 and ports from the operator inventory. It keeps the most recent 100 probes per service. Disk and supported OS measurements come from the host. A small-file snapshot stores file digests and bytes in an AES-GCM envelope with a fresh scrypt salt. Both integrity verification and restoration authenticate the whole snapshot first. A restore refuses an existing target and compares written bytes with the per-file digests.

Designed for at most 500 regular files and 12 MB total. Snapshots are full, in-memory archives. Use a quiescent source for multi-file consistency. The console observes TCP reachability rather than full application semantics. Memory availability uses Linux procfs, and load averages depend on the OS. Energy consumption and always-on availability have not been measured.

## Verification

Run the following command inside the virtual environment.

```sh
python -m unittest discover -s tests -v
```

A restored file matches its original digest. Tampering, a wrong passphrase and an existing restore destination are rejected.

[Linux setup, backup and recovery](docs/deployment.md) · [Security model](SECURITY.md) · [Verification](docs/testing.md) · [Mobile screenshot](screenshots/mobile.png)

Released under the MIT license. Implementation and documentation were developed with AI assistance.
