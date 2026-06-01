-- Core relational schema (Metadata-Edu shape)

CREATE TABLE IF NOT EXISTS "class" (
    class_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    class_name VARCHAR(255) NOT NULL,
    minio_url TEXT,
    mongo_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS subject (
    subject_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_name VARCHAR(255) NOT NULL,
    subject_type VARCHAR(100) NOT NULL DEFAULT 'schoolbook',
    class_id UUID NOT NULL REFERENCES "class"(class_id) ON DELETE CASCADE,
    minio_url TEXT,
    mongo_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS topic (
    topic_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_num INT NOT NULL,
    topic_name VARCHAR(500) NOT NULL,
    subject_id UUID NOT NULL REFERENCES subject(subject_id) ON DELETE CASCADE,
    minio_url TEXT,
    mongo_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_topic_subject_num UNIQUE (subject_id, topic_num)
);

CREATE TABLE IF NOT EXISTS lesson (
    lesson_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lesson_num INT NOT NULL,
    lesson_name VARCHAR(500) NOT NULL,
    lesson_type VARCHAR(100),
    lesson_des TEXT,
    topic_id UUID NOT NULL REFERENCES topic(topic_id) ON DELETE CASCADE,
    minio_url TEXT,
    mongo_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_lesson_topic_num UNIQUE (topic_id, lesson_num)
);

CREATE TABLE IF NOT EXISTS chunk (
    chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_num INT NOT NULL,
    chunk_name VARCHAR(500) NOT NULL,
    chunk_des TEXT,
    lesson_id UUID NOT NULL REFERENCES lesson(lesson_id) ON DELETE CASCADE,
    minio_url TEXT,
    mongo_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_chunk_lesson_num UNIQUE (lesson_id, chunk_num)
);

CREATE TABLE IF NOT EXISTS keyword (
    keyword_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    keyword_name VARCHAR(255) NOT NULL,
    keyword_slug VARCHAR(255) NOT NULL,
    mongo_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_keyword_slug UNIQUE (keyword_slug)
);

CREATE TABLE IF NOT EXISTS chunk_keyword (
    chunk_id UUID NOT NULL REFERENCES chunk(chunk_id) ON DELETE CASCADE,
    keyword_id UUID NOT NULL REFERENCES keyword(keyword_id) ON DELETE CASCADE,
    mongo_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (chunk_id, keyword_id)
);
