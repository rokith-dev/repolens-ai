# Deployment & Operations Guide

RepoLens AI supports two deployment modes:

## 1. Local Windows Development (Recommended for Active Coding)

- MySQL 8.0 runs locally on `127.0.0.1:3306` (`repolens_db`).
- Qdrant runs in Docker via `docker-compose.yml` (`127.0.0.1:6333-6334`, volume `repolens_qdrant_storage`).
- FastAPI backend runs in `.venv` on `http://127.0.0.1:8000`.
- React + Vite frontend runs via `npm run dev` on `http://127.0.0.1:5173`.

```bat
cd D:\Projects\RepoLens\repolens-ai
docker compose up -d
cd backend && ..\.venv\Scripts\alembic.exe upgrade head && cd ..
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal:

```bat
cd D:\Projects\RepoLens\repolens-ai\frontend
npm run dev
```

## 2. Full Self-Hosted Docker Compose Stack

Uses `docker-compose.full.yml` with isolated named volumes (`repolens_mysql_data`, `repolens_qdrant_stack_storage`, `repolens_data`, `repolens_hf_cache`) so it does **not** conflict with existing local MySQL or Qdrant instances.

```bat
cd D:\Projects\RepoLens\repolens-ai
docker compose -f docker-compose.full.yml up --build -d
```

- Frontend (Nginx + SPA + `/api/` reverse proxy): `http://127.0.0.1:8080`
- MySQL & Qdrant stay internal to the Docker network (not exposed publicly).
- Backend runs `alembic upgrade head` automatically before starting Uvicorn.
- First startup downloads Hugging Face embedding/reranker models into `repolens_hf_cache` (cached across restarts).

## 3. Security Notice

Authentication and multi-user authorization are **not** implemented yet. Run RepoLens AI on `localhost` or a trusted private network — do **not** expose it directly to the public internet without adding authentication and TLS.

## 4. Backup & Recovery

- **MySQL:** `docker exec repolens-mysql-stack mysqldump -u root -p repolens_db > backup.sql`
- **Qdrant:** Back up the `repolens_qdrant_stack_storage` Docker volume (or local `repolens_qdrant_storage`).
- **Snapshots:** Back up the `repolens_data` volume (or local `data/snapshots/`).
