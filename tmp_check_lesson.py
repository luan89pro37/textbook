import os
import asyncio
import asyncpg
from dotenv import load_dotenv
load_dotenv('.env')
async def main():
    try:
        conn = await asyncpg.connect(host=os.getenv('POSTGRES_HOST','localhost'), port=int(os.getenv('POSTGRES_PORT',5432)), user=os.getenv('POSTGRES_USER'), password=os.getenv('POSTGRES_PASSWORD'), database=os.getenv('POSTGRES_DB'))
    except Exception as e:
        print('CONNECT_ERR', e)
        return
    rows = await conn.fetch('SELECT lesson_id, lesson_num, lesson_name, minio_url, mongo_id FROM lesson ORDER BY lesson_num LIMIT 5')
    for r in rows:
        print(dict(r))
    await conn.close()
asyncio.run(main())
