# SDCC Real-Time Cricket Player Auction Platform

A production-ready, server-authoritative real-time cricket player auction web application featuring 4 teams (`Team Kanav`, `Team Gorish`, `Team Avish`, `Team Chirag`), 28 auctioned players across `GOAT` (1,000 pts base) and `Players` (200 pts base) plus 4 pre-assigned team captains (32 total players, 8 per squad), 10,000-pt purses, 100-pt increments, randomized persisted player sequences, 15-second anti-sniping countdown timers, minimum squad reserve protection, read-only public spectator mode, Big-Screen TV mode, and CSV/PDF reporting.

---

## Architecture & Key Documents

- System architecture, database schema, state machine, algorithms, and WebSocket contract: [ARCHITECTURE.md](ARCHITECTURE.md)
- Backend (FastAPI + SQLAlchemy + Alembic + PostgreSQL): `backend/`
- Frontend (Next.js + React + TypeScript + Tailwind CSS): `frontend/`
- Local infrastructure & Cloudflare Tunnel: `docker-compose.yml`, `cloudflared/`, `scripts/`

---

## Quick Start (Local Development Without Docker)

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
# Configure DATABASE_URL in backend\.env (PostgreSQL recommended)
python -m app.seed
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend (Next.js)

```powershell
cd frontend
copy .env.local.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000`.

### Default Seeded Accounts

| Role | Username | Password |
|---|---|---|
| Auctioneer / Admin | `admin` | `admin123` |
| Captain 1 (Team Kanav — Kanav Bajaj) | `captain1` | `captain123` |
| Captain 2 (Team Gorish — Gorish Mediratta) | `captain2` | `captain123` |
| Captain 3 (Team Avish — Avish Khera) | `captain3` | `captain123` |
| Captain 4 (Team Chirag — Chirag Verma) | `captain4` | `captain123` |
| Spectator (Public Read-Only) | *(No login required via public link)* | — |

---

## Full Docker Hosting (Self-Hosted on Your Machine + Shareable Captain Link)

All services — **PostgreSQL**, **FastAPI Backend**, **Next.js Frontend**, **Nginx Reverse Proxy**, and **Cloudflare Tunnel** — run in Docker on your machine under a single shareable URL.

### 1. Start Docker Desktop & Launch the Full Stack

Ensure Docker Desktop is running, then from the repository root:

```powershell
# Optional: create .env to customize passwords/secrets
copy .env.example .env

# Start PostgreSQL, Backend, Frontend, Proxy, and a public Cloudflare Quick Tunnel:
.\scripts\start.ps1
```

On startup, `.\scripts\start.ps1` automatically prints:
- **Public Captain Login Link** (`https://<random>.trycloudflare.com/login`) — share this link with Captains anywhere on the internet (no Cloudflare account or domain required).
- **Same Wi-Fi / LAN Link** (`http://<your-ip>:8080/login`) — share with devices on the same local network.
- **Localhost (Host / Big-Screen TV)** (`http://localhost:8080`).

Other hosting modes:
```powershell
# Local + LAN only (no public tunnel):
.\scripts\start.ps1 -LocalOnly

# Custom domain using CLOUDFLARE_TUNNEL_TOKEN in .env:
.\scripts\start.ps1 -NamedTunnel

# Print the current shareable links at any time:
.\scripts\link.ps1
```

### 2. Port Existing Local Database (`local_auction.db`) & Uploads to Docker

On a fresh start, Docker PostgreSQL is automatically migrated and seeded with the 4 teams (`Team Kanav`, `Team Gorish`, `Team Avish`, `Team Chirag`), 4 pre-assigned captains, `GOAT` (4 players @ 1,000 pts) + `Players` (24 players @ 200 pts), and 10,000-pt purses.

If you already created or edited players, teams, auctions, or uploaded photos/logos locally in `backend/local_auction.db`, port them into Docker PostgreSQL with:

```powershell
.\scripts\port-local-db.ps1
```

---

## Operations, Health Checks & Backups

| Task | Command |
|---|---|
| Start full stack + public Captain link | `.\scripts\start.ps1` |
| Show current Captain / LAN / Local links | `.\scripts\link.ps1` |
| Port `backend/local_auction.db` to Docker | `.\scripts\port-local-db.ps1` |
| Stop stack (preserves DB & uploads volumes) | `.\scripts\stop.ps1` |
| Check proxy, backend, DB & tunnel health | `.\scripts\health.ps1` |
| Check tunnel logs | `docker compose logs -f cloudflared` |
| View backend logs | `docker compose logs -f backend` |
| Back up PostgreSQL | `.\scripts\backup.ps1` |
| Restore PostgreSQL backup | `.\scripts\restore.ps1 -BackupFile .\backups\sdcc_auction_YYYYMMDD_HHMMSS.sql` |

---

## Automated Tests

Run the full backend unit, concurrency, WebSocket, and reporting test suite:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

To run the test suite directly against PostgreSQL:

```powershell
$env:TEST_DATABASE_URL="postgresql+asyncpg://auction:auction@127.0.0.1:5432/sdcc_auction_test"
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

Frontend verification:

```powershell
cd frontend
npm run typecheck
npm run build
```
