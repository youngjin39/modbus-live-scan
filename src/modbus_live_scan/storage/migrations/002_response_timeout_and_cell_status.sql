ALTER TABLE serial_profiles
    ADD COLUMN response_timeout_ms INTEGER NOT NULL DEFAULT 1000;

ALTER TABLE map_cells ADD COLUMN status TEXT;
ALTER TABLE map_cells ADD COLUMN error_reason TEXT;

INSERT INTO schema_version(version, applied_at)
VALUES (2, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
