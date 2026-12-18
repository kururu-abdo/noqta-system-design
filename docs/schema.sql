-- NOQTA reference schema (PostgreSQL 15+)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TYPE user_role AS ENUM ('sender', 'pickup_operator', 'courier', 'admin');
CREATE TYPE shipment_state AS ENUM (
    'created', 'dropped_off', 'assigned', 'in_transit', 'ready_for_pickup',
    'delivered', 'failed_delivery', 'returned', 'cancelled'
);

CREATE TABLE users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    role          user_role NOT NULL,
    display_name  text NOT NULL,
    phone_e164    text NOT NULL UNIQUE,
    password_hash text,                       -- null for OTP-only accounts
    is_active     boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE pickup_points (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name         text NOT NULL,
    city         text NOT NULL,
    address      text NOT NULL,
    lat          double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon          double precision NOT NULL CHECK (lon BETWEEN -180 AND 180),
    capacity     integer NOT NULL CHECK (capacity > 0),
    current_load integer NOT NULL DEFAULT 0 CHECK (current_load >= 0),
    is_active    boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX pickup_points_city_idx ON pickup_points (city) WHERE is_active;

CREATE TABLE operator_points (
    user_id         uuid NOT NULL REFERENCES users(id),
    pickup_point_id uuid NOT NULL REFERENCES pickup_points(id),
    PRIMARY KEY (user_id, pickup_point_id)
);

CREATE TABLE shipments (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tracking_code         text NOT NULL UNIQUE,
    sender_id             uuid NOT NULL REFERENCES users(id),
    recipient_name        text NOT NULL,
    recipient_phone_enc   bytea NOT NULL,     -- envelope-encrypted PII
    origin_pickup_id      uuid NOT NULL REFERENCES pickup_points(id),
    destination_pickup_id uuid NOT NULL REFERENCES pickup_points(id),
    state                 shipment_state NOT NULL DEFAULT 'created',
    version               integer NOT NULL DEFAULT 0 CHECK (version >= 0),
    pickup_code_hash      text,               -- hashed; set at ready_for_pickup
    pickup_expires_at     timestamptz,
    weight_grams          integer CHECK (weight_grams > 0),
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CHECK (origin_pickup_id <> destination_pickup_id)
);
CREATE INDEX shipments_sender_idx  ON shipments (sender_id, created_at DESC);
CREATE INDEX shipments_state_dest_idx ON shipments (state, destination_pickup_id);
CREATE INDEX shipments_state_origin_idx ON shipments (state, origin_pickup_id);

CREATE TABLE shipment_events (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id     uuid NOT NULL REFERENCES shipments(id),
    idempotency_key text NOT NULL,
    from_state      shipment_state,
    to_state        shipment_state NOT NULL,
    actor_id        uuid REFERENCES users(id),   -- null for system events
    actor_role      text NOT NULL,               -- incl. 'system'
    reason_code     text,
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,  -- never PII
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (shipment_id, idempotency_key)
);
CREATE INDEX shipment_events_timeline_idx ON shipment_events (shipment_id, created_at);

CREATE TABLE assignments (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id  uuid NOT NULL REFERENCES shipments(id),
    courier_id   uuid NOT NULL REFERENCES users(id),
    assigned_at  timestamptz NOT NULL DEFAULT now(),
    released_at  timestamptz,
    release_reason text
);
-- At most one active assignment per shipment:
CREATE UNIQUE INDEX assignments_one_active_idx
    ON assignments (shipment_id) WHERE released_at IS NULL;
CREATE INDEX assignments_courier_active_idx
    ON assignments (courier_id) WHERE released_at IS NULL;

CREATE TABLE notifications (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id  uuid REFERENCES shipments(id),
    user_id      uuid REFERENCES users(id),
    channel      text NOT NULL CHECK (channel IN ('push', 'sms')),
    template     text NOT NULL,
    status       text NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'sent', 'failed')),
    attempts     integer NOT NULL DEFAULT 0,
    created_at   timestamptz NOT NULL DEFAULT now(),
    sent_at      timestamptz
);
CREATE INDEX notifications_pending_idx ON notifications (created_at) WHERE status = 'pending';

CREATE TABLE audit_log (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id    uuid REFERENCES users(id),
    actor_role  text NOT NULL,
    action      text NOT NULL,
    target_type text NOT NULL,
    target_id   uuid,
    metadata    jsonb NOT NULL DEFAULT '{}'::jsonb,  -- masked, no PII/secrets
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_target_idx ON audit_log (target_type, target_id, created_at);

CREATE TABLE outbox (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic        text NOT NULL,
    payload      jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
CREATE INDEX outbox_unpublished_idx ON outbox (created_at) WHERE published_at IS NULL;
