from fastapi import APIRouter, HTTPException, Query
from app.core.database import get_neo4j_driver

router = APIRouter(prefix="/kg", tags=["Knowledge Graph"])


@router.get("/categories")
async def get_kg_categories():
    driver = await get_neo4j_driver()

    cypher = """
    MATCH (n)
    WHERE n:Class OR n:Subject OR n:Topic OR n:Keyword
    RETURN
        labels(n)[0] AS label,
        coalesce(
            n.id,
            n.class_id,
            n.subject_id,
            n.topic_id,
            n.keyword_id
        ) AS id,
        coalesce(
            n.name,
            n.class_name,
            n.subject_name,
            n.topic_name,
            n.keyword_name
        ) AS name,
        n.class_id AS class_id,
        n.subject_id AS subject_id
    ORDER BY label, name
    """

    result_data = {
        "classes": [],
        "subjects": [],
        "topics": [],
        "keywords": []
    }

    async with driver.session() as session:
        result = await session.run(cypher)

        async for record in result:
            label = record["label"]
            item = {
                "id": record["id"],
                "name": record["name"],
                "type": label.lower()
            }

            if label == "Subject":
                item["class_id"] = record["class_id"]

            if label == "Topic":
                item["subject_id"] = record["subject_id"]

            if label == "Class":
                result_data["classes"].append(item)
            elif label == "Subject":
                result_data["subjects"].append(item)
            elif label == "Topic":
                result_data["topics"].append(item)
            elif label == "Keyword":
                result_data["keywords"].append(item)

    return result_data


@router.get("/keywords/{keyword_id}/lessons")
async def get_lessons_by_keyword(keyword_id: str):
    driver = await get_neo4j_driver()

    cypher = """
    MATCH (k:Keyword)
    WHERE coalesce(k.id, k.keyword_id) = $keyword_id

    MATCH (ch:Chunk)-[:HAS_KEYWORD]->(k)
    MATCH (l:Lesson)-[:HAS_CHUNK]->(ch)

    OPTIONAL MATCH (t:Topic)-[:HAS_LESSON]->(l)
    OPTIONAL MATCH (s:Subject)-[:HAS_TOPIC]->(t)
    OPTIONAL MATCH (c:Class)-[:HAS_SUBJECT]->(s)

    RETURN
        coalesce(k.id, k.keyword_id) AS keyword_id,
        coalesce(k.name, k.keyword_name) AS keyword_name,

        coalesce(l.id, l.lesson_id) AS lesson_id,
        coalesce(l.name, l.lesson_name) AS lesson_name,
        l.lesson_type AS lesson_type,
        coalesce(l.description, l.lesson_des) AS lesson_des,

        coalesce(ch.id, ch.chunk_id) AS chunk_id,
        coalesce(ch.name, ch.chunk_name) AS chunk_name,
        coalesce(ch.description, ch.chunk_des, ch.content) AS chunk_des,

        coalesce(t.id, t.topic_id) AS topic_id,
        coalesce(t.name, t.topic_name) AS topic_name,

        coalesce(s.id, s.subject_id) AS subject_id,
        coalesce(s.name, s.subject_name) AS subject_name,

        coalesce(c.id, c.class_id) AS class_id,
        coalesce(c.name, c.class_name) AS class_name

    ORDER BY lesson_name, chunk_id
    """

    lessons_map = {}
    keyword_info = {
        "id": keyword_id,
        "name": None
    }

    async with driver.session() as session:
        result = await session.run(cypher, keyword_id=keyword_id)

        async for record in result:
            keyword_info["name"] = record["keyword_name"]

            lesson_id = record["lesson_id"]

            if lesson_id not in lessons_map:
                lessons_map[lesson_id] = {
                    "lesson_id": lesson_id,
                    "lesson_name": record["lesson_name"],
                    "lesson_type": record["lesson_type"],
                    "lesson_des": record["lesson_des"],
                    "class_id": record["class_id"],
                    "class_name": record["class_name"],
                    "subject_id": record["subject_id"],
                    "subject_name": record["subject_name"],
                    "topic_id": record["topic_id"],
                    "topic_name": record["topic_name"],
                    "file_url": f"http://localhost:8000/api/files/{lesson_id}",
                    "download_url": f"http://localhost:8000/api/files/{lesson_id}/download",
                    "chunks": []
                }

            lessons_map[lesson_id]["chunks"].append({
                "chunk_id": record["chunk_id"],
                "chunk_name": record["chunk_name"],
                "chunk_des": record["chunk_des"]
            })

    return {
        "keyword": keyword_info,
        "lessons": list(lessons_map.values())
    }