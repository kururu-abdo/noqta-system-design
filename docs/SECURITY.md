# Security

## Authentication & authorization

- Phone OTP login (rate-limited, attempt-capped, codes hashed + short TTL) → short-lived JWT access token with `sub` + `role` claims, rotating refresh tokens with reuse detection.
- Every mutation is authorized server-side by **role + ownership + scope** (e.g. operator must belong to the pickup point; courier must hold the active assignment). Client-side hiding is never the control.
- Other users' resources return `404`, not `403`, to avoid existence leaks.

## RBAC matrix (summary)

| Action | Sender | Operator | Courier | Admin | System |
|---|:---:|:---:|:---:|:---:|:---:|
| Create shipment | ✅ own | — | — | ✅ | — |
| Cancel before drop-off | ✅ own | — | — | ✅ | — |
| Scan drop-off / arrival | — | ✅ own point | ✅ assigned | ✅ | — |
| Assign / unassign courier | — | — | — | ✅ | ✅ |
| Mark in transit / failed | — | — | ✅ assigned | ✅ | — |
| Verify pickup code → delivered | — | ✅ own point | — | ✅ | — |
| Return / expire | — | ✅ own point | — | ✅ | ✅ expiry job |
| View shipment | ✅ own | ✅ involved | ✅ assigned | ✅ | — |
| Manage points/users | — | — | — | ✅ | — |

## Threat model (STRIDE-lite)

| Threat | Example | Mitigation |
|---|---|---|
| Spoofing | Stolen courier token scans parcels | Short token TTL, device binding for staff apps, refresh reuse detection, audit anomalies |
| Tampering | Client sets state directly / replays scan | Events only, server-side state machine, idempotency keys, version checks |
| Repudiation | "I never received that parcel" | Append-only event + audit log, actor on every handover, proof photo option |
| Information disclosure | Recipient phone leak, tracking enumeration | Encrypted PII, masked logs, unguessable tracking codes, rate-limited public tracking, 404-not-403 |
| Denial of service | OTP flooding, pickup-code guessing | Per-IP/per-user rate limits, attempt caps + lockout, queue backpressure |
| Elevation of privilege | Sender calls operator endpoint | Role claims checked per endpoint + transition table; tests for role violations |

## PII & data protection

- Recipient phone encrypted at rest (envelope encryption, keys in KMS); decrypted only for notification sending and authorized operator view.
- Logs and event metadata never contain phone numbers, pickup codes, or tokens — structured logging with a redaction allowlist.
- Pickup codes stored hashed, single-use, expire with the pickup window; verification attempts rate-limited and audited.
- Data retention: PII purged/anonymized after delivery + dispute window; event log retained without PII for operations analytics.
- Transport: TLS everywhere; HSTS on web; certificate pinning considered for staff apps.

## Abuse & fraud controls

- Velocity limits on shipment creation per account/phone; new-account limits.
- Capacity checks prevent point flooding; assignment requires courier capacity.
- Admin actions require re-authentication for sensitive operations and are fully audited.
