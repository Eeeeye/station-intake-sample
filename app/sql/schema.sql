CREATE TABLE IF NOT EXISTS station (
 id text PRIMARY KEY, name text NOT NULL, lat double precision NOT NULL, lng double precision NOT NULL,
 capacity integer NOT NULL CHECK(capacity BETWEEN 0 AND 250), used integer NOT NULL DEFAULT 0 CHECK(used BETWEEN 0 AND capacity),
 owner text NOT NULL CHECK(owner IN ('a','b','c'))
);
CREATE TABLE IF NOT EXISTS rotation (
 singleton boolean PRIMARY KEY CHECK(singleton), next_index integer NOT NULL DEFAULT 0
);
INSERT INTO rotation(singleton) VALUES(true) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS slot (
 station_id text NOT NULL REFERENCES station, slot_start timestamptz NOT NULL,
 capacity integer NOT NULL CHECK(capacity BETWEEN 0 AND 40),
 used integer NOT NULL DEFAULT 0 CHECK(used BETWEEN 0 AND capacity),
 PRIMARY KEY (station_id,slot_start)
);
CREATE TABLE IF NOT EXISTS candidate (
 id uuid PRIMARY KEY, name_token text NOT NULL, phone_token text UNIQUE NOT NULL,
 birth_ym text NOT NULL, area_text text NOT NULL, job_type text NOT NULL CHECK(job_type IN ('fulltime','parttime','undecided')),
 has_ebike boolean, start_text text NOT NULL, experience_text text NOT NULL, health_cert text NOT NULL,
 source_channel text NOT NULL, station_id text REFERENCES station, owner text NOT NULL CHECK(owner IN ('a','b','c')),
 route text NOT NULL, status text NOT NULL CHECK(status IN ('new','collecting','complete','booked','interviewed','hired','rejected','handoff')),
 consent_version text NOT NULL, consent_at timestamptz NOT NULL, retention_until timestamptz NOT NULL,
 revision integer NOT NULL DEFAULT 1, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS my_people ON candidate(owner,status,updated_at DESC);
CREATE TABLE IF NOT EXISTS booking (
 id uuid PRIMARY KEY,candidate_id uuid NOT NULL REFERENCES candidate, station_id text NOT NULL, slot_start timestamptz NOT NULL,
 status text NOT NULL CHECK(status IN ('booked','cancelled','done','no_show')),
 created_at timestamptz DEFAULT now(),updated_at timestamptz DEFAULT now(),
 FOREIGN KEY (station_id,slot_start) REFERENCES slot(station_id,slot_start)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_booking ON booking (candidate_id) WHERE status='booked';
CREATE INDEX IF NOT EXISTS schedule ON booking(station_id,slot_start,status);

CREATE TABLE IF NOT EXISTS activity (
 seq bigserial PRIMARY KEY, actor text NOT NULL, operation text NOT NULL,
 candidate_id uuid REFERENCES candidate, details jsonb NOT NULL, at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS outbox (
 seq bigserial UNIQUE NOT NULL, event_id uuid PRIMARY KEY,
 candidate_id uuid NOT NULL REFERENCES candidate, event text NOT NULL, body bytea NOT NULL, attempts int NOT NULL DEFAULT 0,
 next_try timestamptz NOT NULL DEFAULT clock_timestamp(), delivered_at timestamptz
);
CREATE INDEX IF NOT EXISTS awaiting ON outbox(next_try,seq) WHERE delivered_at IS NULL;
CREATE TABLE IF NOT EXISTS inbox (
 event_id uuid PRIMARY KEY, event text NOT NULL, seen_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
