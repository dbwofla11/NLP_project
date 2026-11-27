-- Counseling applications (2026-11-27): the app language per account, checked pre-counseling reports,
-- applications with the report as submitted, counselor access per center, and counselor sessions.
-- Same definitions as `python -m backend.workflow_store` (run that first with the role that owns the tables).
-- Everything is idempotent; the grants run only where the production backend role exists.
ALTER TABLE daon_private.accounts ADD COLUMN IF NOT EXISTS app_language TEXT NOT NULL DEFAULT 'ko';

CREATE TABLE IF NOT EXISTS daon_private.counseling_reports (
  session_id TEXT PRIMARY KEY REFERENCES daon_private.conversation_sessions(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES daon_private.accounts(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  document TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daon_private.counseling_applications (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES daon_private.accounts(id) ON DELETE CASCADE,
  session_id TEXT NOT NULL REFERENCES daon_private.conversation_sessions(id) ON DELETE CASCADE,
  center_id TEXT NOT NULL,
  request_key TEXT,
  preferred_language TEXT NOT NULL,
  applicant_name TEXT NOT NULL,
  report_version INTEGER NOT NULL,
  report TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  reviewed_at TEXT,
  reviewed_by TEXT REFERENCES daon_private.accounts(id) ON DELETE SET NULL,
  UNIQUE (user_id, session_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS applications_request_key ON daon_private.counseling_applications(user_id, request_key);
CREATE INDEX IF NOT EXISTS applications_center ON daon_private.counseling_applications(center_id, created_at DESC);
CREATE TABLE IF NOT EXISTS daon_private.counselor_admins (
  user_id TEXT PRIMARY KEY REFERENCES daon_private.accounts(id) ON DELETE CASCADE,
  center_id TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daon_private.admin_tokens (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES daon_private.accounts(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS admin_tokens_owner ON daon_private.admin_tokens(user_id);

ALTER TABLE daon_private.counseling_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE daon_private.counseling_applications ENABLE ROW LEVEL SECURITY;
ALTER TABLE daon_private.counselor_admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE daon_private.admin_tokens ENABLE ROW LEVEL SECURITY;

DO $migration$
DECLARE
  target TEXT;
BEGIN
  FOREACH target IN ARRAY ARRAY['PUBLIC', 'anon', 'authenticated'] LOOP
    IF target = 'PUBLIC' OR to_regrole(target) IS NOT NULL THEN
      EXECUTE format('REVOKE ALL ON daon_private.counseling_reports, daon_private.counseling_applications, '
                     'daon_private.counselor_admins, daon_private.admin_tokens FROM %s', target);
    END IF;
  END LOOP;
  IF to_regrole('daon_production_app') IS NOT NULL THEN
    GRANT SELECT, INSERT, UPDATE ON TABLE daon_private.counseling_reports, daon_private.counseling_applications
      TO daon_production_app;
    GRANT SELECT ON TABLE daon_private.counselor_admins TO daon_production_app;
    GRANT SELECT, INSERT, DELETE ON TABLE daon_private.admin_tokens TO daon_production_app;
    GRANT SELECT (app_language), INSERT (app_language), UPDATE (app_language) ON TABLE daon_private.accounts
      TO daon_production_app;
  END IF;
END;
$migration$;
