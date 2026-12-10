from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# --- Auth & Users ---
class LoginRequest(BaseModel):
    username: str
    password: str


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)
    full_name: str = Field(min_length=1, max_length=128)
    email: Optional[str] = None
    role: str = Field(pattern="^(ADMIN|CAPTAIN|SPECTATOR)$")


class UserOut(BaseModel):
    id: str
    username: str
    email: Optional[str] = None
    full_name: str
    role: str
    is_active: bool
    assigned_team_id: Optional[str] = None
    assigned_team_name: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Auction Config ---
class AuctionCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    num_teams: int = Field(default=4, ge=2, le=16)
    initial_purse: int = Field(default=1000, ge=100)
    base_price: int = Field(default=100, ge=10)
    min_increment: int = Field(default=100, ge=10)
    max_squad_size: int = Field(default=7, ge=1, le=30)
    bidding_duration_sec: int = Field(default=15, ge=3, le=300)
    anti_sniping_enabled: bool = True
    anti_sniping_threshold_sec: int = Field(default=5, ge=1, le=60)
    anti_sniping_reset_sec: int = Field(default=15, ge=3, le=300)
    min_squad_reserve_enabled: bool = True
    randomize_categories: bool = False


class AuctionConfigUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    num_teams: Optional[int] = Field(default=None, ge=2, le=16)
    initial_purse: Optional[int] = Field(default=None, ge=100)
    base_price: Optional[int] = Field(default=None, ge=10)
    min_increment: Optional[int] = Field(default=None, ge=10)
    max_squad_size: Optional[int] = Field(default=None, ge=1, le=30)
    bidding_duration_sec: Optional[int] = Field(default=None, ge=3, le=300)
    anti_sniping_enabled: Optional[bool] = None
    anti_sniping_threshold_sec: Optional[int] = Field(default=None, ge=1, le=60)
    anti_sniping_reset_sec: Optional[int] = Field(default=None, ge=3, le=300)
    min_squad_reserve_enabled: Optional[bool] = None
    randomize_categories: Optional[bool] = None
    override_reason: Optional[str] = None


class AuctionOut(BaseModel):
    id: str
    name: str
    status: str
    num_teams: int
    initial_purse: int
    base_price: int
    min_increment: int
    max_squad_size: int
    bidding_duration_sec: int
    anti_sniping_enabled: bool
    anti_sniping_threshold_sec: int
    anti_sniping_reset_sec: int
    min_squad_reserve_enabled: bool
    randomize_categories: bool
    current_round: int
    current_category_id: Optional[str] = None
    current_auction_player_id: Optional[str] = None
    current_highest_bid: Optional[int] = None
    current_highest_team_id: Optional[str] = None
    bidding_state: str
    bidding_deadline_at: Optional[datetime] = None
    paused_remaining_ms: Optional[int] = None
    version: int
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


# --- Teams ---
class TeamCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    short_name: str = Field(min_length=2, max_length=16)
    color: str = "#3B82F6"
    logo_url: Optional[str] = None
    initial_purse: Optional[int] = Field(default=None, ge=0)
    max_squad_size: Optional[int] = Field(default=None, ge=1)


class TeamUpdateRequest(BaseModel):
    name: Optional[str] = None
    short_name: Optional[str] = None
    color: Optional[str] = None
    logo_url: Optional[str] = None
    initial_purse: Optional[int] = Field(default=None, ge=0)
    max_squad_size: Optional[int] = Field(default=None, ge=1)


class AssignCaptainRequest(BaseModel):
    user_id: str


class SquadPlayerSummary(BaseModel):
    player_id: str
    player_code: str
    full_name: str
    category_id: str
    category_name: str
    purchase_price: int
    round_number: int
    photo_url: Optional[str] = None
    batting_style: Optional[str] = None
    bowling_style: Optional[str] = None


class TeamStateOut(BaseModel):
    id: str
    auction_id: str
    name: str
    short_name: str
    color: str
    logo_url: Optional[str] = None
    captain_user_id: Optional[str] = None
    captain_name: Optional[str] = None
    initial_purse: int
    remaining_purse: int
    max_squad_size: int
    purchased_count: int
    available_slots: int
    reserve_required: int
    max_allowed_bid: int
    category_counts: Dict[str, int]
    squad: List[SquadPlayerSummary] = []


# --- Categories & Players ---
class CategoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    display_order: int = 1


class CategoryUpdateRequest(BaseModel):
    name: Optional[str] = None
    display_order: Optional[int] = None


class CategoryReorderRequest(BaseModel):
    category_ids: List[str]


class CategoryOut(BaseModel):
    id: str
    auction_id: str
    name: str
    display_order: int
    player_count: int = 0
    status: str = "PENDING"
    sequence_locked: bool = False
    sequence_generated_at: Optional[datetime] = None


class PlayerCreateRequest(BaseModel):
    category_id: str
    player_code: Optional[str] = None
    full_name: str = Field(min_length=1, max_length=128)
    photo_url: Optional[str] = None
    base_price: Optional[int] = Field(default=None, ge=10)
    batting_style: Optional[str] = None
    bowling_style: Optional[str] = None
    description: Optional[str] = None
    stats_json: Dict[str, Any] = {}


class PlayerUpdateRequest(BaseModel):
    category_id: Optional[str] = None
    full_name: Optional[str] = None
    photo_url: Optional[str] = None
    base_price: Optional[int] = Field(default=None, ge=10)
    batting_style: Optional[str] = None
    bowling_style: Optional[str] = None
    description: Optional[str] = None
    stats_json: Optional[Dict[str, Any]] = None


class AuctionPlayerOut(BaseModel):
    auction_player_id: str
    player_id: str
    player_code: str
    full_name: str
    category_id: str
    category_name: str
    photo_url: Optional[str] = None
    base_price: int
    batting_style: Optional[str] = None
    bowling_style: Optional[str] = None
    description: Optional[str] = None
    stats_json: Dict[str, Any] = {}
    round_number: int
    sequence_order: Optional[int] = None
    status: str
    sold_price: Optional[int] = None
    winning_team_id: Optional[str] = None
    winning_team_name: Optional[str] = None


# --- Live Bidding & Actions ---
class PlaceBidRequest(BaseModel):
    team_id: str
    amount: Optional[int] = None
    expected_version: Optional[int] = None
    idempotency_key: str = Field(min_length=4, max_length=128)


class BidOut(BaseModel):
    id: str
    auction_id: str
    auction_player_id: str
    player_name: Optional[str] = None
    team_id: str
    team_name: str
    team_short_name: str
    team_color: str
    captain_user_id: str
    amount: int
    round_number: int
    status: str
    rejection_reason: Optional[str] = None
    auction_version: int
    created_at: datetime


class AdminReasonRequest(BaseModel):
    reason: Optional[str] = None


class OverrideSoldRequest(BaseModel):
    team_id: str
    price: int = Field(ge=0)
    reason: str = Field(min_length=3)


class ReopenPlayerRequest(BaseModel):
    auction_player_id: str
    reason: str = Field(min_length=3)


class StartReauctionRequest(BaseModel):
    category_id: Optional[str] = None
    player_ids: Optional[List[str]] = None


class AuctionSnapshotOut(BaseModel):
    server_time: datetime
    auction: AuctionOut
    categories: List[CategoryOut]
    teams: List[TeamStateOut]
    current_player: Optional[AuctionPlayerOut] = None
    next_required_bid: Optional[int] = None
    current_category_sequence: List[AuctionPlayerOut] = []
    recent_bids: List[BidOut] = []
    all_players: List[AuctionPlayerOut] = []
    connected_participants: List[Dict[str, Any]] = []
