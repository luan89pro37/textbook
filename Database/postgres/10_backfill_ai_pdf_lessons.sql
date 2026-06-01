-- Backfill ai_pdf_lessons columns from raw_data and propagate to canonical lesson table
-- Run in a safe environment (transaction / test DB) first.

BEGIN;
-- Populate start_page / end_page from raw_data where possible
UPDATE ai_pdf_lessons
SET start_page = COALESCE(
    start_page,
    (CASE WHEN raw_data ? 'start' AND (raw_data->>'start') ~ '^[0-9]+' THEN (raw_data->>'start')::int ELSE NULL END),
    (CASE WHEN raw_data ? 'start_page' AND (raw_data->>'start_page') ~ '^[0-9]+' THEN (raw_data->>'start_page')::int ELSE NULL END)
),
end_page = COALESCE(
    end_page,
    (CASE WHEN raw_data ? 'end' AND (raw_data->>'end') ~ '^[0-9]+' THEN (raw_data->>'end')::int ELSE NULL END),
    (CASE WHEN raw_data ? 'end_page' AND (raw_data->>'end_page') ~ '^[0-9]+' THEN (raw_data->>'end_page')::int ELSE NULL END)
)
WHERE (start_page IS NULL OR end_page IS NULL) AND raw_data IS NOT NULL;

-- Populate lesson_object_key, lesson_minio_url, mongo_id from raw_data if present
UPDATE ai_pdf_lessons
SET lesson_object_key = COALESCE(lesson_object_key, raw_data->>'lesson_object_key', raw_data->>'object_key', raw_data->>'lesson_objectkey'),
    lesson_minio_url = COALESCE(lesson_minio_url, raw_data->>'lesson_minio_url', raw_data->>'minio_url'),
    mongo_id = COALESCE(mongo_id, raw_data->>'mongo_id')
WHERE (lesson_object_key IS NULL OR lesson_minio_url IS NULL OR mongo_id IS NULL) AND raw_data IS NOT NULL;

COMMIT;

-- Propagate MinIO/Mongo info into canonical lesson table by matching class/subject/topic/lesson numbers
BEGIN;
UPDATE lesson l
SET minio_url = COALESCE(l.minio_url, ai.lesson_minio_url, (ai.raw_data->>'lesson_minio_url'), (ai.raw_data->>'minio_url')),
    mongo_id = COALESCE(l.mongo_id, ai.mongo_id, (ai.raw_data->>'mongo_id')),
    updated_at = NOW()
FROM ai_pdf_lessons ai
JOIN ai_pdf_jobs job ON ai.job_id = job.job_id
JOIN topic t ON t.topic_num = ai.topic_num
JOIN subject s ON s.subject_id = t.subject_id
JOIN "class" c ON c.class_id = s.class_id
WHERE l.topic_id = t.topic_id
  AND l.lesson_num = ai.lesson_num
  AND (l.minio_url IS NULL OR l.minio_url = '')
  AND job.class_name = c.class_name
  AND job.subject_name = s.subject_name;
COMMIT;

-- Ensure timestamps are set on lessons
BEGIN;
UPDATE lesson SET created_at = NOW() WHERE created_at IS NULL;
UPDATE lesson SET updated_at = NOW() WHERE updated_at IS NULL;
COMMIT;
