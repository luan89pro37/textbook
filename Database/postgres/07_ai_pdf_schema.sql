-- Temporary review tables for internal AI PDF processing (not canonical curriculum)

CREATE TABLE IF NOT EXISTS ai_pdf_jobs (
    job_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    book_name VARCHAR(500) NOT NULL,
    class_name VARCHAR(255) NOT NULL,
    subject_name VARCHAR(255) NOT NULL,
    subject_type VARCHAR(100) NOT NULL DEFAULT 'schoolbook',
    status VARCHAR(64) NOT NULL DEFAULT 'uploaded',
    stage VARCHAR(128),
    message TEXT,
    source_object_key TEXT,
    source_minio_url TEXT,
    error_message TEXT,
    topic_count INT NOT NULL DEFAULT 0,
    lesson_count INT NOT NULL DEFAULT 0,
    chunk_count INT NOT NULL DEFAULT 0,
    topics_approved BOOLEAN NOT NULL DEFAULT FALSE,
    lessons_approved BOOLEAN NOT NULL DEFAULT FALSE,
    chunks_approved BOOLEAN NOT NULL DEFAULT FALSE,
    imported_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ai_pdf_topics (
    ai_topic_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES ai_pdf_jobs(job_id) ON DELETE CASCADE,
    topic_num INT NOT NULL,
    topic_name VARCHAR(500) NOT NULL,
    start_page INT,
    end_page INT,
    raw_heading VARCHAR(500),
    raw_title VARCHAR(500),
    approved BOOLEAN NOT NULL DEFAULT FALSE,
    topic_object_key TEXT,
    topic_minio_url TEXT,
    raw_data JSONB,
    sort_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ai_pdf_topic_job_num UNIQUE (job_id, topic_num)
);

CREATE TABLE IF NOT EXISTS ai_pdf_lessons (
    ai_lesson_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES ai_pdf_jobs(job_id) ON DELETE CASCADE,
    topic_num INT NOT NULL,
    lesson_num INT NOT NULL,
    lesson_name VARCHAR(500) NOT NULL,
    lesson_type VARCHAR(100),
    approved BOOLEAN NOT NULL DEFAULT FALSE,
    raw_data JSONB,
    sort_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ai_pdf_lesson_job_nums UNIQUE (job_id, topic_num, lesson_num)
);

CREATE TABLE IF NOT EXISTS ai_pdf_chunks (
    ai_chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES ai_pdf_jobs(job_id) ON DELETE CASCADE,
    topic_num INT NOT NULL,
    lesson_num INT NOT NULL,
    chunk_num INT NOT NULL,
    chunk_name VARCHAR(500) NOT NULL,
    start_page INT,
    end_page INT,
    chunk_des TEXT,
    approved BOOLEAN NOT NULL DEFAULT FALSE,
    chunk_object_key TEXT,
    chunk_minio_url TEXT,
    raw_data JSONB,
    sort_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ai_pdf_chunk_job_nums UNIQUE (job_id, topic_num, lesson_num, chunk_num)
);

CREATE INDEX IF NOT EXISTS idx_ai_pdf_jobs_status ON ai_pdf_jobs(status);
CREATE INDEX IF NOT EXISTS idx_ai_pdf_topics_job ON ai_pdf_topics(job_id);
CREATE INDEX IF NOT EXISTS idx_ai_pdf_lessons_job ON ai_pdf_lessons(job_id);
CREATE INDEX IF NOT EXISTS idx_ai_pdf_chunks_job ON ai_pdf_chunks(job_id);
