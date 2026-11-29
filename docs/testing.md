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
