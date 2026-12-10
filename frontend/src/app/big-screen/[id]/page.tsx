"use client";

import React, { useCallback, useRef, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Monitor } from "lucide-react";
import { ActivityFeed } from "@/components/ActivityFeed";
import { soundEngine } from "@/components/AudioEffects";
import { ConnectionBanner } from "@/components/ConnectionBanner";
import { CountdownTimer } from "@/components/CountdownTimer";
import { PlayerSpotlight } from "@/components/PlayerSpotlight";
import { OverlayState, SoldUnsoldOverlay } from "@/components/SoldUnsoldOverlay";
import { TeamCardsGrid } from "@/components/TeamCardsGrid";
import { AuctionSnapshot, WsEnvelope } from "@/lib/types";
import { useAuctionSync } from "@/lib/ws";

export default function BigScreenPage() {
  const params = useParams<{ id: string }>();
  const auctionId = params.id;
  const [overlay, setOverlay] = useState<OverlayState | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleWsEvent = useCallback((ev: WsEnvelope) => {
    if (ev.event_type === "BID_ACCEPTED") {
      soundEngine.playBid();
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
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => setOverlay(null), 4000);
    } else if (ev.event_type === "PLAYER_UNSOLD") {
      soundEngine.playUnsold();
      setOverlay({
        type: "UNSOLD",
        playerName: String(ev.payload?.player_name || "Player"),
      });
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => setOverlay(null), 3500);
    }
  }, []);

  const { snapshot, connectionStatus, clockOffsetMs, lastError, refreshSnapshot } = useAuctionSync({
    auctionId,
    mode: "BIG_SCREEN",
    onEvent: handleWsEvent,
  });

  if (!snapshot) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        Initializing Big-Screen Broadcast Display...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 p-6">
      <SoldUnsoldOverlay overlay={overlay} />

      <div className="mx-auto max-w-[1600px] space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-amber-500 text-slate-950">
              <Monitor className="h-6 w-6" />
            </div>
            <div>
              <h1 className="text-2xl font-black tracking-tight text-white md:text-3xl">
                {snapshot.auction.name}
              </h1>
              <div className="text-xs font-bold uppercase tracking-widest text-amber-400">
                Big-Screen Read-Only Broadcast • Round {snapshot.auction.current_round} •{" "}
                {snapshot.auction.status}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <ConnectionBanner
              status={connectionStatus}
              lastError={lastError}
              onRetry={refreshSnapshot}
            />
            <Link
              href={`/auction/${auctionId}`}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-xs font-semibold text-slate-300 hover:text-white"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Room
            </Link>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <PlayerSpotlight
              player={snapshot.current_player}
              auction={snapshot.auction}
              teams={snapshot.teams}
              nextRequiredBid={snapshot.next_required_bid}
              bigScreen
            />
          </div>
          <div className="space-y-4 lg:col-span-4">
            <CountdownTimer auction={snapshot.auction} clockOffsetMs={clockOffsetMs} large />
            <ActivityFeed bids={snapshot.recent_bids.slice(0, 12)} />
          </div>
        </div>

        <TeamCardsGrid teams={snapshot.teams} auction={snapshot.auction} />
      </div>
    </div>
  );
}
