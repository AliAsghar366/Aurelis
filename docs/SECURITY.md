# Security testing report

Tested against a local copy (non-destructive) and the live site (read-only requests and AWS configuration reads).

## Fixed
| Finding | Severity | Fix |
|---|---|---|
| Anyone could send `X-Persona: 1` and act as founder, including `POST /api/admin/reset`, which wipes the database | Critical | With Cognito connected, demo accounts can no longer reset, change policy, export the audit trail or create/rotate/pause integration tokens. Those need a signed-in member |
| No security headers | Medium | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, a script-only-from-self CSP, `no-store` on API responses |
| Interactive API docs and schema public | Low | Disabled on the Vercel deployment |
| Database had no automated backups | Medium | 1-day backup retention |

## Checked and held
Unknown, malformed or SQL-style persona values and forged bearer tokens return 401. Role checks return 403 on admin, audit, integrations and settings. The internal event callback rejects a missing or wrong secret. Webhooks reject missing or wrong tokens. Path traversal and requests for the database, source and `.git` return 404. No CORS headers are sent. User text is escaped in the interface. No secrets are in the repository. Both S3 buckets block all public access and the export bucket is encrypted. Only the Vercel production project can assume the AWS role.

## Known and accepted
- The demo accounts are public by design. Anyone can read and edit the demo workspace through them, so do not enter real data there.
- RDS accepts connections on port 5432 from any address. Vercel has no fixed outbound IPs, so it cannot be narrowed without a paid private network. It requires TLS and a generated 32-character password held in Secrets Manager.
- Sign-up throttling relies on Cognito's own limits. The Cognito pool has no multi-factor authentication.
