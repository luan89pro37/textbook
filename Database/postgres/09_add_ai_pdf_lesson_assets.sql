-- Migration: add lesson asset metadata for AI PDF import
ALTER TABLE ai_pdf_lessons
ADD COLUMN IF NOT EXISTS start_page INTEGER,
ADD COLUMN IF NOT EXISTS end_page INTEGER,
ADD COLUMN IF NOT EXISTS lesson_object_key TEXT,
ADD COLUMN IF NOT EXISTS lesson_minio_url TEXT,
ADD COLUMN IF NOT EXISTS mongo_id TEXT;
