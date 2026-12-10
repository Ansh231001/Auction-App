# Real-Time Cricket Player Auction Platform — System Architecture & Specification

This document defines the authoritative backend-first design before implementation.

---

## 1. Database Schema (PostgreSQL + SQLAlchemy + Alembic)

All tables use UUID primary keys (or BIGINT/UUID with explicit foreign keys, unique constraints, and indexes). Monetary/point amounts are stored as `INTEGER` (points, non-negative). Timestamps are `TIMESTAMPTZ` in UTC.

### Core Tables

1. **`users`**
   - `id` (UUID, PK)
   - `username` (VARCHAR(64), UNIQUE, NOT NULL)
   - `email` (VARCHAR(255), UNIQUE, NULLABLE)
   - `password_hash` (TEXT, NOT NULL)
   - `full_name` (VARCHAR(128), NOT NULL)
   - `role` (ENUM: `ADMIN`, `CAPTAIN`, `SPECTATOR`, NOT NULL)
   - `is_active` (BOOLEAN, DEFAULT TRUE)
   - `created_at` (TIMESTAMPTZ)

2. **`auctions`**
   - `id` (UUID, PK)
   - `name` (VARCHAR(150), NOT NULL)
   - `status` (ENUM: `DRAFT`, `LIVE`, `PAUSED`, `COMPLETED`, NOT NULL, DEFAULT `DRAFT`)
   - `num_teams` (INT, DEFAULT 4)
   - `initial_purse` (INT, DEFAULT 1000)
   - `base_price` (INT, DEFAULT 100)
   - `min_increment` (INT, DEFAULT 100)
   - `max_squad_size` (INT, DEFAULT 7)
   - `bidding_duration_sec` (INT, DEFAULT 15)
   - `anti_sniping_enabled` (BOOLEAN, DEFAULT TRUE)
   - `anti_sniping_threshold_sec` (INT, DEFAULT 5)
   - `anti_sniping_reset_sec` (INT, DEFAULT 15)
   - `min_squad_reserve_enabled` (BOOLEAN, DEFAULT TRUE)
   - `randomize_categories` (BOOLEAN, DEFAULT FALSE)
   - `current_round` (INT, DEFAULT 1)
   - `current_category_id` (UUID, FK -> `player_categories.id`, NULLABLE)
   - `current_auction_player_id` (UUID, FK -> `auction_players.id`, NULLABLE)
   - `current_highest_bid` (INT, NULLABLE)
   - `current_highest_team_id` (UUID, FK -> `teams.id`, NULLABLE)
   - `bidding_state` (ENUM: `IDLE`, `ACTIVE`, `PAUSED`, `EXPIRED`, `FINALIZED`, DEFAULT `IDLE`)
   - `bidding_deadline_at` (TIMESTAMPTZ, NULLABLE)
   - `paused_remaining_ms` (INT, NULLABLE)
   - `version` (BIGINT, NOT NULL, DEFAULT 1) — incremented atomically on every committed state change
   - `started_at`, `completed_at`, `created_at` (TIMESTAMPTZ)

3. **`teams`**
   - `id` (UUID, PK)
   - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
   - `name` (VARCHAR(100), NOT NULL)
   - `short_name` (VARCHAR(16), NOT NULL)
   - `color` (VARCHAR(16), NOT NULL, DEFAULT `#3B82F6`)
   - `logo_url` (TEXT, NULLABLE)
   - `initial_purse` (INT, NOT NULL)
   - `remaining_purse` (INT, NOT NULL)
   - `max_squad_size` (INT, NOT NULL)
   - `created_at` (TIMESTAMPTZ)
   - Constraints: `UNIQUE(auction_id, name)`, `CHECK (remaining_purse >= 0)`

4. **`team_members`**
   - `id` (UUID, PK)
   - `team_id` (UUID, FK -> `teams.id` ON DELETE CASCADE)
   - `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE)
   - `role_in_team` (VARCHAR(32), NOT NULL, DEFAULT `CAPTAIN`)
   - `assigned_at` (TIMESTAMPTZ)
   - Constraints: `UNIQUE(team_id, user_id)`

5. **`player_categories`**
   - `id` (UUID, PK)
   - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
   - `name` (VARCHAR(80), NOT NULL)
   - `display_order` (INT, NOT NULL)
   - `created_at` (TIMESTAMPTZ)
   - Constraints: `UNIQUE(auction_id, name)`

6. **`players`**
   - `id` (UUID, PK)
   - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
   - `category_id` (UUID, FK -> `player_categories.id` ON DELETE RESTRICT)
   - `player_code` (VARCHAR(32), NOT NULL) — unique human-friendly ID (e.g. `PLR-001`)
   - `full_name` (VARCHAR(128), NOT NULL)
   - `photo_url` (TEXT, NULLABLE)
   - `base_price` (INT, NOT NULL)
   - `batting_style` (VARCHAR(64), NULLABLE)
   - `bowling_style` (VARCHAR(64), NULLABLE)
   - `description` (TEXT, NULLABLE)
   - `stats_json` (JSONB, NOT NULL, DEFAULT `{}`)
   - `created_at` (TIMESTAMPTZ)
   - Constraints: `UNIQUE(auction_id, player_code)`

7. **`auction_categories`**
   - `id` (UUID, PK)
   - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
   - `category_id` (UUID, FK -> `player_categories.id` ON DELETE CASCADE)
   - `round_number` (INT, NOT NULL, DEFAULT 1)
   - `activation_order` (INT, NOT NULL)
   - `status` (ENUM: `PENDING`, `PREVIEW`, `ACTIVE`, `COMPLETED`, DEFAULT `PENDING`)
   - `sequence_seed` (VARCHAR(128), NULLABLE)
   - `sequence_generated_at` (TIMESTAMPTZ, NULLABLE)
   - `sequence_locked` (BOOLEAN, NOT NULL, DEFAULT FALSE)
   - Constraints: `UNIQUE(auction_id, category_id, round_number)`

8. **`auction_players`**
   - `id` (UUID, PK)
   - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
   - `player_id` (UUID, FK -> `players.id` ON DELETE CASCADE)
   - `category_id` (UUID, FK -> `player_categories.id` ON DELETE CASCADE)
   - `round_number` (INT, NOT NULL, DEFAULT 1)
   - `sequence_order` (INT, NULLABLE) — 1-based persisted randomized position within category & round
   - `status` (ENUM: `UPCOMING`, `LIVE`, `EXPIRED`, `SOLD`, `UNSOLD`, NOT NULL, DEFAULT `UPCOMING`)
   - `activated_at` (TIMESTAMPTZ, NULLABLE)
   - `finalized_at` (TIMESTAMPTZ, NULLABLE)
   - `sold_price` (INT, NULLABLE)
   - `winning_team_id` (UUID, FK -> `teams.id`, NULLABLE)
   - Constraints: `UNIQUE(auction_id, player_id, round_number)`, `UNIQUE(auction_id, category_id, round_number, sequence_order)` (deferrable / partial where `sequence_order IS NOT NULL`)
   - Indexes: `(auction_id, category_id, round_number, sequence_order)`

9. **`bids`**
   - `id` (UUID, PK)
   - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
   - `auction_player_id` (UUID, FK -> `auction_players.id` ON DELETE CASCADE)
   - `team_id` (UUID, FK -> `teams.id` ON DELETE CASCADE)
   - `captain_user_id` (UUID, FK -> `users.id` ON DELETE CASCADE)
   - `amount` (INT, NOT NULL)
   - `round_number` (INT, NOT NULL, DEFAULT 1)
   - `status` (ENUM: `ACCEPTED`, `REJECTED`, NOT NULL)
   - `rejection_reason` (VARCHAR(255), NULLABLE)
   - `idempotency_key` (VARCHAR(128), NOT NULL)
   - `auction_version` (BIGINT, NOT NULL)
   - `created_at` (TIMESTAMPTZ)
   - Indexes: `(auction_player_id, created_at)`, `(auction_id, team_id)`

10. **`player_allocations`**
    - `id` (UUID, PK)
    - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
    - `player_id` (UUID, FK -> `players.id` ON DELETE RESTRICT)
    - `auction_player_id` (UUID, FK -> `auction_players.id` ON DELETE RESTRICT)
    - `team_id` (UUID, FK -> `teams.id` ON DELETE RESTRICT)
    - `purchase_price` (INT, NOT NULL)
    - `round_number` (INT, NOT NULL, DEFAULT 1)
    - `is_active` (BOOLEAN, NOT NULL, DEFAULT TRUE)
    - `allocated_at` (TIMESTAMPTZ)
    - Constraints: Partial unique index `UNIQUE(auction_id, player_id) WHERE is_active = TRUE` (hard database guarantee that a player cannot belong to two teams simultaneously).

11. **`auction_events`**
    - `id` (BIGSERIAL / UUID, PK)
    - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE)
    - `auction_version` (BIGINT, NOT NULL)
    - `event_type` (VARCHAR(64), NOT NULL)
    - `payload_json` (JSONB, NOT NULL)
    - `actor_user_id` (UUID, FK -> `users.id`, NULLABLE)
    - `created_at` (TIMESTAMPTZ)
    - Indexes: `(auction_id, auction_version)`

12. **`audit_logs`**
    - `id` (UUID, PK)
    - `auction_id` (UUID, FK -> `auctions.id` ON DELETE CASCADE, NULLABLE)
    - `actor_user_id` (UUID, FK -> `users.id`, NULLABLE)
    - `action` (VARCHAR(80), NOT NULL)
    - `entity_type` (VARCHAR(64), NOT NULL)
    - `entity_id` (VARCHAR(64), NOT NULL)
    - `reason` (TEXT, NULLABLE)
    - `before_state` (JSONB, NULLABLE)
    - `after_state` (JSONB, NULLABLE)
    - `created_at` (TIMESTAMPTZ)

13. **`idempotency_records`**
    - `id` (UUID, PK)
    - `idempotency_key` (VARCHAR(128), NOT NULL)
    - `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE)
    - `endpoint` (VARCHAR(128), NOT NULL)
    - `request_hash` (VARCHAR(64), NOT NULL)
    - `response_status` (INT, NOT NULL)
    - `response_body` (JSONB, NOT NULL)
    - `created_at` (TIMESTAMPTZ)
    - Constraints: `UNIQUE(idempotency_key, user_id, endpoint)`

---

## 2. Auction State Machine

### Macro Auction States (`auctions.status`)
- `DRAFT` -> (admin starts auction) -> `LIVE`
- `LIVE` -> (admin pauses auction) -> `PAUSED`
- `PAUSED` -> (admin resumes auction) -> `LIVE`
- `LIVE` / `PAUSED` -> (admin completes auction after all desired rounds/players) -> `COMPLETED`

### Player Bidding States (`auctions.bidding_state` & `auction_players.status`)
- `IDLE`: No active player, or player activated (`auction_players.status = LIVE`) awaiting `start_bidding`.
- `ACTIVE`: Timer running (`bidding_deadline_at > now()`), valid bids accepted.
- `PAUSED`: Bidding timer suspended; `paused_remaining_ms` saved; bids rejected.
- `EXPIRED`: Deadline reached (`now() >= bidding_deadline_at`) or manually closed by admin; bids rejected; awaiting `SOLD` or `UNSOLD` finalization.
- `FINALIZED`: Player marked `SOLD` or `UNSOLD`; `auctions.current_auction_player_id` cleared back to `IDLE` for next player activation.

### Invariant Guards
- Cannot activate a new player while `current_auction_player_id` is not finalized (`UPCOMING` -> `LIVE` requires no other `LIVE`/`EXPIRED` player).
- Cannot finalize `SOLD` without a `current_highest_team_id` and `current_highest_bid`.
- Cannot finalize `UNSOLD` if bids exist unless via explicit admin override with audit log.
- Explicit Reopen / Override workflow: requires `ADMIN` role + mandatory `reason`, refunds team purse if previously `SOLD`, marks previous `player_allocations.is_active = FALSE`, resets `auction_players.status = LIVE` (or `EXPIRED`), increments `auctions.version`, writes `audit_logs`.

---

## 3. Randomized Category Sequencing Algorithm

1. When the admin previews or activates a category for round `R`:
   - Acquire `SELECT ... FOR UPDATE` on `auction_categories` row for `(auction_id, category_id, round_number)`.
   - If `sequence_locked == TRUE`, return the already persisted `auction_players` ordered by `sequence_order ASC`. Never re-shuffle.
   - If `sequence_generated_at IS NOT NULL` and admin simply previews again before starting, return persisted order (or allow admin explicit re-shuffle ONLY while `sequence_locked == FALSE` and no player in that category has been activated).
   - Otherwise, generate a cryptographically seeded permutation:
     - `seed = secrets.token_hex(16)`
     - `rng = random.Random(seed)`
     - Fetch eligible players in deterministic `player.id` order (`ORDER BY id`), shuffle in-place via Fisher-Yates (`rng.shuffle(players)`).
     - Assign `sequence_order = 1..N` in `auction_players` and persist `sequence_seed`, `sequence_generated_at = now()`, `status = 'PREVIEW'` in PostgreSQL.
2. When the admin activates/starts the category:
   - Lock `sequence_locked = TRUE`, set `status = 'ACTIVE'`, broadcast `CATEGORY_SEQUENCE_GENERATED` and `CATEGORY_ACTIVATED`.
3. Every browser refresh, reconnect, or server restart reads `auction_players ORDER BY sequence_order ASC`.

---

## 4. Atomic Bid-Processing Algorithm

1. Authenticate caller (`CAPTAIN` role) and resolve assigned `team_id` from `team_members`.
2. Check idempotency key (`idempotency_key`, `user_id`, `endpoint`) inside transaction or via `INSERT ... ON CONFLICT`:
   - If already recorded, return cached response immediately without re-executing bid logic.
3. Acquire row-level lock on `auctions` (`SELECT ... FOR UPDATE`), plus lock `auction_players` and `teams` (`SELECT ... FOR UPDATE`) in deterministic lock order (`auctions` -> `auction_players` -> `teams`) to prevent deadlocks.
4. Validate all 12 rules sequentially:
   1. `auction.status == 'LIVE'`
   2. `auction.bidding_state == 'ACTIVE'` and `current_auction_player_id` is set
   3. Caller is authenticated `CAPTAIN`
   4. `team_id` matches caller's assigned team
   5. Team exists in `auction_id`
   6. `auction.version == expected_version` (if client supplied `expected_version`; reject as stale with latest snapshot if mismatched)
   7. `now < auction.bidding_deadline_at` (authoritative DB/server UTC timestamp)
   8. Expected bid amount:
      - If `current_highest_team_id is None`: `next_bid = player.base_price` (first bid opens at player's base price; wait — let's double check! Prompt says: "Example: 100 -> 200 -> 300 -> 400 -> 500 -> 600. A bid must always increase the current highest bid by exactly 100 points." So if no team has bid yet, the first bid is `base_price` (100), and subsequent bids are `current_highest_bid + min_increment` (200, 300, ...). Let's make sure if `current_highest_bid` is `None`, required amount is `player.base_price`, else `current_highest_bid + auction.min_increment`.)
      - Validate `submitted_amount == required_amount` (and reject if client doesn't match).
   9. Team cannot outbid itself (`current_highest_team_id != team_id`).
   10. Team does not already own the player (check `player_allocations`).
   11. Squad capacity: `current_squad_count < team.max_squad_size`.
   12. Purse & Minimum Squad Reserve:
       - `max_spendable = team.remaining_purse`
       - If `auction.min_squad_reserve_enabled`:
         - `slots_remaining_after_this_buy = max(0, team.max_squad_size - (current_squad_count + 1))`
         - `reserve_required = slots_remaining_after_this_buy * auction.base_price`
         - `max_spendable = team.remaining_purse - reserve_required`
       - Require `required_amount <= max_spendable`.
5. If validation fails:
   - Optionally persist a `REJECTED` row in `bids` (with `rejection_reason`) and store `idempotency_records` (for deterministic retry behavior, or note: stale bid rejection returns HTTP 409 / WS `BID_REJECTED` with latest `auction` snapshot).
6. If validation succeeds:
   - Insert `ACCEPTED` row in `bids`.
   - Update `auctions`:
     - `current_highest_bid = required_amount`
     - `current_highest_team_id = team_id`
     - `version += 1`
     - Timer reset rule:
       - Prompt rule 3 & 5: "Every accepted bid resets the countdown to 15 seconds." and "A valid bid received within the final five seconds should reset the timer to the full 15 seconds."
       - Specifically: if `anti_sniping_enabled` and `remaining_sec <= anti_sniping_threshold_sec`, reset deadline to `now + anti_sniping_reset_sec`; and if standard reset on every bid is configured (`bidding_duration_sec`), reset deadline to `now + bidding_duration_sec` (default 15s, anti-sniping reset 15s).
   - Insert `BID_ACCEPTED` (and `TIMER_UPDATED`) into `auction_events`.
   - Store `idempotency_records` with HTTP 200 payload.
   - Commit transaction.
   - **Only after commit succeeds**: broadcast `BID_ACCEPTED` and `TIMER_UPDATED` over WebSocket.

---

## 5. Timer and Deadline Management

- **Authoritative Storage**: `auctions.bidding_deadline_at` (UTC `TIMESTAMPTZ`).
- **Pause/Resume**:
  - On `PAUSE`: compute `remaining_ms = max(0, int((bidding_deadline_at - now).total_seconds() * 1000))`, store in `paused_remaining_ms`, set `bidding_state = 'PAUSED'`, clear `bidding_deadline_at`.
  - On `RESUME`: set `bidding_deadline_at = now + timedelta(milliseconds=paused_remaining_ms)`, clear `paused_remaining_ms`, set `bidding_state = 'ACTIVE'`.
- **Background Expiry Sweeper**:
  - An async background loop in FastAPI runs every ~250ms checking for `bidding_state == 'ACTIVE' AND bidding_deadline_at <= now()`.
  - Uses `SELECT ... FOR UPDATE SKIP LOCKED` in PostgreSQL to transition `bidding_state -> 'EXPIRED'`, `auction_players.status -> 'EXPIRED'`, increment `version`, log `BIDDING_EXPIRED`, commit, and broadcast `BIDDING_EXPIRED`.
  - Also runs on server startup immediately to recover any timers that expired while the server/laptop was down.
- **Clock Skew Resilience**: Every broadcast includes `server_time` (ISO UTC), `bidding_deadline_at`, and `remaining_ms`. Frontend computes `clockOffset = server_time - Date.now()` and animates smooth 60fps/100ms countdown from `bidding_deadline_at - (Date.now() + clockOffset)`.

---

## 6. WebSocket Event Contract

Endpoint: `wss://<backend>/ws/auctions/{auction_id}?token=<jwt>` (spectators may connect without a captain/admin token or with spectator token; captains & admins authenticate via JWT).

### Envelope
```json
{
  "event_id": "uuid",
  "event_type": "BID_ACCEPTED",
  "auction_id": "uuid",
  "version": 42,
  "server_time": "2026-12-08T14:15:00.123456Z",
  "payload": {}
}
```

### Supported Event Types
- `STATE_SNAPSHOT` (sent immediately on connect/reconnect)
- `AUCTION_CREATED`
- `AUCTION_STARTED`
- `AUCTION_PAUSED`
- `AUCTION_RESUMED`
- `CATEGORY_ACTIVATED`
- `CATEGORY_SEQUENCE_GENERATED`
- `PLAYER_ACTIVATED`
- `BIDDING_STARTED`
- `BID_ACCEPTED`
- `BID_REJECTED`
- `TIMER_UPDATED`
- `BIDDING_EXPIRED`
- `PLAYER_SOLD`
- `PLAYER_UNSOLD`
- `TEAM_PURSE_UPDATED`
- `SQUAD_UPDATED`
- `AUCTION_COMPLETED`
- `PARTICIPANT_CONNECTED`
- `PARTICIPANT_DISCONNECTED`
- `SERVER_CONNECTION_LOST` (client-emitted / UI state on socket drop)
- `SERVER_CONNECTION_RESTORED` (client-emitted / UI state on reconnect + snapshot fetch)

### Client Reconciliation Rule
- Client tracks `lastVersion`. Any incoming event with `version <= lastVersion` (except targeted `BID_REJECTED` or `STATE_SNAPSHOT`) is discarded. If `version > lastVersion + 1`, client triggers a `GET /api/auctions/{id}/snapshot` fetch to resync seamlessly.

---

## 7. Deployment Architecture

```
[ Browser / Big Screen / Captains / Auctioneer ]
        | HTTPS (UI)              | HTTPS REST + WSS (/ws)
        v                         v
[ Vercel (Next.js) ]     [ Cloudflare Tunnel (cloudflared) ]
                                  |
                                  v  (localhost / docker network)
                         [ FastAPI Backend (:8000) ]
                                  |
                                  v  (127.0.0.1 / internal docker net ONLY)
                         [ PostgreSQL 16 (Local Volume) ]
```

- PostgreSQL is NEVER exposed to the public internet (bound to `127.0.0.1:5432` or internal Docker network).
- `cloudflared` exposes ONLY FastAPI (`http://backend:8000`) via an outbound encrypted tunnel (`https://api-auction.example.com` and `wss://api-auction.example.com`).
- CORS and WebSocket `Origin` header validation strictly allow only configured frontend origins.
- Operational scripts (`scripts/`) manage start, stop, health checks, tunnel checks, `pg_dump` backups, `pg_restore` recovery, and logs.
