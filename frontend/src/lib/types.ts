export type UserRole = "ADMIN" | "CAPTAIN" | "SPECTATOR";

export interface User {
  id: string;
  username: string;
  email?: string | null;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  assigned_team_id?: string | null;
  assigned_team_name?: string | null;
}

export interface Auction {
  id: string;
  name: string;
  status: "DRAFT" | "LIVE" | "PAUSED" | "COMPLETED";
  num_teams: number;
  initial_purse: number;
  base_price: number;
  min_increment: number;
  max_squad_size: number;
  bidding_duration_sec: number;
  anti_sniping_enabled: boolean;
  anti_sniping_threshold_sec: number;
  anti_sniping_reset_sec: number;
  min_squad_reserve_enabled: boolean;
  randomize_categories: boolean;
  current_round: number;
  current_category_id: string | null;
  current_auction_player_id: string | null;
  current_highest_bid: number | null;
  current_highest_team_id: string | null;
  bidding_state: "IDLE" | "ACTIVE" | "PAUSED" | "EXPIRED" | "FINALIZED";
  bidding_deadline_at: string | null;
  paused_remaining_ms: number | null;
  version: number;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface Category {
  id: string;
  auction_id: string;
  name: string;
  display_order: number;
  player_count: number;
  status: string;
  sequence_locked: boolean;
  sequence_generated_at: string | null;
}

export interface SquadPlayerSummary {
  player_id: string;
  player_code: string;
  full_name: string;
  category_id: string;
  category_name: string;
  purchase_price: number;
  round_number: number;
  photo_url?: string | null;
  batting_style?: string | null;
  bowling_style?: string | null;
}

export interface TeamState {
  id: string;
  auction_id: string;
  name: string;
  short_name: string;
  color: string;
  logo_url?: string | null;
  captain_user_id?: string | null;
  captain_name?: string | null;
  initial_purse: number;
  remaining_purse: number;
  max_squad_size: number;
  purchased_count: number;
  available_slots: number;
  reserve_required: number;
  max_allowed_bid: number;
  category_counts: Record<string, number>;
  squad: SquadPlayerSummary[];
}

export interface AuctionPlayer {
  auction_player_id: string;
  player_id: string;
  player_code: string;
  full_name: string;
  category_id: string;
  category_name: string;
  photo_url?: string | null;
  base_price: number;
  batting_style?: string | null;
  bowling_style?: string | null;
  description?: string | null;
  stats_json: Record<string, string | number>;
  round_number: number;
  sequence_order: number | null;
  status: "UPCOMING" | "LIVE" | "EXPIRED" | "SOLD" | "UNSOLD";
  sold_price?: number | null;
  winning_team_id?: string | null;
  winning_team_name?: string | null;
}

export interface BidRecord {
  id: string;
  auction_id: string;
  auction_player_id: string;
  player_name?: string | null;
  team_id: string;
  team_name: string;
  team_short_name: string;
  team_color: string;
  captain_user_id: string;
  amount: number;
  round_number: number;
  status: "ACCEPTED" | "REJECTED";
  rejection_reason?: string | null;
  auction_version: number;
  created_at: string;
}

export interface AuctionSnapshot {
  server_time: string;
  auction: Auction;
  categories: Category[];
  teams: TeamState[];
  current_player: AuctionPlayer | null;
  next_required_bid: number | null;
  current_category_sequence: AuctionPlayer[];
  recent_bids: BidRecord[];
  all_players: AuctionPlayer[];
  connected_participants: Array<{
    connection_id: string;
    user_id: string | null;
    username: string;
    role: string;
    team_id: string | null;
    mode: string;
    connected_at: string;
  }>;
}

export interface WsEnvelope {
  event_id: string;
  event_type: string;
  auction_id: string;
  version: number;
  server_time: string;
  payload: Record<string, unknown>;
}
