"use client";

import React from "react";
import { Award, Shield, UserCheck } from "lucide-react";
import { resolveMediaUrl } from "@/lib/api";
import { Auction, AuctionPlayer, TeamState } from "@/lib/types";

export function PlayerSpotlight({
  player,
  auction,
  teams,
  nextRequiredBid,
  bigScreen = false,
}: {
  player: AuctionPlayer | null;
  auction: Auction;
  teams: TeamState[];
  nextRequiredBid: number | null;
  bigScreen?: boolean;
}) {
  const highestTeam = teams.find((t) => t.id === auction.current_highest_team_id) || null;

  if (!player) {
    return (
      <div className="flex min-h-[280px] flex-col items-center justify-center rounded-3xl border border-slate-800 bg-gradient-to-br from-slate-900 to-slate-950 p-8 text-center">
        <Shield className="h-12 w-12 text-slate-600" />
        <h2 className="mt-4 text-2xl font-bold text-slate-200">
          {auction.status === "COMPLETED"
            ? "Auction Completed"
            : auction.status === "DRAFT"
            ? "Waiting for Auctioneer to Start Auction"
            : "Awaiting Next Player"}
        </h2>
        <p className="mt-2 max-w-md text-sm text-slate-400">
          {auction.status === "LIVE"
            ? "The auctioneer will activate the next player from the current category sequence shortly."
            : "All teams, squads, and purses remain synchronized with the central server."}
        </p>
      </div>
    );
  }

  const photoUrl = resolveMediaUrl(player.photo_url);
  const initials = player.full_name
    .split(" ")
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <div className="relative overflow-hidden rounded-3xl border border-slate-700/70 bg-gradient-to-br from-slate-900 via-slate-900 to-slate-950 p-6 shadow-2xl">
      <div className="flex flex-col gap-6 md:flex-row md:items-center">
        {/* Player Photo / Avatar */}
        <div className="relative flex-shrink-0">
          {photoUrl ? (
            <img
              src={photoUrl}
              alt={player.full_name}
              className={`${
                bigScreen ? "h-44 w-44" : "h-32 w-32"
              } rounded-2xl border-2 border-slate-700 object-cover shadow-lg`}
            />
          ) : (
            <div
              className={`${
                bigScreen ? "h-44 w-44 text-5xl" : "h-32 w-32 text-3xl"
              } flex items-center justify-center rounded-2xl border-2 border-amber-500/40 bg-gradient-to-br from-slate-800 to-slate-900 font-black text-amber-400 shadow-lg`}
            >
              {initials}
            </div>
          )}
          <span className="absolute -bottom-2 left-1/2 -translate-x-1/2 rounded-full border border-slate-700 bg-slate-950 px-2.5 py-0.5 font-mono text-[11px] font-bold text-slate-300">
            {player.player_code}
          </span>
        </div>

        {/* Player Identity & Stats */}
        <div className="flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-amber-500/20 px-3 py-1 text-xs font-bold uppercase tracking-wider text-amber-300">
              {player.category_name}
            </span>
            {player.sequence_order && (
              <span className="rounded-full bg-slate-800 px-3 py-1 font-mono text-xs font-semibold text-slate-300">
                Lot #{player.sequence_order} • Round {player.round_number}
              </span>
            )}
            <span
              className={`rounded-full px-3 py-1 text-xs font-bold uppercase ${
                auction.bidding_state === "ACTIVE"
                  ? "bg-emerald-500/20 text-emerald-300"
                  : auction.bidding_state === "EXPIRED"
                  ? "bg-amber-500/20 text-amber-300"
                  : "bg-slate-800 text-slate-300"
              }`}
            >
              {auction.bidding_state}
            </span>
          </div>

          <h1
            className={`mt-2 font-black tracking-tight text-white ${
              bigScreen ? "text-4xl md:text-5xl" : "text-2xl md:text-3xl"
            }`}
          >
            {player.full_name}
          </h1>

          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-300">
            {player.batting_style && <span>Bat: {player.batting_style}</span>}
            {player.bowling_style && player.bowling_style !== "None" && (
              <span>Bowl: {player.bowling_style}</span>
            )}
          </div>

          {player.description && (
            <p className="mt-2 text-sm text-slate-400">{player.description}</p>
          )}

          {player.stats_json && Object.keys(player.stats_json).length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {Object.entries(player.stats_json).map(([k, v]) => (
                <div
                  key={k}
                  className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-1 text-xs"
                >
                  <span className="uppercase text-slate-400">{k.replace("_", " ")}: </span>
                  <span className="font-mono font-bold text-slate-100">{String(v)}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Highest Bid Card */}
        <div className="flex min-w-[230px] flex-col justify-between rounded-2xl border border-slate-700/80 bg-slate-950/90 p-5 text-right">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Base Price
            </div>
            <div className="font-mono text-lg font-bold text-slate-200">
              {player.base_price} pts
            </div>
            <div className="text-[11px] font-semibold text-slate-400">
              Increment: +{player.category_name.trim().toUpperCase() === "GOAT" ? 100 : auction.min_increment} pts
            </div>
          </div>

          <div className="my-3 border-t border-slate-800 pt-3">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              {highestTeam ? "Current Highest Bid" : "Opening Bid Required"}
            </div>
            <div
              key={`${auction.version}-${auction.current_highest_bid}`}
              className={`animate-pulse-bid font-mono font-black ${
                bigScreen ? "text-5xl" : "text-4xl"
              } ${highestTeam ? "text-amber-400" : "text-slate-300"}`}
            >
              {highestTeam ? auction.current_highest_bid : nextRequiredBid ?? player.base_price}
              <span className="ml-1 text-base font-bold text-slate-400">pts</span>
            </div>
          </div>

          {highestTeam ? (
            <div
              className="inline-flex items-center justify-end gap-2 rounded-xl px-3 py-1.5 text-sm font-bold text-white"
              style={{ backgroundColor: highestTeam.color }}
            >
              <Award className="h-4 w-4" />
              {highestTeam.name}
            </div>
          ) : (
            <div className="inline-flex items-center justify-end gap-1.5 text-xs font-semibold text-slate-400">
              <UserCheck className="h-4 w-4" />
              No bids placed yet
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
