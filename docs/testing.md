# Verification

```sh
python -m unittest discover -s tests -v
node --check web/app.js
node --check web/client.js
```

The tests operate on temporary data directories. Domain tests exercise the core workflow and its error paths. HTTP tests start the application on an ephemeral loopback port and check valid sessions, missing credentials, host checks and browser origin checks.

A restored file matches its original digest. Tampering, a wrong passphrase and an existing restore destination are rejected.

The desktop and mobile screenshots in this repository were captured from the running demo in Chromium. The mobile viewport was 390 pixels wide. The screenshots use demonstration records. GitHub Actions runs the regression suite on Linux and Windows. The public workflow history shows the result for each revision.

## Further validation

Test scheduled restores against an actual home-lab retention policy and an independent destination disk. No independent user pilot, security audit or production deployment is claimed.

Run the eight-module branch coverage gate with the same runtime lock as CI.

```sh
python -m pip install coverage==7.18.0
python -m coverage run --branch -m unittest discover -s tests -v
python -m coverage report --include="run.py,health.py,host.py,providers.py,resolve.py,localapp.py,backup.py,scheduled.py" --fail-under=80
```

The HTTP fixture serves real loopback responses, including redirects and service failures. The TLS test creates an ephemeral certificate, rejects it under normal trust and accepts it under a test-only trust context. No trust settings are installed on the host. Other tests cover stale TCP records, transaction rollback, bounded retention, operator requests and verified scheduled snapshots. The coverage report counts in-process Python execution. It excludes JavaScript and child-process-only execution. Security checks use the locked runtime list, high-severity Bandit findings and a redacted history scan.

## Local readiness benchmark

Run `python scripts/benchmark_health.py` with the normal dependencies. One Debian 13 x86-64 run on AMD EPYC 9V74 with Python 3.12.16 sampled 24 routes on one temporary loopback HTTP server in each of 20 batches. All 480 responses were HTTP 204. The median batch took 6.682 ms, the slowest took 28.490 ms and the final SQLite database occupied 94,208 bytes. The timer includes the connection, response check and SQLite commit for each batch. It excludes server setup and reading the final report. This synthetic result does not estimate WAN latency, stalled checks, TLS cost or sustained host load.

Static hosting tests bind temporary loopback ports and check GET and HEAD, host validation, private routes, manifests, file limits, link rejection, port conflicts, rollback, restart, an incomplete client request and shutdown on terminal EOF. Run as an ordinary user. A separate Chromium 158 smoke test on Linux loaded an external stylesheet and a classic script from a three-file fixture. Framework bundles and public deployment were not tested.

The resolution CLI runs a real localhost lookup on each CI platform and compares the output with the host resolver. Deterministic test doubles cover missing, unexpected and duplicate addresses, a lookup timeout and a resolver failure. No private DNS server, remote names or VPN provider are needed for these tests.

## Private applications

Run `python -m unittest discover -s tests -p test_apps.py -v` on a non-root Linux account. With Nginx installed, the real proxy test uses a temporary HTTP server and substitutes only the container provisioning step. The remaining tests verify manifest rejection, argument construction, rollback and log minimization. The Linux workflow builds disposable fixtures in tests/fixtures and sets RIZ_DOCKER_CI, PYTHON_ID and NODE_ID to run real containers. See the workflow for the build commands. The container test inspects limits and isolation, serves Flask, FastAPI and Node, rejects an unhealthy candidate, rolls back, restarts and checks cleanup. A skipped integration test does not establish Docker compatibility.
