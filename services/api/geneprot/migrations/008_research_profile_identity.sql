ALTER TABLE runs ADD COLUMN variant_origin TEXT NOT NULL DEFAULT 'unspecified';
ALTER TABLE runs ADD COLUMN reference_sha256 TEXT;
