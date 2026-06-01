from contextlib import asynccontextmanager
import logging
import asyncpg
from neo4j import AsyncGraphDatabase
from app.core.config import get_settings

logger = logging.getLogger(__name__)

pool = None
neo4j_driver = None


async def init_pg():
    global pool
    cfg = get_settings()
    try:
        pool = await asyncpg.create_pool(
            host=cfg.postgres_host,
            port=cfg.postgres_port,
            user=cfg.postgres_user,
            password=cfg.postgres_password,
            database=cfg.postgres_db,
            min_size=5,
            max_size=20,
        )
        logger.info("Kết nối Postgres thành công!")
    except Exception as e:
        logger.exception(f"LỖI KẾT NỐI POSTGRES: {e}")
        raise


async def close_pg():
    global pool
    if pool:
        await pool.close()
        pool = None


async def init_neo4j():
    global neo4j_driver
    cfg = get_settings()
    try:
        neo4j_driver = AsyncGraphDatabase.driver(
            cfg.neo4j_uri,
            auth=(cfg.neo4j_user, cfg.neo4j_password),
        )
        await neo4j_driver.verify_connectivity()
        logger.info("Kết nối Neo4j thành công!")
    except Exception as e:
        logger.exception(f"LỖI KẾT NỐI NEO4J: {e}")
        # Không raise để app vẫn chạy được các API PostgreSQL khi Neo4j lỗi.
        neo4j_driver = None


async def close_neo4j():
    global neo4j_driver
    if neo4j_driver:
        await neo4j_driver.close()
        neo4j_driver = None


async def get_pg_pool():
    if pool is None:
        raise RuntimeError("PostgreSQL pool is not initialized")
    return pool


async def get_neo4j_driver():
    if neo4j_driver is None:
        raise RuntimeError("Neo4j driver is not initialized")
    return neo4j_driver


@asynccontextmanager
async def lifespan(app):
    await init_pg()
    await init_neo4j()
    try:
        yield
    finally:
        await close_neo4j()
        await close_pg()
