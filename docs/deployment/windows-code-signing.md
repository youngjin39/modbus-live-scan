# Windows Code Signing

The GitHub Actions build signs `dist/modbus-live-scan/modbus-live-scan.exe` after the PyInstaller bundle is built and before the Windows artifact is uploaded. The signing step uses SignTool with SHA-256 digesting, RFC 3161 timestamping, and post-signature verification.

Unsigned CI artifacts can be blocked by Smart App Control. A signed artifact still needs a trusted publisher certificate and enough reputation for Windows trust services, so use a production OV or EV code-signing certificate, or an equivalent signing service that exports a PFX for this workflow.

## GitHub Configuration

Set these repository secrets:

- `WINDOWS_SIGNING_CERT_PFX_BASE64`: base64-encoded PFX certificate bundle.
- `WINDOWS_SIGNING_CERT_PASSWORD`: password for the PFX bundle.

Optionally set this repository variable:

- `WINDOWS_SIGNING_TIMESTAMP_URL`: RFC 3161 timestamp server. Defaults to `http://timestamp.digicert.com` when unset.

## Encoding The PFX

Run this locally in PowerShell, then paste the clipboard value into the GitHub secret:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\path\codesign.pfx")) | Set-Clipboard
```

## CI Behavior

The signing script fails clearly when either required secret is missing. It writes the decoded PFX only to the runner temp directory, signs the executable, verifies the signature with `signtool verify /pa /v`, then deletes the temporary PFX in a `finally` block.

The workflow does not request release, token write, pull request write, or OIDC permissions for this PFX-based signing path.
