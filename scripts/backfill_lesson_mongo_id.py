#!/usr/bin/env python3
"""
Backfill ai_pdf_lessons.mongo_id by matching MinIO keys / URLs against MongoDB `lesson` collection.
Usage:
  python scripts/backfill_lesson_mongo_id.py --pg-dsn "host=... dbname=... user=... password=..." --mongo-uri "mongodb://..." --mongo-db "mydb"
Environment variables supported: PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE and MONGO_URI/MONGO_DB
"""
import os
import argparse
import sys
from typing import Optional

try:
    import psycopg2
    from psycopg2.extras import DictCursor
    from pymongo import MongoClient
except Exception as exc:
    print("Missing dependency: install with 'pip install psycopg2-binary pymongo'", file=sys.stderr)
    raise


def get_pg_conn(dsn: Optional[str]):
    if dsn:
        return psycopg2.connect(dsn)
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ.get("PGDATABASE") or os.environ.get("PGDB"),
        user=os.environ.get("PGUSER"),
        password=os.environ.get("PGPASSWORD"),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-dsn", help="Postgres DSN string (optional)")
    parser.add_argument("--mongo-uri", help="MongoDB URI (optional, or set MONGO_URI env)")
    parser.add_argument("--mongo-db", help="MongoDB database name (optional, or set MONGO_DB env)")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of rows to process (0 = all)")
    args = parser.parse_args()

    mongo_uri = args.mongo_uri or os.environ.get("MONGO_URI")
    mongo_db = args.mongo_db or os.environ.get("MONGO_DB")
    if not mongo_uri or not mongo_db:
        print("Please provide --mongo-uri and --mongo-db (or set MONGO_URI and MONGO_DB)")
        sys.exit(2)

    conn = get_pg_conn(args.pg_dsn)
    cur = conn.cursor(cursor_factory=DictCursor)
    mongo = MongoClient(mongo_uri)
    coll = mongo[mongo_db]["lesson"]

    q = "SELECT ai_lesson_id, lesson_object_key, lesson_minio_url FROM ai_pdf_lessons WHERE (mongo_id IS NULL OR mongo_id = '') AND (lesson_object_key IS NOT NULL OR lesson_minio_url IS NOT NULL)"
    if args.limit and args.limit > 0:
        q = q + f" LIMIT {int(args.limit)}"

    cur.execute(q)
    rows = cur.fetchall()
    total = len(rows)
    print(f"Found {total} ai_pdf_lessons to check for Mongo matches")

    updated = 0
    skipped = 0
    for r in rows:
        ai_lesson_id = str(r["ai_lesson_id"]) if r["ai_lesson_id"] is not None else None
        obj_key = r.get("lesson_object_key")
        url = r.get("lesson_minio_url")
        found = None

        search_queries = []
        if obj_key:
            search_queries.append({"pdf_minio_key": obj_key})
        if url:
            search_queries.append({"minio_url": url})
            # also try asset_prefixes.documents contains url
            search_queries.append({"asset_prefixes.documents": url})

        for qdoc in search_queries:
            try:
                doc = coll.find_one(qdoc)
            except Exception:
                doc = None
            if doc:
                found = doc
                break

        if not found:
            skipped += 1
            print(f"No Mongo match for ai_lesson_id={ai_lesson_id} obj_key={obj_key} url={url}")
            continue

        mongo_id = str(found.get("_id"))
        try:
            cur.execute("UPDATE ai_pdf_lessons SET mongo_id = %s, updated_at = NOW() WHERE ai_lesson_id = %s", (mongo_id, ai_lesson_id))
            conn.commit()
            updated += 1
            print(f"Updated ai_lesson_id={ai_lesson_id} -> mongo_id={mongo_id}")
        except Exception as exc:
            conn.rollback()
            print(f"Failed to update ai_lesson_id={ai_lesson_id}: {exc}")

    print(f"Done. updated={updated} skipped={skipped} total={total}")
    cur.close()
    conn.close()
    mongo.close()


if __name__ == '__main__':
    main()
