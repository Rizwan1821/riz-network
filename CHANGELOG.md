# Release notes

## Unreleased

Added provider-specific, read-only CLI discovery and opt-in status inspection. No network changes are enabled.

Added a Linux terminal supervisor for prebuilt application images, health-gated proxy cutover, bounded runtime logs and one running fallback. Docker and Nginx are optional host requirements for this mode. AI-assisted implementation.

Added an opt-in terminal check for an expected set of addresses using the local resolver.

Both backup launchers validate recovery key files before use. Replace any linked source entries with independent regular copies in a separate staging folder before taking a snapshot. Keep the recovery secret outside that folder.

Added a separate foreground host for allowlisted static builds on IPv4 loopback. The terminal supports build preview, deploy, rollback and service lifecycle controls.

Added opt-in HTTP and HTTPS readiness, certificate renewal warnings and consecutive-failure alerts in the terminal and console. Existing TCP entries and samples remain readable. New checks store the result and optional certificate expiry in a separate table. Removed unused generic form helpers from the private desktop transport. AI-assisted implementation and regression tests.

## v0.1.0

A compact console polls explicitly listed loopback services, records sampled reachability and host resource readings, and runs an encrypted recovery drill for a small directory. Restoration writes into a new folder and checks the bytes of every restored file.

Designed for at most 500 regular files and 12 MB total. Snapshots are full, in-memory archives. Use a quiescent source for multi-file consistency. The console observes TCP reachability rather than full application semantics. Memory availability uses Linux procfs, and load averages depend on the OS. Energy consumption and always-on availability have not been measured.
