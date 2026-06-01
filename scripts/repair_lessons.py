#!/usr/bin/env python3
"""
Script để sửa lại các lessons bị thiếu minio_url và mongo_id.

Usage:
    python scripts/repair_lessons.py <job_id>
"""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path to import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import init_pool
from app.services.ai_pdf_lesson_service import repair_lessons_missing_assets


async def main(job_id: str):
    """Repair lessons missing assets for the specified job."""
    pool = await init_pool()
    if pool is None:
        print("ERROR: Could not initialize database pool")
        sys.exit(1)

    try:
        print(f"Starting lesson repair for job: {job_id}")
        result = await repair_lessons_missing_assets(pool, job_id)
        
        lessons = result.get("lessons", [])
        print(f"\nRepair completed! {len(lessons)} lessons processed:")
        
        for lesson in lessons:
            status = []
            if lesson.get("lesson_minio_url"):
                status.append("✓ minio_url")
            else:
                status.append("✗ minio_url")
            
            if lesson.get("mongo_id"):
                status.append("✓ mongo_id")
            else:
                status.append("✗ mongo_id")
            
            print(f"  Lesson {lesson.get('lesson_num')}: {' '.join(status)}")
        
        # Summary
        lessons_with_minio = sum(1 for l in lessons if l.get("lesson_minio_url"))
        lessons_with_mongo = sum(1 for l in lessons if l.get("mongo_id"))
        print(f"\nSummary:")
        print(f"  Total lessons: {len(lessons)}")
        print(f"  With minio_url: {lessons_with_minio}")
        print(f"  With mongo_id: {lessons_with_mongo}")
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        if pool:
            await pool.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scripts/repair_lessons.py <job_id>")
        print("\nExample:")
        print("  python scripts/repair_lessons.py 12abc345-def6-7890-ghij-klmnopqrst12")
        sys.exit(1)
    
    job_id = sys.argv[1]
    asyncio.run(main(job_id))
