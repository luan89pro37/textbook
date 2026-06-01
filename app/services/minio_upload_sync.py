import os
from minio import Minio
from minio.error import S3Error
from pymongo import MongoClient
from app.core.config import get_settings
from datetime import datetime


def upload_and_sync_lesson(file_path: str, topic_id: str, lesson_num: int,
                           lesson_name: str, lesson_type: str, lesson_des: str):
    """
    Legacy helper: Upload file to MinIO then insert a lesson document in MongoDB.
    Returns dict: {lesson_id, mongo_id, minio_url}
    """
    cfg = get_settings()
    # MinIO client
    minio_client = Minio(
        cfg.minio_endpoint,
        access_key=cfg.minio_root_user,
        secret_key=cfg.minio_root_password,
        secure=cfg.minio_secure,
    )
    bucket = cfg.minio_bucket

    # Ensure bucket exists
    if not minio_client.bucket_exists(bucket):
        minio_client.make_bucket(bucket)

    lesson_id = f"{topic_id}_les-{lesson_num:02d}"
    object_key = f"documents/lop-10/tin-hoc/lesson/{topic_id}-lesson_{lesson_num:02d}.pdf"

    try:
        minio_client.fput_object(bucket, object_key, file_path)
        minio_url = f"http://{cfg.minio_endpoint}/{bucket}/{object_key}"
    except S3Error as e:
        raise Exception(f"MinIO upload failed: {e}")

    # Insert into MongoDB (upsert semantics by ai_lesson_id)
    mongo_client = None
    try:
        mongo_client = MongoClient(cfg.mongo_uri)
        db = mongo_client[cfg.mongo_db]
        coll = db["lesson"]
        now = datetime.utcnow()
        filt = {"ai_lesson_id": lesson_id}
        update = {
            "$set": {
                "job_id": None,
                "topic_num": None,
                "lesson_num": int(lesson_num),
                "lesson_name": lesson_name,
                "lesson_type": lesson_type,
                "lesson_des": lesson_des,
                "pdf_minio_key": object_key,
                "minio_url": minio_url,
                "asset_prefixes": {"documents": [minio_url], "images": [], "videos": []},
                "updated_at": now,
                "is_deleted": False,
            },
            "$setOnInsert": {"created_at": now},
        }
        coll.update_one(filt, update, upsert=True)
        doc = coll.find_one(filt)
        mongo_id = str(doc["_id"]) if doc else None
    except Exception as e:
        raise Exception(f"MongoDB insert failed: {e}")
    finally:
        try:
            if mongo_client:
                mongo_client.close()
        except Exception:
            pass

    return {
        "lesson_id": lesson_id,
        "mongo_id": mongo_id,
        "minio_url": minio_url,
    }


def sync_topic_from_minio(job_id: str, topic_num: int, topic_name: str, start_page: int | None, end_page: int | None, object_key: str, minio_url: str):
    """Upsert Topic document; return mongo_id."""
    cfg = get_settings()
    mongo_client = None
    try:
        mongo_client = MongoClient(cfg.mongo_uri)
        db = mongo_client[cfg.mongo_db]
        coll = db["topic"]
        now = datetime.utcnow()
        filt = {"job_id": job_id, "topic_num": int(topic_num)}
        update = {
            "$set": {
                "topic_name": topic_name,
                "start_page": int(start_page) if start_page is not None else None,
                "end_page": int(end_page) if end_page is not None else None,
                "pdf_minio_key": object_key,
                "minio_url": minio_url,
                "asset_prefixes": {"documents": [minio_url], "images": [], "videos": []},
                "updated_at": now,
                "is_deleted": False,
            },
            "$setOnInsert": {"created_at": now},
        }
        coll.update_one(filt, update, upsert=True)
        doc = coll.find_one(filt)
        mongo_id = str(doc["_id"]) if doc else None
        return {"topic_num": topic_num, "mongo_id": mongo_id, "minio_url": minio_url}
    finally:
        try:
            if mongo_client:
                mongo_client.close()
        except Exception:
            pass


def sync_chunk_from_minio(ai_chunk_id: str, job_id: str, topic_num: int, lesson_num: int, chunk_num: int, chunk_name: str, object_key: str, minio_url: str, postprocess_status: str = "pending"):
    """Upsert Chunk document; return mongo_id."""
    cfg = get_settings()
    mongo_client = None
    try:
        mongo_client = MongoClient(cfg.mongo_uri)
        db = mongo_client[cfg.mongo_db]
        coll = db["chunk"]
        now = datetime.utcnow()
        filt = {"ai_chunk_id": str(ai_chunk_id)} if ai_chunk_id else {"job_id": job_id, "topic_num": int(topic_num), "lesson_num": int(lesson_num), "chunk_num": int(chunk_num)}
        update = {
            "$set": {
                "job_id": job_id,
                "topic_num": int(topic_num),
                "lesson_num": int(lesson_num),
                "chunk_num": int(chunk_num),
                "chunk_name": chunk_name,
                "pdf_minio_key": object_key,
                "minio_url": minio_url,
                "postprocess_status": postprocess_status,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        }
        coll.update_one(filt, update, upsert=True)
        doc = coll.find_one(filt)
        mongo_id = str(doc["_id"]) if doc else None
        return {"ai_chunk_id": ai_chunk_id, "mongo_id": mongo_id, "minio_url": minio_url}
    finally:
        try:
            if mongo_client:
                mongo_client.close()
        except Exception:
            pass


def sync_lesson_from_minio(
    ai_lesson_id: str,
    job_id: str,
    topic_num: int,
    lesson_num: int,
    lesson_name: str,
    pdf_minio_key: str,
    minio_url: str,
    lesson_type: str | None = None,
    lesson_des: str | None = None,
) -> str | None:
    """Upsert Lesson document; return mongo_id."""
    cfg = get_settings()
    mongo_client = None
    try:
        mongo_client = MongoClient(cfg.mongo_uri)
        db = mongo_client[cfg.mongo_db]
        coll = db["lesson"]
        now = datetime.utcnow()
        filt = {"ai_lesson_id": str(ai_lesson_id)}
        update = {
            "$set": {
                "job_id": str(job_id),
                "topic_num": int(topic_num),
                "lesson_num": int(lesson_num),
                "lesson_name": lesson_name,
                "lesson_type": lesson_type,
                "lesson_des": lesson_des,
                "pdf_minio_key": pdf_minio_key,
                "minio_url": minio_url,
                "asset_prefixes": {"documents": [minio_url], "images": [], "videos": []},
                "updated_at": now,
                "is_deleted": False,
            },
            "$setOnInsert": {"created_at": now},
        }
        coll.update_one(filt, update, upsert=True)
        doc = coll.find_one(filt)
        return str(doc["_id"]) if doc else None
    finally:
        try:
            if mongo_client:
                mongo_client.close()
        except Exception:
            pass