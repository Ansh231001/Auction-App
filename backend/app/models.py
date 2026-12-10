import enum
import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


JSONType = JSON().with_variant(JSONB(), "postgresql")


class UserRole(str, enum.Enum):
    ADMIN = "ADMIN"
    CAPTAIN = "CAPTAIN"
    SPECTATOR = "SPECTATOR"


class AuctionStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    LIVE = "LIVE"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"


class BiddingState(str, enum.Enum):
    IDLE = "IDLE"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    EXPIRED = "EXPIRED"
    FINALIZED = "FINALIZED"


class AuctionCategoryStatus(str, enum.Enum):
    PENDING = "PENDING"
    PREVIEW = "PREVIEW"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"


class AuctionPlayerStatus(str, enum.Enum):
    UPCOMING = "UPCOMING"
    LIVE = "LIVE"
    EXPIRED = "EXPIRED"
    SOLD = "SOLD"
    UNSOLD = "UNSOLD"


class BidStatus(str, enum.Enum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[UserRole] = mapped_column(SAEnum(UserRole, name="user_role"), nullable=False, default=UserRole.SPECTATOR)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    team_memberships: Mapped[list["TeamMember"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Auction(Base):
    __tablename__ = "auctions"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[AuctionStatus] = mapped_column(
        SAEnum(AuctionStatus, name="auction_status"), nullable=False, default=AuctionStatus.DRAFT
    )
    num_teams: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    initial_purse: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    base_price: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    min_increment: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    max_squad_size: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    bidding_duration_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    anti_sniping_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    anti_sniping_threshold_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    anti_sniping_reset_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    min_squad_reserve_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    randomize_categories: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    current_round: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    current_category_id: Mapped[Optional[str]] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("player_categories.id", ondelete="SET NULL", use_alter=True), nullable=True
    )
    current_auction_player_id: Mapped[Optional[str]] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auction_players.id", ondelete="SET NULL", use_alter=True), nullable=True
    )
    current_highest_bid: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    current_highest_team_id: Mapped[Optional[str]] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("teams.id", ondelete="SET NULL", use_alter=True), nullable=True
    )
    bidding_state: Mapped[BiddingState] = mapped_column(
        SAEnum(BiddingState, name="bidding_state"), nullable=False, default=BiddingState.IDLE
    )
    bidding_deadline_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_remaining_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)

    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    teams: Mapped[list["Team"]] = relationship(
        back_populates="auction", foreign_keys="Team.auction_id", cascade="all, delete-orphan"
    )
    categories: Mapped[list["PlayerCategory"]] = relationship(
        back_populates="auction", foreign_keys="PlayerCategory.auction_id", cascade="all, delete-orphan"
    )
    players: Mapped[list["Player"]] = relationship(
        back_populates="auction", foreign_keys="Player.auction_id", cascade="all, delete-orphan"
    )


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("auction_id", "name", name="uq_teams_auction_name"),
        UniqueConstraint("auction_id", "short_name", name="uq_teams_auction_short_name"),
        CheckConstraint("remaining_purse >= 0", name="ck_teams_remaining_purse_nonneg"),
        CheckConstraint("initial_purse >= 0", name="ck_teams_initial_purse_nonneg"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    short_name: Mapped[str] = mapped_column(String(16), nullable=False)
    color: Mapped[str] = mapped_column(String(24), nullable=False, default="#3B82F6")
    logo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    initial_purse: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    remaining_purse: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    max_squad_size: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    auction: Mapped["Auction"] = relationship(back_populates="teams", foreign_keys=[auction_id])
    members: Mapped[list["TeamMember"]] = relationship(back_populates="team", cascade="all, delete-orphan")


class TeamMember(Base):
    __tablename__ = "team_members"
    __table_args__ = (
        UniqueConstraint("team_id", "user_id", name="uq_team_members_team_user"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    team_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_in_team: Mapped[str] = mapped_column(String(32), nullable=False, default="CAPTAIN")
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    team: Mapped["Team"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship(back_populates="team_memberships")


class PlayerCategory(Base):
    __tablename__ = "player_categories"
    __table_args__ = (
        UniqueConstraint("auction_id", "name", name="uq_categories_auction_name"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    auction: Mapped["Auction"] = relationship(back_populates="categories", foreign_keys=[auction_id])
    players: Mapped[list["Player"]] = relationship(back_populates="category")


class Player(Base):
    __tablename__ = "players"
    __table_args__ = (
        UniqueConstraint("auction_id", "player_code", name="uq_players_auction_code"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("player_categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    player_code: Mapped[str] = mapped_column(String(32), nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    photo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    base_price: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    batting_style: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    bowling_style: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stats_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    auction: Mapped["Auction"] = relationship(back_populates="players", foreign_keys=[auction_id])
    category: Mapped["PlayerCategory"] = relationship(back_populates="players")


class AuctionCategory(Base):
    __tablename__ = "auction_categories"
    __table_args__ = (
        UniqueConstraint("auction_id", "category_id", "round_number", name="uq_auction_cat_round"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("player_categories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    activation_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[AuctionCategoryStatus] = mapped_column(
        SAEnum(AuctionCategoryStatus, name="auction_category_status"),
        nullable=False,
        default=AuctionCategoryStatus.PENDING,
    )
    sequence_seed: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    sequence_generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sequence_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AuctionPlayer(Base):
    __tablename__ = "auction_players"
    __table_args__ = (
        UniqueConstraint("auction_id", "player_id", "round_number", name="uq_auction_player_round"),
        Index("ix_auction_players_seq", "auction_id", "category_id", "round_number", "sequence_order"),
        Index(
            "uq_auction_players_seq_pos",
            "auction_id",
            "category_id",
            "round_number",
            "sequence_order",
            unique=True,
            sqlite_where=text("sequence_order IS NOT NULL"),
            postgresql_where=text("sequence_order IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    player_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("players.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("player_categories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sequence_order: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[AuctionPlayerStatus] = mapped_column(
        SAEnum(AuctionPlayerStatus, name="auction_player_status"),
        nullable=False,
        default=AuctionPlayerStatus.UPCOMING,
    )
    activated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sold_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    winning_team_id: Mapped[Optional[str]] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )

    player: Mapped["Player"] = relationship()


class Bid(Base):
    __tablename__ = "bids"
    __table_args__ = (
        Index("ix_bids_player_created", "auction_player_id", "created_at"),
        Index("ix_bids_auction_team", "auction_id", "team_id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    auction_player_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auction_players.id", ondelete="CASCADE"), nullable=False
    )
    team_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False
    )
    captain_user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    round_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[BidStatus] = mapped_column(SAEnum(BidStatus, name="bid_status"), nullable=False)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    auction_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PlayerAllocation(Base):
    __tablename__ = "player_allocations"
    __table_args__ = (
        Index(
            "uq_player_allocations_active_player",
            "auction_id",
            "player_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
            postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    player_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("players.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    auction_player_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auction_players.id", ondelete="RESTRICT"), nullable=False
    )
    team_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("teams.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    purchase_price: Mapped[int] = mapped_column(Integer, nullable=False)
    round_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allocated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuctionEvent(Base):
    __tablename__ = "auction_events"
    __table_args__ = (
        Index("ix_auction_events_auction_ver", "auction_id", "auction_version"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    auction_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    actor_user_id: Mapped[Optional[str]] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    auction_id: Mapped[Optional[str]] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("auctions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    actor_user_id: Mapped[Optional[str]] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    before_state: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONType, nullable=True)
    after_state: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("idempotency_key", "user_id", "endpoint", name="uq_idempotency_key_user_ep"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
