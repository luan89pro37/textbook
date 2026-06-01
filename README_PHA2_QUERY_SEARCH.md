# Pha 2 — Truy vấn & Tìm kiếm (T5–T6)

Tài liệu chi tiết về API Pha 2 nằm trong [README.md](README.md#tìm-kiếm-và-rag-pha-2).

## File liên quan

- `app/api/routes_query.py`
- `app/api/routes_search.py`
- `app/services/ai_service.py`
- `app/services/search_service.py`
- `app/services/rag_service.py`
- `app/core/database.py`
- `Database/postgres/06_search_rag_migration.sql` *(khi có trong repo)*
- `docker-compose.yml`
- `.env.example`

## Checklist yêu cầu

### BE-1 — `POST /api/query`

- Gọi Gemini có retry và timeout
- Xử lý lỗi 400 / 500 / 504
- Lấy context từ PostgreSQL + Neo4j trước khi trả lời
- Response: `answer`, `citations`, `context_count`, `model`

### BE-2 — `GET /api/search`

- Truy vấn PostgreSQL + Neo4j
- Phân trang `page`, `size`
- Lọc `category`, `tag`, `date_from`, `date_to`
