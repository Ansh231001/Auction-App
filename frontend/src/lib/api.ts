import { Auction, AuctionPlayer, AuctionSnapshot, Category, TeamState, User } from "./types";

const USE_SAME_ORIGIN = process.env.NEXT_PUBLIC_SAME_ORIGIN === "true";

export const API_URL = USE_SAME_ORIGIN
  ? ""
  : process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

export function getWsUrl(): string {
  if (process.env.NEXT_PUBLIC_WS_URL) {
    return process.env.NEXT_PUBLIC_WS_URL.replace(/\/$/, "");
  }
  if (USE_SAME_ORIGIN && typeof window !== "undefined") {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${window.location.host}`;
  }
  return API_URL.replace(/^http/, "ws");
}

export const WS_URL =
  process.env.NEXT_PUBLIC_WS_URL?.replace(/\/$/, "") ||
  (USE_SAME_ORIGIN ? "" : API_URL.replace(/^http/, "ws"));

export function resolveMediaUrl(path?: string | null): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  const tabToken = sessionStorage.getItem("sdcc_token");
  if (tabToken) return tabToken;
  const sharedToken = localStorage.getItem("sdcc_token");
  if (sharedToken) {
    sessionStorage.setItem("sdcc_token", sharedToken);
  }
  return sharedToken;
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    sessionStorage.setItem("sdcc_token", token);
    localStorage.setItem("sdcc_token", token);
  } else {
    sessionStorage.removeItem("sdcc_token");
    localStorage.removeItem("sdcc_token");
  }
}

export class ApiError extends Error {
  status: number;
  errorCode?: string;
  snapshot?: AuctionSnapshot;

  constructor(message: string, status: number, errorCode?: string, snapshot?: AuctionSnapshot) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
    this.snapshot = snapshot;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new ApiError(
      data.detail || `Request failed (${res.status})`,
      res.status,
      data.error_code,
      data.snapshot
    );
  }
  return data as T;
}

export const api = {
  health: () => request<{ status: string; database: string; server_time: string }>("/api/health"),

  login: (username: string, password: string) =>
    request<{ access_token: string; token_type: string; user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),

  me: () => request<User>("/api/auth/me"),

  listUsers: (role?: string) =>
    request<User[]>(`/api/users${role ? `?role=${encodeURIComponent(role)}` : ""}`),

  createUser: (payload: {
    username: string;
    password: string;
    full_name: string;
    email?: string;
    role: string;
  }) =>
    request<User>("/api/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listAuctions: () => request<Auction[]>("/api/auctions"),

  createAuction: (payload: Partial<Auction> & { name: string }) =>
    request<Auction>("/api/auctions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteAuction: (auctionId: string) =>
    request<void>(`/api/auctions/${auctionId}`, { method: "DELETE" }),

  seedSdccRoster: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/seed-sdcc`, { method: "POST" }),

  updateAuctionConfig: (auctionId: string, payload: Record<string, unknown>) =>
    request<Auction>(`/api/auctions/${auctionId}/config`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getSnapshot: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/snapshot`),

  startAuction: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/start`, { method: "POST" }),

  pauseAuction: (auctionId: string, reason?: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/pause`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  resumeAuction: (auctionId: string, reason?: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/resume`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  completeAuction: (auctionId: string, reason?: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/complete`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  // Teams
  createTeam: (auctionId: string, payload: Record<string, unknown>) =>
    request<TeamState>(`/api/auctions/${auctionId}/teams`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateTeam: (auctionId: string, teamId: string, payload: Record<string, unknown>) =>
    request<TeamState>(`/api/auctions/${auctionId}/teams/${teamId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteTeam: (auctionId: string, teamId: string) =>
    request<void>(`/api/auctions/${auctionId}/teams/${teamId}`, { method: "DELETE" }),

  assignCaptain: (auctionId: string, teamId: string, userId: string) =>
    request<TeamState>(`/api/auctions/${auctionId}/teams/${teamId}/captain`, {
      method: "POST",
      body: JSON.stringify({ user_id: userId }),
    }),

  uploadTeamLogo: (auctionId: string, teamId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ logo_url: string }>(`/api/auctions/${auctionId}/teams/${teamId}/logo`, {
      method: "POST",
      body: fd,
    });
  },

  // Categories & Players
  createCategory: (auctionId: string, payload: { name: string; display_order: number }) =>
    request<Category>(`/api/auctions/${auctionId}/categories`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateCategory: (auctionId: string, categoryId: string, payload: Record<string, unknown>) =>
    request<Category>(`/api/auctions/${auctionId}/categories/${categoryId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteCategory: (auctionId: string, categoryId: string) =>
    request<void>(`/api/auctions/${auctionId}/categories/${categoryId}`, { method: "DELETE" }),

  reorderCategories: (auctionId: string, categoryIds: string[]) =>
    request<Category[]>(`/api/auctions/${auctionId}/categories/reorder`, {
      method: "POST",
      body: JSON.stringify({ category_ids: categoryIds }),
    }),

  createPlayer: (auctionId: string, payload: Record<string, unknown>) =>
    request<AuctionPlayer>(`/api/auctions/${auctionId}/players`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePlayer: (auctionId: string, playerId: string, payload: Record<string, unknown>) =>
    request<AuctionPlayer>(`/api/auctions/${auctionId}/players/${playerId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deletePlayer: (auctionId: string, playerId: string) =>
    request<void>(`/api/auctions/${auctionId}/players/${playerId}`, { method: "DELETE" }),

  uploadPlayerPhoto: (auctionId: string, playerId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ photo_url: string }>(`/api/auctions/${auctionId}/players/${playerId}/photo`, {
      method: "POST",
      body: fd,
    });
  },

  importPlayersCsv: (auctionId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ created_count: number; skipped: Array<{ row: number; reason: string }> }>(
      `/api/auctions/${auctionId}/players/import-csv`,
      { method: "POST", body: fd }
    );
  },

  // Live Auction Actions
  previewCategorySequence: (auctionId: string, categoryId: string, regenerate = false) =>
    request<AuctionPlayer[]>(
      `/api/auctions/${auctionId}/categories/${categoryId}/sequence?regenerate=${regenerate}`,
      { method: "POST" }
    ),

  activateCategory: (auctionId: string, categoryId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/categories/${categoryId}/activate`, {
      method: "POST",
    }),

  activatePlayer: (auctionId: string, auctionPlayerId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/players/${auctionPlayerId}/activate`, {
      method: "POST",
    }),

  activateNextPlayer: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/players/next`, { method: "POST" }),

  startBidding: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/bidding/start`, { method: "POST" }),

  pauseBidding: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/bidding/pause`, { method: "POST" }),

  resumeBidding: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/bidding/resume`, { method: "POST" }),

  closeBidding: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/bidding/close`, { method: "POST" }),

  placeBid: (auctionId: string, teamId: string, amount: number, expectedVersion: number, idempotencyKey?: string) =>
    request<{
      accepted: boolean;
      bid_id: string;
      amount: number;
      team_id: string;
      auction_version: number;
      snapshot: AuctionSnapshot;
    }>(`/api/auctions/${auctionId}/bids`, {
      method: "POST",
      body: JSON.stringify({
        team_id: teamId,
        amount,
        expected_version: expectedVersion,
        idempotency_key:
          idempotencyKey ||
          (typeof crypto !== "undefined" && crypto.randomUUID
            ? crypto.randomUUID()
            : `${Date.now()}-${Math.random()}`),
      }),
    }),

  finalizeSold: (auctionId: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/finalize/sold`, { method: "POST" }),

  finalizeUnsold: (auctionId: string, reason?: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/finalize/unsold`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  reopenPlayer: (auctionId: string, auctionPlayerId: string, reason: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/reopen`, {
      method: "POST",
      body: JSON.stringify({ auction_player_id: auctionPlayerId, reason }),
    }),

  overridePlayerSold: (
    auctionId: string,
    auctionPlayerId: string,
    teamId: string,
    price: number,
    reason: string
  ) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/players/${auctionPlayerId}/override`, {
      method: "POST",
      body: JSON.stringify({ team_id: teamId, price, reason }),
    }),

  startReauction: (auctionId: string, categoryId?: string) =>
    request<AuctionSnapshot>(`/api/auctions/${auctionId}/reauction`, {
      method: "POST",
      body: JSON.stringify({ category_id: categoryId || null }),
    }),

  // Reports
  getAnalytics: (auctionId: string) =>
    request<Record<string, unknown>>(`/api/auctions/${auctionId}/analytics`),

  getHistory: (auctionId: string) =>
    request<{ bids: Array<Record<string, unknown>>; events: Array<Record<string, unknown>> }>(
      `/api/auctions/${auctionId}/history`
    ),

  getAuditLogs: (auctionId: string) =>
    request<Array<Record<string, unknown>>>(`/api/auctions/${auctionId}/audit-logs`),
};
