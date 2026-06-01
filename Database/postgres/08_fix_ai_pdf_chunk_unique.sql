-- Safe migration: include topic_num in ai_pdf_chunks uniqueness (keeps existing rows)

ALTER TABLE ai_pdf_chunks
DROP CONSTRAINT IF EXISTS uq_ai_pdf_chunk_job_nums;

ALTER TABLE ai_pdf_chunks
ADD CONSTRAINT uq_ai_pdf_chunk_job_nums
UNIQUE (job_id, topic_num, lesson_num, chunk_num);
