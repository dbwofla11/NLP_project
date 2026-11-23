-- The hosted workflow schema and its backend role are provisioned separately.
-- Local databases and preview-only projects may not have the production role.
DO $migration$
BEGIN
  IF to_regrole('daon_production_app') IS NOT NULL THEN
    GRANT DELETE ON TABLE daon_private.conversation_sessions TO daon_production_app;
  END IF;
END;
$migration$;
