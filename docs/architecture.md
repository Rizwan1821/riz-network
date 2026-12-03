# Architecture

The process makes TCP connections only to 127.0.0.1 and ports from the operator inventory. It keeps the most recent 100 probes per service. Disk and supported OS measurements come from the host. A small-file snapshot stores file digests and bytes in an AES-GCM envelope with a fresh scrypt salt. Both integrity verification and restoration authenticate the whole snapshot first. A restore refuses an existing target and compares written bytes with the per-file digests.

## Request path

The browser sends JSON to the loopback server. The server checks the session and routes the operation to the domain module in run.py. SQLite transactions persist state in the private data directory. External executables, if used, are selected by application code.

## Engineering trade-off

Designed for at most 500 regular files and 12 MB total. Snapshots are full, in-memory archives. Use a quiescent source for multi-file consistency. The console observes TCP reachability rather than full application semantics. Memory availability uses Linux procfs, and load averages depend on the OS. Energy consumption and always-on availability have not been measured.

## Operator interaction

The terminal entry point and the loopback console share the inventory, mode marker, sample history and pause state. The probe-only command neither starts HTTP nor runs backups. The browser displays per-service samples from the same database.
