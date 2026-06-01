-- Search and FK helper indexes

CREATE INDEX IF NOT EXISTS idx_class_name ON "class"(class_name);
CREATE INDEX IF NOT EXISTS idx_class_created_at ON "class"(created_at);

CREATE INDEX IF NOT EXISTS idx_subject_name ON subject(subject_name);
CREATE INDEX IF NOT EXISTS idx_subject_class_id ON subject(class_id);
CREATE INDEX IF NOT EXISTS idx_subject_created_at ON subject(created_at);

CREATE INDEX IF NOT EXISTS idx_topic_name ON topic(topic_name);
CREATE INDEX IF NOT EXISTS idx_topic_subject_id ON topic(subject_id);
CREATE INDEX IF NOT EXISTS idx_topic_created_at ON topic(created_at);

CREATE INDEX IF NOT EXISTS idx_lesson_name ON lesson(lesson_name);
CREATE INDEX IF NOT EXISTS idx_lesson_topic_id ON lesson(topic_id);
CREATE INDEX IF NOT EXISTS idx_lesson_created_at ON lesson(created_at);

CREATE INDEX IF NOT EXISTS idx_chunk_name ON chunk(chunk_name);
CREATE INDEX IF NOT EXISTS idx_chunk_des ON chunk(chunk_des);
CREATE INDEX IF NOT EXISTS idx_chunk_lesson_id ON chunk(lesson_id);
CREATE INDEX IF NOT EXISTS idx_chunk_created_at ON chunk(created_at);

CREATE INDEX IF NOT EXISTS idx_keyword_name ON keyword(keyword_name);
CREATE INDEX IF NOT EXISTS idx_keyword_slug ON keyword(keyword_slug);
CREATE INDEX IF NOT EXISTS idx_keyword_created_at ON keyword(created_at);

CREATE INDEX IF NOT EXISTS idx_chunk_keyword_chunk ON chunk_keyword(chunk_id);
CREATE INDEX IF NOT EXISTS idx_chunk_keyword_keyword ON chunk_keyword(keyword_id);
