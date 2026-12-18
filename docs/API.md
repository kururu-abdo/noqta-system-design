# API design

REST, JSON, versioned under `/v1`. Machine-readable contract: [openapi.yaml](openapi.yaml).

## Core endpoints

| Method & path | Role | Purpose |
|---|---|---|
| `POST /v1/auth/otp/request` · `/verify` | public | Phone OTP login → JWT access + refresh |
| `GET /v1/pickup-points?lat&lon&radius_km` | any auth | Nearest points with capacity |
| `POST /v1/shipments` | sender | Create shipment (idempotency key required) |
| `GET /v1/shipments/{id}` | owner / involved staff / admin | Shipment + current state |
| `GET /v1/shipments/{id}/events` | owner / involved staff / admin | Timeline |
| `POST /v1/shipments/{id}/events` | per transition table | Apply lifecycle event |
| `POST /v1/shipments/{id}/verify-pickup` | pickup_operator | Verify pickup code → delivered |
| `GET /v1/courier/assignments` | courier | My active route list |
| `GET /v1/operator/queue?point_id` | pickup_operator | Parcels awaiting action at my point |
| `GET /v1/track/{tracking_code}` | public, rate-limited | Minimal public tracking (no PII) |

## Conventions

- **Auth:** short-lived JWT access token (role + user ID claims), rotating refresh token. Role checks server-side on every mutation; ownership checks return `404`, not `403`, for other users' resources.
- **Idempotency:** all mutating shipment endpoints require `Idempotency-Key` header (client UUID). Same key + same shipment returns the original response; same key with a different payload → `409`.
- **Optimistic concurrency:** responses carry `version`; event submission may include `expected_version`; mismatch → `409` with current state so offline clients can reconcile.
- **Pagination:** cursor-based (`?cursor=&limit=`, max 100) on lists; stable ordering by `(created_at, id)`.
- **Errors:** RFC 7807 problem JSON — `type`, `title`, `status`, `detail`, plus machine `code` (e.g. `invalid_transition`, `forbidden_role`, `pickup_code_invalid`). Arabic `detail` available via `Accept-Language: ar`.
- **Rate limits:** per-user and per-IP; stricter on OTP, public tracking, and pickup-code verification.
- **Validation:** schema-validated bodies, unknown fields rejected, Saudi phone format normalized to E.164.
