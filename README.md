# Edu Platform (textbook)

Nền tảng quản lý metadata sách giáo khoa: backend FastAPI (`app/`) và frontend React/Vite (`frontend/`).
Hỗ trợ upload/ review PDF, quản lý metadata (class/subject/topic/lesson/chunk/keyword), lưu trữ file trên MinIO, đồng bộ Neo4j và truy vấn RAG qua Gemini.

## Tóm tắt nhanh

- Backend: FastAPI (entry: `app.main:app`)
- Frontend: React + Vite (thư mục `frontend/`)
- DB & services: PostgreSQL (+pgvector), Neo4j, MongoDB, MinIO

## Tính năng chính

- CRUD metadata: lớp / môn / chủ đề / bài / chunk / từ khóa
- Upload PDF, review (frontend) và import metadata
- Đồng bộ PostgreSQL → Neo4j (Knowledge Graph)
- Tìm kiếm kết hợp (Postgres + Neo4j) và RAG qua Gemini

## Yêu cầu

- Python 3.11+
- Node.js 18+ (frontend dev)
- Docker & Docker Compose (khuyến nghị để chạy DB/MinIO/Neo4j/Mongo)
- Khóa Gemini API để sử dụng RAG và các tính năng AI liên quan

## Cài đặt nhanh (Local)

1) Backend

```bash
python -m venv .venv
.venv\Scripts\activate     # Windows
# source .venv/bin/activate # macOS / Linux
pip install -r requirements.txt
copy .env.example .env      # Windows
# cp .env.example .env      # macOS / Linux
```

2) Frontend

```bash
cd frontend
npm install
```

## Chạy (Dev)

1) Khởi hạ tầng (DB/MinIO/Neo4j/Mongo):

```bash
docker compose up -d postgres neo4j mongodb minio
```

2) Chạy backend:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

3) Chạy frontend:

```bash
cd frontend
npm run dev
```

API docs (Swagger): http://localhost:8000/docs
Frontend (Vite): http://localhost:5173

## Chạy bằng Docker Compose (toàn bộ stack)

```bash
docker compose up -d --build
```

Sau khi khởi, các URL quan trọng:

- API + Swagger: http://localhost:8000/docs
- Health: http://localhost:8000/health
- MinIO Console: http://localhost:9001
- Neo4j Browser: http://localhost:7474

Thư mục `Database/` chứa script init SQL/Cypher (dùng khi khởi DB lần đầu bằng Docker).

## Biến môi trường (chính)

Sao chép `.env.example` → `.env` và chỉnh theo môi trường.

- `APP_PORT` — cổng API (mặc định `8000`)
- `SECRET_KEY` — khóa bí mật (JWT/session) (bắt buộc production)
- `POSTGRES_*` — kết nối PostgreSQL
- `NEO4J_URI` — kết nối Neo4j, ví dụ `bolt://neo4j:7687` (trong Docker) hoặc `bolt://localhost:7687` (local)
- `MONGO_*` — MongoDB
- `MINIO_ENDPOINT`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_BUCKET` — MinIO
- `GEMINI_API_KEY`, `GEMINI_MODEL` — Gemini API
- `VITE_API_BASE_URL` — frontend → backend (mặc định `http://localhost:8000`)

Tạo `SECRET_KEY` an toàn:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## API chính (tổng quan)

- `GET /health` — kiểm tra service
- Swagger: `GET /docs`

Metadata (ví dụ): `/api/class`, `/api/subject`, `/api/topic`, `/api/lesson`, `/api/chunk`, `/api/keyword`

Upload / pipeline (legacy) và AI PDF:

- AI PDF (recommended): `/api/ai-pdf/*` — tạo job, extract, approve topics/lessons/chunks, import-postgres
- Legacy pipeline proxy: các route `/api/jobs/*` có thể forward sang gemini-pdf-pipeline-service (tùy cấu hình)

Tìm kiếm & RAG (Pha 2): `/api/search` (GET) và `/api/query` (POST) — kết hợp context từ PostgreSQL/Neo4j và gọi Gemini để trả lời kèm trích dẫn.

## Lưu ý & Troubleshooting

- Nếu gặp lỗi mount khi dùng Docker (Docker Desktop tạo thư mục thay vì file SQL), xóa các mục mount giả và chạy lại `docker compose`.
- Nếu cần reset volume Postgres dev: `docker compose down -v` (mất data dev).

## Tài liệu thêm

- Kiến trúc: docs/ARCHITECTURE.md
- Hướng dẫn Pha 2 tìm kiếm: README_PHA2_QUERY_SEARCH.md

## Contributing

Mọi thay đổi xin gửi PR; giữ `.env` riêng tư, không commit giá trị thật.

---

Nếu bạn muốn, tôi có thể:

- thêm hướng dẫn chạy cụ thể cho Windows hoặc Linux,
- rút gọn README hơn nữa, hoặc
- bổ sung ví dụ curl cho từng endpoint.

Xin cho biết bạn muốn cập nhật thêm gì.
  Nội dung chi tiết về API Pha 2 được tách trong file README_PHA2_QUERY_SEARCH.md và đã được ghép vào đây.

  ### File liên quan

  - `app/api/routes_query.py`
  - `app/api/routes_search.py`
  - `app/services/ai_service.py`
  - `app/services/search_service.py`
  - `app/services/rag_service.py`
  - `app/core/database.py`
  - `Database/postgres/06_search_rag_migration.sql` *(khi có trong repo)*
  - `docker-compose.yml`
  - `.env.example`

  ### Checklist yêu cầu

  #### BE-1 — `POST /api/query`

  - Gọi Gemini có retry và timeout
  - Xử lý lỗi 400 / 500 / 504
  - Lấy context từ PostgreSQL + Neo4j trước khi trả lời
  - Response: `answer`, `citations`, `context_count`, `model`

  #### BE-2 — `GET /api/search`

  - Truy vấn PostgreSQL + Neo4j
  - Phân trang `page`, `size`
  - Lọc `category`, `tag`, `date_from`, `date_to`

  > Ghi chú: phần Pha 2 này cũng được giữ nguyên trong file [README_PHA2_QUERY_SEARCH.md](README_PHA2_QUERY_SEARCH.md) nếu cần tham khảo tách rời.
```

Đã đáp ứng yêu cầu Pha 2:

- **BE-1**: Gemini có retry, timeout, lỗi 400/500/504, context từ PG + Neo4j, response đủ `answer` / `citations` / `context_count` / `model`
- **BE-2**: Search đa nguồn, phân trang, lọc `category` / `tag` / khoảng ngày

## Migration database

Script init Postgres chạy tự động lần đầu qua `docker-compose` (volume mới).

Nếu volume Postgres **đã tồn tại** từ trước, file init mới không tự áp dụng.

**Cách 1 — reset dev (mất data):**

```bash
docker compose down -v
docker compose up -d --build
```

**Cách 2 — migration thủ công (giữ data):**

```bash
docker exec -i edu_postgres psql -U edu_user -d edu_db < Database/postgres/06_search_rag_migration.sql
docker exec -i edu_postgres psql -U edu_user -d edu_db < Database/postgres/08_fix_ai_pdf_chunk_unique.sql
```

Migration `08_fix_ai_pdf_chunk_unique.sql` sửa unique constraint `ai_pdf_chunks` thành `(job_id, topic_num, lesson_num, chunk_num)` — an toàn, không xóa dữ liệu.

## Bảo mật

- Không commit `.env`, `SECRET_KEY`, khóa Gemini, hoặc credential MinIO/Mongo/Neo4j.
- `SECRET_KEY` đọc từ biến môi trường; development có default cảnh báo, production bắt buộc set.
- Chỉ chia sẻ `.env.example` khi cần hỗ trợ cấu hình.
- Nếu khóa API đã lộ, thu hồi và tạo khóa mới trước khi tiếp tục dev.

## Tài liệu thêm


# Edu Platform (textbook)

Quản lý metadata sách giáo khoa — backend FastAPI (`app/`) + frontend React/Vite (`frontend/`). Hỗ trợ upload/review PDF, lưu trữ MinIO, sync Neo4j và RAG (Gemini).

## Quick start

- Backend (Windows PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- Frontend:

```bash
cd frontend
npm install
npm run dev
```

- Docker (full stack):

```bash
docker compose up -d --build
```

## URLs quan trọng

- Swagger: http://localhost:8000/docs
- Health: http://localhost:8000/health
- Frontend: http://localhost:5173
- MinIO console: http://localhost:9001
- Neo4j Browser: http://localhost:7474

## Biến môi trường (tóm tắt)

Copy `.env.example` → `.env`. Các biến chính: `POSTGRES_*`, `NEO4J_URI`, `MONGO_*`, `MINIO_*`, `GEMINI_API_KEY`, `VITE_API_BASE_URL`, `SECRET_KEY`.

## API (tóm tắt)

- `GET /health`
- Swagger `/docs`
- Metadata: `/api/class`, `/api/subject`, `/api/topic`, `/api/lesson`, `/api/chunk`, `/api/keyword`
- AI PDF: `/api/ai-pdf/*` (job / extract / approve / import-postgres)
- Search: `GET /api/search`
- Query (RAG): `POST /api/query`

## Troubleshooting

- Docker mount lỗi: xóa các thư mục giả dưới `Database/` nếu Docker tạo nhầm, rồi khởi lại compose.
- Reset dev Postgres: `docker compose down -v` (mất data dev).

## Tài liệu

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [README_PHA2_QUERY_SEARCH.md](README_PHA2_QUERY_SEARCH.md)

## Contributing

- Gửi PR; không commit `.env` thật.

---

Phiên bản này rút gọn README để tập trung Quick Start, env và API overview. Nói rõ nếu bạn muốn ngắn hơn nữa hoặc cần ví dụ curl cho endpoint cụ thể.
