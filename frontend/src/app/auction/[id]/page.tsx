"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "next/navigation";
import {
  AlertCircle,
  Check,
  Gavel,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  SkipForward,
  Sparkles,
  StopCircle,
  Trophy,
  Users,
} from "lucide-react";
import { ActivityFeed } from "@/components/ActivityFeed";
import { soundEngine } from "@/components/AudioEffects";
import { ConnectionBanner } from "@/components/ConnectionBanner";
import { CountdownTimer } from "@/components/CountdownTimer";
import { Navbar } from "@/components/Navbar";
import { PlayerSpotlight } from "@/components/PlayerSpotlight";
import { OverlayState, SoldUnsoldOverlay } from "@/components/SoldUnsoldOverlay";
import { TeamCardsGrid } from "@/components/TeamCardsGrid";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AuctionSnapshot, WsEnvelope } from "@/lib/types";
import { useAuctionSync } from "@/lib/ws";

export default function LiveAuctionRoomPage() {
  const params = useParams<{ id: string }>();
  const auctionId = params.id;
  const { user, refreshUser } = useAuth();

  const [toast, setToast] = useState<{ type: "info" | "warn" | "error"; text: string } | null>(null);
  const [overlay, setOverlay] = useState<OverlayState | null>(null);
  const [bidSubmitting, setBidSubmitting] = useState(false);
  const [adminBusy, setAdminBusy] = useState(false);
  const [selectedCatId, setSelectedCatId] = useState<string>("");
  const [dbHealthy, setDbHealthy] = useState(true);
  const overlayTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((type: "info" | "warn" | "error", text: string) => {
    setToast({ type, text });
  }, []);

  const handleWsEvent = useCallback(
    (ev: WsEnvelope, prevSnap: AuctionSnapshot | null) => {
      if (ev.event_type === "BID_ACCEPTED") {
        soundEngine.playBid();
        const bidTeamId = ev.payload?.team_id as string | undefined;
        const bidTeamName = ev.payload?.team_name as string | undefined;
        const amount = ev.payload?.amount as number | undefined;
        if (
          user?.role === "CAPTAIN" &&
          user.assigned_team_id &&
          prevSnap?.auction.current_highest_team_id === user.assigned_team_id &&
          bidTeamId !== user.assigned_team_id
        ) {
          soundEngine.playOutbid();
          showToast("warn", `OUTBID! ${bidTeamName} placed ${amount} pts.`);
        }
      } else if (ev.event_type === "BID_REJECTED") {
        const detail = (ev.payload?.detail as string) || "Bid rejected";
        showToast("error", detail);
      } else if (ev.event_type === "PLAYER_SOLD") {
        soundEngine.playSold();
        const nextSnap = ev.payload?.snapshot as AuctionSnapshot | undefined;
        const team = nextSnap?.teams.find((t) => t.id === ev.payload?.team_id);
        setOverlay({
          type: "SOLD",
          playerName: String(ev.payload?.player_name || "Player"),
          teamName: String(ev.payload?.team_name || "Team"),
          price: Number(ev.payload?.sold_price || 0),
          teamColor: team?.color,
        });
        if (overlayTimerRef.current) clearTimeout(overlayTimerRef.current);
        overlayTimerRef.current = setTimeout(() => setOverlay(null), 3500);
      } else if (ev.event_type === "PLAYER_UNSOLD") {
        soundEngine.playUnsold();
        setOverlay({
          type: "UNSOLD",
          playerName: String(ev.payload?.player_name || "Player"),
        });
        if (overlayTimerRef.current) clearTimeout(overlayTimerRef.current);
        overlayTimerRef.current = setTimeout(() => setOverlay(null), 3000);
      }
    },
    [user, showToast]
  );

  const { snapshot, applySnapshot, refreshSnapshot, connectionStatus, clockOffsetMs, lastError } =
    useAuctionSync({
      auctionId,
      mode: "ROOM",
      onEvent: handleWsEvent,
    });

  useEffect(() => {
    const check = () => {
      api
        .health()
        .then((h) => setDbHealthy(h.database === "connected"))
        .catch(() => setDbHealthy(false));
    };
    check();
    const id = setInterval(check, 10000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (snapshot && !selectedCatId) {
      setSelectedCatId(snapshot.auction.current_category_id || snapshot.categories[0]?.id || "");
    }
  }, [snapshot, selectedCatId]);

  useEffect(() => {
    if (snapshot && user?.role === "CAPTAIN" && !user.assigned_team_id) {
      refreshUser().catch(() => {});
    }
  }, [snapshot, user?.role, user?.assigned_team_id, refreshUser]);

  const myTeam = useMemo(() => {
    if (!snapshot || !user) return null;
    return (
      snapshot.teams.find(
        (t) =>
          t.captain_user_id === user.id ||
          (user.assigned_team_id && t.id === user.assigned_team_id)
      ) || null
    );
  }, [snapshot, user]);

  // Captain Bid Eligibility Check (authoritative backend re-validates all of these)
  const bidEligibility = useMemo(() => {
    if (!snapshot || user?.role !== "CAPTAIN" || !myTeam) {
      return { eligible: false, reason: null as string | null };
    }
    const { auction, current_player, next_required_bid } = snapshot;
    if (!dbHealthy) return { eligible: false, reason: "Database unavailable — bidding disabled" };
    if (connectionStatus === "DISCONNECTED")
      return { eligible: false, reason: "Reconnecting to server — bidding temporarily paused" };
    if (auction.status !== "LIVE")
      return { eligible: false, reason: `Auction is ${auction.status}` };
    if (!current_player)
      return { eligible: false, reason: "No player is currently on the block" };
    if (auction.bidding_state !== "ACTIVE")
      return { eligible: false, reason: `Bidding is ${auction.bidding_state}` };
    if (auction.current_highest_team_id === myTeam.id)
      return { eligible: false, reason: "Your team is currently the highest bidder" };
    const isGoatCategory = current_player.category_name.trim().toUpperCase() === "GOAT";
    const teamGoatCount = Object.entries(myTeam.category_counts || {}).reduce(
      (sum, [k, v]) => (k.trim().toUpperCase() === "GOAT" ? sum + v : sum),
      0
    );
    if (isGoatCategory && teamGoatCount >= 1) {
      return {
        eligible: false,
        reason: "Your team already has a GOAT player and is abstained from bidding in the GOAT category",
      };
    }
    const totalSquadMax = myTeam.max_squad_size + (myTeam.captain_name ? 1 : 0);
    if (myTeam.available_slots <= 0)
      return { eligible: false, reason: `Squad capacity reached (${totalSquadMax}/${totalSquadMax} players)` };
    const reqBid = next_required_bid ?? current_player.base_price;
    if (reqBid > myTeam.remaining_purse)
      return { eligible: false, reason: `Insufficient purse (${myTeam.remaining_purse} pts remaining)` };
    if (reqBid > myTeam.max_allowed_bid)
      return {
        eligible: false,
        reason: `Minimum squad reserve active: must keep ${myTeam.reserve_required} pts for remaining slots (max bid ${myTeam.max_allowed_bid} pts)`,
      };
    return { eligible: true, reason: null };
  }, [snapshot, user, myTeam, dbHealthy, connectionStatus]);

  const handlePlaceBid = async () => {
    if (!snapshot || !myTeam || !bidEligibility.eligible || bidSubmitting) return;
    const reqAmount =
      snapshot.next_required_bid ?? snapshot.current_player?.base_price ?? snapshot.auction.base_price;
    setBidSubmitting(true);
    try {
      const res = await api.placeBid(
        auctionId,
        myTeam.id,
        reqAmount,
        snapshot.auction.version
      );
      if (res.snapshot) applySnapshot(res.snapshot);
      showToast("info", `Bid accepted: ${res.amount} pts`);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.snapshot) applySnapshot(err.snapshot);
        showToast("error", err.message);
      } else {
        showToast("error", "Bid failed to reach server");
      }
    } finally {
      setBidSubmitting(false);
    }
  };

  const runAdminAction = async (
    fn: () => Promise<AuctionSnapshot>,
    successMsg?: string | ((next: AuctionSnapshot) => string)
  ) => {
    setAdminBusy(true);
    try {
      const next = await fn();
      applySnapshot(next);
      if (successMsg) {
        const msgText = typeof successMsg === "function" ? successMsg(next) : successMsg;
        if (msgText) showToast("info", msgText);
      }
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Action failed");
    } finally {
      setAdminBusy(false);
    }
  };

  if (!snapshot) {
    return (
      <div className="min-h-screen bg-slate-950">
        <Navbar auctionId={auctionId} />
        <div className="mx-auto max-w-5xl px-4 py-16 text-center text-slate-400">
          Loading live auction room...
        </div>
      </div>
    );
  }

  const { auction, categories, teams, current_player, next_required_bid, current_category_sequence, recent_bids } =
    snapshot;
  const unsoldCount = snapshot.all_players.filter((p) => p.status === "UNSOLD").length;
  const lowPurseWarning =
    myTeam && myTeam.available_slots > 0 && myTeam.remaining_purse <= auction.base_price * 2;

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={auctionId} />
      <SoldUnsoldOverlay overlay={overlay} />

      <main className="mx-auto max-w-7xl space-y-5 px-4 pt-5">
        {/* Top Status Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-black text-white md:text-2xl">{auction.name}</h1>
              <span className="rounded-full bg-amber-500/20 px-3 py-0.5 text-xs font-bold text-amber-300">
                {auction.status} • Round {auction.current_round}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2.5 py-0.5 text-xs text-slate-300">
                <Users className="h-3 w-3 text-emerald-400" />
                {snapshot.connected_participants.length} online
              </span>
              {(!user || user.role === "SPECTATOR") && (
                <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-xs font-semibold text-sky-300">
                  Spectator Mode (Read-Only)
                </span>
              )}
            </div>
          </div>
          <ConnectionBanner
            status={connectionStatus}
            lastError={!dbHealthy ? "Database unavailable — write actions disabled" : lastError}
            onRetry={refreshSnapshot}
          />
        </div>

        {toast && (
          <div
            className={`flex items-center justify-between rounded-xl border px-4 py-2.5 text-sm font-medium ${
              toast.type === "error"
                ? "border-rose-500/40 bg-rose-950/60 text-rose-200"
                : toast.type === "warn"
                ? "border-amber-500/40 bg-amber-950/60 text-amber-200"
                : "border-emerald-500/40 bg-emerald-950/60 text-emerald-200"
            }`}
          >
            <span>{toast.text}</span>
            <button onClick={() => setToast(null)} className="text-xs opacity-70 hover:opacity-100">
              Dismiss
            </button>
          </div>
        )}

        {/* Spotlight + Timer + Bidding / Admin Controls */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="space-y-5 lg:col-span-8">
            <PlayerSpotlight
              player={current_player}
              auction={auction}
              teams={teams}
              nextRequiredBid={next_required_bid}
            />

            {/* Captain Bidding Deck */}
            {user?.role === "CAPTAIN" && !myTeam && (
              <div className="rounded-2xl border border-amber-500/40 bg-amber-950/40 p-4 text-xs text-amber-200">
                Captain session is syncing team assignment. Click{" "}
                <button
                  type="button"
                  onClick={() => {
                    refreshUser();
                    refreshSnapshot();
                  }}
                  className="font-bold underline hover:text-white"
                >
                  Refresh Session
                </button>{" "}
                or sign in again if your team bidding button does not appear.
              </div>
            )}

            {user?.role === "CAPTAIN" && myTeam && (
              <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-5 shadow-lg">
                <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                  <div>
                    <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                      Captain Bidding Console • {myTeam.name}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-3 text-sm text-slate-200">
                      <span>
                        Purse: <strong className="font-mono text-emerald-400">{myTeam.remaining_purse} pts</strong>
                      </span>
                      <span>
                        Squad:{" "}
                        <strong className="font-mono">
                          {myTeam.purchased_count + (myTeam.captain_name ? 1 : 0)}/
                          {myTeam.max_squad_size + (myTeam.captain_name ? 1 : 0)}
                        </strong>{" "}
                        <span className="text-xs text-slate-400">
                          ({myTeam.available_slots} auction slots open)
                        </span>
                      </span>
                      {auction.min_squad_reserve_enabled && (
                        <span>
                          Max Allowed Bid:{" "}
                          <strong className="font-mono text-amber-300">{myTeam.max_allowed_bid} pts</strong>
                        </span>
                      )}
                    </div>
                    {lowPurseWarning && (
                      <div className="mt-1.5 text-xs font-semibold text-amber-400">
                        Warning: Team purse is running low!
                      </div>
                    )}
                    {!bidEligibility.eligible && bidEligibility.reason && (
                      <div className="mt-2 inline-flex items-center gap-1.5 text-xs font-semibold text-rose-300">
                        <AlertCircle className="h-3.5 w-3.5" />
                        {bidEligibility.reason}
                      </div>
                    )}
                    {toast?.type === "error" && (
                      <div className="mt-2 inline-flex items-center gap-1.5 text-xs font-semibold text-rose-300">
                        <AlertCircle className="h-3.5 w-3.5" />
                        {toast.text}
                      </div>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={handlePlaceBid}
                    disabled={!bidEligibility.eligible || bidSubmitting}
                    className="flex min-w-[220px] touch-manipulation items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-amber-500 to-orange-500 px-8 py-4 text-lg font-black text-slate-950 shadow-xl transition hover:from-amber-400 hover:to-orange-400 active:scale-[0.98] disabled:cursor-not-allowed disabled:from-slate-800 disabled:to-slate-800 disabled:text-slate-500"
                  >
                    <Gavel className="h-5 w-5" />
                    {bidSubmitting
                      ? "PLACING BID..."
                      : `BID ${next_required_bid ?? current_player?.base_price ?? auction.base_price} PTS`}
                  </button>
                </div>
              </div>
            )}

            {/* Auctioneer Control Deck */}
            {user?.role === "ADMIN" && (
              <div className="rounded-2xl border border-amber-500/30 bg-slate-900/95 p-5 shadow-lg">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-black uppercase tracking-wider text-amber-400">
                    Auctioneer Authoritative Controls
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {auction.status === "DRAFT" && (
                      <button
                        disabled={adminBusy || !dbHealthy}
                        onClick={() => runAdminAction(() => api.startAuction(auctionId), "Auction started")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                      >
                        <Play className="h-3.5 w-3.5" />
                        Start Auction
                      </button>
                    )}
                    {auction.status === "LIVE" && (
                      <button
                        disabled={adminBusy}
                        onClick={() => runAdminAction(() => api.pauseAuction(auctionId, "Paused by auctioneer"), "Auction paused")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/20 px-3 py-1.5 text-xs font-bold text-amber-300 hover:bg-amber-500/30"
                      >
                        <Pause className="h-3.5 w-3.5" />
                        Pause Auction
                      </button>
                    )}
                    {auction.status === "PAUSED" && (
                      <button
                        disabled={adminBusy}
                        onClick={() => runAdminAction(() => api.resumeAuction(auctionId, "Resumed by auctioneer"), "Auction resumed")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-400"
                      >
                        <Play className="h-3.5 w-3.5" />
                        Resume Auction
                      </button>
                    )}
                    {(auction.status === "LIVE" || auction.status === "PAUSED") && !current_player && (
                      <button
                        disabled={adminBusy}
                        onClick={() => runAdminAction(() => api.completeAuction(auctionId, "Completed"), "Auction completed")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-bold text-slate-200 hover:bg-slate-700"
                      >
                        <Trophy className="h-3.5 w-3.5 text-amber-400" />
                        Complete Auction
                      </button>
                    )}
                  </div>
                </div>

                {/* Category & Player Sequence Controls */}
                {auction.status === "LIVE" && (
                  <div className="mt-4 grid gap-3 border-t border-slate-800 pt-4 md:grid-cols-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        value={selectedCatId}
                        onChange={(e) => setSelectedCatId(e.target.value)}
                        className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-semibold text-white"
                      >
                        {categories.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name} ({c.status})
                          </option>
                        ))}
                      </select>
                      <button
                        disabled={adminBusy || !selectedCatId || !!current_player}
                        onClick={() =>
                          runAdminAction(
                            () => api.activateCategory(auctionId, selectedCatId),
                            "Category activated & randomized sequence locked"
                          )
                        }
                        className="inline-flex items-center gap-1 rounded-lg bg-sky-500 px-3 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400 disabled:opacity-40"
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        Activate Category
                      </button>
                      <button
                        disabled={adminBusy || !!current_player || !auction.current_category_id}
                        onClick={() =>
                          runAdminAction(
                            () => api.activateNextPlayer(auctionId),
                            (next) =>
                              next.current_player
                                ? "Next player activated"
                                : "4th GOAT auto-assigned to the remaining team for 3000 pts"
                          )
                        }
                        className="inline-flex items-center gap-1 rounded-lg bg-indigo-500 px-3 py-2 text-xs font-bold text-white hover:bg-indigo-400 disabled:opacity-40"
                      >
                        <SkipForward className="h-3.5 w-3.5" />
                        Next Player
                      </button>
                    </div>

                    {/* Bidding & Finalization Controls */}
                    <div className="flex flex-wrap items-center justify-end gap-2">
                      {current_player && auction.bidding_state === "IDLE" && (
                        <button
                          disabled={adminBusy}
                          onClick={() => runAdminAction(() => api.startBidding(auctionId), "Bidding started")}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-black text-slate-950 hover:bg-emerald-400"
                        >
                          <Play className="h-3.5 w-3.5" />
                          Start Bidding Timer
                        </button>
                      )}
                      {current_player && auction.bidding_state === "ACTIVE" && (
                        <>
                          <button
                            disabled={adminBusy}
                            onClick={() => runAdminAction(() => api.pauseBidding(auctionId))}
                            className="inline-flex items-center gap-1 rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-bold text-amber-300"
                          >
                            <Pause className="h-3.5 w-3.5" />
                            Pause Timer
                          </button>
                          <button
                            disabled={adminBusy}
                            onClick={() => runAdminAction(() => api.closeBidding(auctionId))}
                            className="inline-flex items-center gap-1 rounded-lg bg-rose-500/20 px-3 py-2 text-xs font-bold text-rose-300"
                          >
                            <StopCircle className="h-3.5 w-3.5" />
                            Close Bidding
                          </button>
                        </>
                      )}
                      {current_player && auction.bidding_state === "PAUSED" && (
                        <button
                          disabled={adminBusy}
                          onClick={() => runAdminAction(() => api.resumeBidding(auctionId))}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-2 text-xs font-bold text-slate-950"
                        >
                          <Play className="h-3.5 w-3.5" />
                          Resume Timer
                        </button>
                      )}
                      {current_player && auction.current_highest_team_id && (
                        <button
                          disabled={adminBusy}
                          onClick={() =>
                            runAdminAction(() => api.finalizeSold(auctionId), "Player finalized SOLD")
                          }
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-black text-white hover:bg-emerald-500"
                        >
                          <Check className="h-3.5 w-3.5" />
                          Finalize SOLD
                        </button>
                      )}
                      {current_player && !auction.current_highest_team_id && (
                        <button
                          disabled={adminBusy}
                          onClick={() =>
                            runAdminAction(() => api.finalizeUnsold(auctionId), "Player marked UNSOLD")
                          }
                          className="inline-flex items-center gap-1 rounded-lg bg-amber-600 px-4 py-2 text-xs font-black text-white hover:bg-amber-500"
                        >
                          Mark UNSOLD
                        </button>
                      )}
                      {!current_player && unsoldCount > 0 && (
                        <button
                          disabled={adminBusy}
                          onClick={() =>
                            runAdminAction(
                              () => api.startReauction(auctionId),
                              "Re-auction round started for UNSOLD players"
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-lg bg-purple-600 px-3 py-2 text-xs font-bold text-white hover:bg-purple-500"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Re-Auction Unsold ({unsoldCount})
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Right Column: Timer + Feed */}
          <div className="space-y-4 lg:col-span-4">
            <CountdownTimer auction={auction} clockOffsetMs={clockOffsetMs} />
            <ActivityFeed bids={recent_bids} />
          </div>
        </div>

        {/* 4 Team Cards */}
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">
              Franchise Purses &amp; Squads
            </h2>
            <button
              onClick={refreshSnapshot}
              className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-white"
            >
              <RefreshCw className="h-3 w-3" />
              Refresh Snapshot
            </button>
          </div>
          <TeamCardsGrid teams={teams} auction={auction} myTeamId={user?.assigned_team_id} />
        </section>

        {/* Active Category Sequence Queue */}
        {current_category_sequence.length > 0 && (
          <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
              Active Category Sequence (Locked Server Order)
            </h3>
            <div className="mt-3 flex flex-wrap gap-2">
              {current_category_sequence.map((p) => (
                <div
                  key={p.auction_player_id}
                  className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
                    p.status === "LIVE" || p.status === "EXPIRED"
                      ? "border-amber-500 bg-amber-500/15 text-amber-200"
                      : p.status === "SOLD"
                      ? "border-emerald-700/60 bg-emerald-950/40 text-emerald-300"
                      : p.status === "UNSOLD"
                      ? "border-slate-700 bg-slate-950 text-slate-500"
                      : "border-slate-800 bg-slate-950/80 text-slate-200"
                  }`}
                >
                  <span className="font-mono font-bold text-slate-400">#{p.sequence_order ?? "-"}</span>
                  <span className="font-semibold">{p.full_name}</span>
                  <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold">
                    {p.status}
                  </span>
                </div>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
