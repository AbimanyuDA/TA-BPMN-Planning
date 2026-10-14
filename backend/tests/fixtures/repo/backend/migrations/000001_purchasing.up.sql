CREATE TABLE purchase_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  purpose text NOT NULL,
  status text NOT NULL CHECK (status IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED'))
);

CREATE INDEX purchase_requests_status_idx ON purchase_requests (status);

CREATE TABLE audit_entries (
  id bigserial PRIMARY KEY,
  trace_id text NOT NULL,
  entity_id uuid NOT NULL
);
