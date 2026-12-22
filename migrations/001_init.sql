-- Tenancy is enforced here as well as in code. The service logs in as support_login, which has no
-- rights of its own; each transaction picks ONE role with SET LOCAL ROLE:
--   app_customer : one brand AND one phone  (webhook path)
--   app_staff    : the brands a signed-in person may see
--   app_worker   : refund execution only
CREATE TABLE tenants (
  id text PRIMARY KEY, name text NOT NULL,
  switches jsonb NOT NULL DEFAULT '{"replies":true,"cancel":true,"address_change":true,"auto_refund":true,"payouts":true}'
);
CREATE TABLE orders (
  tenant text NOT NULL REFERENCES tenants, order_id text NOT NULL, phone text NOT NULL,
  item text NOT NULL, qty int NOT NULL, total_bdt int, order_date date, status text, payment text NOT NULL,
  address text, flags text[] NOT NULL DEFAULT '{}', updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant, order_id),
  CHECK (status IS NULL OR status IN ('placed','packed','shipped','delivered','cancelled')),
  CHECK (total_bdt IS NULL OR total_bdt > 0)
);
CREATE INDEX ON orders (tenant, phone);
CREATE TABLE ingest_issues (
  id bigserial PRIMARY KEY, tenant text NOT NULL, order_id text, line int NOT NULL,
  kind text NOT NULL CHECK (kind IN ('fixed','rejected','undecided')),
  field text NOT NULL, before text, after text, reason text NOT NULL
);
CREATE TABLE policies (
  tenant text NOT NULL REFERENCES tenants, version int NOT NULL, effective_from timestamptz NOT NULL,
  body text NOT NULL, rules jsonb NOT NULL, created_by text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant, version)
);
CREATE TABLE events (
  tenant text NOT NULL REFERENCES tenants, event_id text NOT NULL, phone text NOT NULL,
  seq bigint NOT NULL, sent_at timestamptz NOT NULL, received_at timestamptz NOT NULL DEFAULT now(),
  payload_hash text NOT NULL, text text NOT NULL, attachments jsonb NOT NULL DEFAULT '[]',
  state text NOT NULL DEFAULT 'processing' CHECK (state IN ('processing','done')),
  lease_token uuid, lease_until timestamptz, understanding jsonb, order_ref text,
  response jsonb, finished_at timestamptz, latency_ms int,
  PRIMARY KEY (tenant, event_id)
);
CREATE INDEX ON events (tenant, phone, seq);
CREATE INDEX ON events (lease_until) WHERE state = 'processing';
CREATE TABLE conversations (tenant text NOT NULL, phone text NOT NULL, PRIMARY KEY (tenant, phone));
CREATE TABLE refund_cases (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant text NOT NULL, order_id text NOT NULL, phone text NOT NULL,
  amount_bdt int NOT NULL CHECK (amount_bdt > 0), reason text NOT NULL, language text NOT NULL DEFAULT 'en',
  state text NOT NULL CHECK (state IN ('awaiting_photo','pending_approval','approved','sending','paid','rejected','needs_human')),
  why text[] NOT NULL DEFAULT '{}', policy_version int NOT NULL, event_id text NOT NULL,
  photo jsonb, photo_check jsonb, decided_by text, decided_at timestamptz, decision_note text,
  idem_key text NOT NULL UNIQUE, attempts int NOT NULL DEFAULT 0, next_attempt_at timestamptz NOT NULL DEFAULT now(),
  lease_token uuid, lease_until timestamptz,
  unresolved_since timestamptz,          -- set BEFORE money is requested; cleared only by a definite answer
  provider_refund_id text, paid_at timestamptz, last_error text,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant, order_id),             -- an order can have one refund, ever
  -- Above BDT 2,000 no code path can release money without a named person. The customer role cannot write decided_by.
  CONSTRAINT human_above_limit CHECK (state NOT IN ('approved','sending','paid') OR amount_bdt <= 2000 OR coalesce(decided_by, '') LIKE 'human:%'),
  FOREIGN KEY (tenant, order_id) REFERENCES orders
);
CREATE INDEX ON refund_cases (next_attempt_at) WHERE state IN ('approved','sending');
CREATE TABLE refund_attempts (
  id bigserial PRIMARY KEY, case_id uuid NOT NULL REFERENCES refund_cases, tenant text NOT NULL,
  at timestamptz NOT NULL DEFAULT now(), step text NOT NULL, outcome text NOT NULL, detail text
);
CREATE TABLE handovers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant text NOT NULL, phone text NOT NULL, event_id text NOT NULL,
  order_id text, reason text NOT NULL, state text NOT NULL DEFAULT 'open', created_at timestamptz NOT NULL DEFAULT now(),
  closed_by text, closed_at timestamptz, UNIQUE (tenant, event_id)
);
CREATE TABLE notifications (
  id bigserial PRIMARY KEY, tenant text NOT NULL, phone text NOT NULL, dedupe text NOT NULL UNIQUE,
  text text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE audit_log (
  id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), tenant text NOT NULL, phone text,
  event_id text, order_id text, case_id uuid, actor_type text NOT NULL CHECK (actor_type IN ('model','rule','human','system')),
  actor text NOT NULL, action text NOT NULL, policy_version int, inputs jsonb NOT NULL DEFAULT '{}', outcome jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX ON audit_log (tenant, event_id);
CREATE INDEX ON audit_log (case_id);
CREATE TABLE llm_calls (
  id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), tenant text NOT NULL, event_id text NOT NULL,
  purpose text NOT NULL, provider text NOT NULL, model text NOT NULL, prompt_version text NOT NULL,
  ok boolean NOT NULL, error text, tokens_in int NOT NULL DEFAULT 0, tokens_out int NOT NULL DEFAULT 0,
  cost_usd numeric(12,8) NOT NULL DEFAULT 0, latency_ms int NOT NULL
);
CREATE INDEX ON llm_calls (tenant, at);

DO $$ BEGIN
  CREATE ROLE app_customer NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  CREATE ROLE app_staff NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  CREATE ROLE app_worker NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

GRANT USAGE ON SCHEMA public TO app_customer, app_staff, app_worker;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_customer, app_staff, app_worker;
GRANT SELECT ON tenants, policies TO app_customer, app_staff, app_worker;
-- customer path
GRANT SELECT ON orders, refund_cases, handovers, notifications, audit_log, llm_calls TO app_customer;
GRANT UPDATE (status, address, updated_at) ON orders TO app_customer;
GRANT SELECT, INSERT, UPDATE ON events TO app_customer;
GRANT SELECT, INSERT, UPDATE ON conversations TO app_customer;
GRANT INSERT ON handovers, notifications, audit_log, llm_calls TO app_customer;
GRANT INSERT (tenant, order_id, phone, amount_bdt, reason, language, state, why, policy_version, event_id, photo, photo_check, idem_key)
  ON refund_cases TO app_customer;
GRANT UPDATE (state, why, photo, photo_check, reason, updated_at) ON refund_cases TO app_customer;
-- staff
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_staff;
GRANT UPDATE (state, decided_by, decided_at, decision_note, next_attempt_at, attempts, unresolved_since,
              provider_refund_id, paid_at, last_error, updated_at) ON refund_cases TO app_staff;
GRANT UPDATE (state, closed_by, closed_at) ON handovers TO app_staff;
GRANT UPDATE (switches) ON tenants TO app_staff;
GRANT INSERT ON policies, audit_log, notifications, refund_attempts TO app_staff;
-- worker
GRANT SELECT, UPDATE ON refund_cases TO app_worker;
GRANT SELECT, INSERT ON refund_attempts TO app_worker;
GRANT INSERT ON notifications, audit_log TO app_worker;
GRANT SELECT ON events TO app_worker;
-- nobody but the owner may UPDATE or DELETE audit_log, refund_attempts or policies

CREATE FUNCTION ctx(k text) RETURNS text LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.'||k, true), '') $$;
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['orders','events','conversations','refund_cases','handovers','notifications','audit_log'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY customer ON %I TO app_customer USING (tenant = ctx(''tenant'') AND phone = ctx(''phone''))', t);
    EXECUTE format('CREATE POLICY staff ON %I TO app_staff USING (tenant = ANY(string_to_array(ctx(''tenants''), '','')))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['refund_attempts','ingest_issues','llm_calls','policies','tenants'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['refund_attempts','ingest_issues','llm_calls','policies'] LOOP
    EXECUTE format('CREATE POLICY staff ON %I TO app_staff USING (tenant = ANY(string_to_array(ctx(''tenants''), '','')))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['llm_calls','policies'] LOOP
    EXECUTE format('CREATE POLICY customer ON %I TO app_customer USING (tenant = ctx(''tenant''))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['refund_cases','refund_attempts','notifications','audit_log','events'] LOOP
    EXECUTE format('CREATE POLICY worker ON %I TO app_worker USING (true) WITH CHECK (true)', t);
  END LOOP;
END $$;
CREATE POLICY customer ON tenants TO app_customer USING (id = ctx('tenant'));
CREATE POLICY staff ON tenants TO app_staff USING (id = ANY(string_to_array(ctx('tenants'), ',')));
CREATE POLICY worker ON tenants TO app_worker USING (true);
