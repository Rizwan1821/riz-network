# Security model

Keep the source tree trusted during capture, place the recovery secret outside it, and keep snapshots outside the source. Symbolic links and special files are rejected. The restore accepts bounded portable paths. No Docker socket, remote command execution or shell access is exposed by the console. Container observations are trusted operator input. Lost recovery passphrases cannot be recovered from the encrypted snapshots.

## Access boundary

The launcher binds to IPv4 loopback. Each role receives a freshly generated bearer credential in the launch URL fragment. The browser removes the fragment from the address bar and uses the tab session to send the credential in a request header. Restarting the process invalidates all previous links.

The HTTP handler checks the expected host, same-origin browser requests, JSON content type, request size and app role. The browser renders user-supplied strings through text nodes. The local operating system, browser profile and other processes running as the same OS user are inside the trust boundary.

Keep launcher links, actual input files, exports and backups private. For a security report, share a minimal synthetic reproduction through the repository owner's private security contact or GitHub private reporting when available. Keep personal records and credentials out of public issues.
