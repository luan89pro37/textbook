-- Add MongoDB IDs and timestamps for AI PDF assets and main tables
-- This migration is safe to run multiple times thanks to IF NOT EXISTS

-- AI review tables
ALTER TABLE ai_pdf_topics
ADD COLUMN IF NOT EXISTS mongo_id TEXT;

ALTER TABLE ai_pdf_lessons
ADD COLUMN IF NOT EXISTS start_page INTEGER,
ADD COLUMN IF NOT EXISTS end_page INTEGER,
ADD COLUMN IF NOT EXISTS lesson_object_key TEXT,
ADD COLUMN IF NOT EXISTS lesson_minio_url TEXT,
ADD COLUMN IF NOT EXISTS mongo_id TEXT;

ALTER TABLE ai_pdf_chunks
ADD COLUMN IF NOT EXISTS mongo_id TEXT;

-- Main tables
ALTER TABLE "topic"
ADD COLUMN IF NOT EXISTS mongo_id TEXT,
ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW(),
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

ALTER TABLE "lesson"
ADD COLUMN IF NOT EXISTS minio_url TEXT,
ADD COLUMN IF NOT EXISTS mongo_id TEXT,
ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW(),
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

ALTER TABLE "chunk"
ADD COLUMN IF NOT EXISTS mongo_id TEXT,
ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW(),
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

-- Ensure migrations don't fail if columns already exist
-- No further destructive changes.
