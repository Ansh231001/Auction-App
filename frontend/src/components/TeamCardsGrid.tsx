"use client";

import React from "react";
import { Users, Wallet, Sparkles } from "lucide-react";
import { resolveMediaUrl } from "@/lib/api";
import { Auction, TeamState } from "@/lib/types";

export function TeamCardsGrid({
  teams,
  auction,
  myTeamId,
}: {
  teams: TeamState[];
  auction: Auction;
  myTeamId?: string | null;
}) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {teams.map((team) => {
        const isHighest = auction.current_highest_team_id === team.id;
        const isMyTeam = myTeamId === team.id;
        const hasCaptain = Boolean(team.captain_name);
        const totalSquadCount = team.purchased_count + (hasCaptain ? 1 : 0);
        const totalSquadMax = team.max_squad_size + (hasCaptain ? 1 : 0);
        const isFull = team.available_slots === 0;
        const lowPurse = team.remaining_purse <= auction.base_price * 2;
        const logoUrl = resolveMediaUrl(team.logo_url);

        return (
          <div
            key={team.id}
            className={`relative flex flex-col justify-between rounded-2xl border p-4 transition-all ${
              isHighest
                ? "bg-slate-900 shadow-lg ring-2"
                : "border-slate-800 bg-slate-900/75 hover:border-slate-700"
            }`}
            style={{
              borderColor: isHighest ? team.color : undefined,
              boxShadow: isHighest ? `0 0 24px ${team.color}33` : undefined,
              ["--tw-ring-color" as string]: isHighest ? team.color : undefined,
            }}
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  {logoUrl ? (
                    <img
                      src={logoUrl}
                      alt={team.short_name}
                      className="h-10 w-10 rounded-xl border border-slate-700 object-cover"
                    />
                  ) : (
                    <div
                      className="flex h-10 w-10 items-center justify-center rounded-xl text-sm font-black text-white shadow"
                      style={{ backgroundColor: team.color }}
                    >
                      {team.short_name}
                    </div>
                  )}
                  <div>
                    <div className="flex items-center gap-1.5">
                      <h3 className="font-bold text-white">{team.name}</h3>
                      {isMyTeam && (
                        <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-[10px] font-bold text-sky-300">
                          YOU
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-400">
                      Cap: {team.captain_name || "Unassigned"}
                    </p>
                  </div>
                </div>

                {isHighest && (
                  <span
                    className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-extrabold uppercase text-white"
                    style={{ backgroundColor: team.color }}
                  >
                    <Sparkles className="h-3 w-3" />
                    Leading
                  </span>
                )}
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2">
                <div className="rounded-xl bg-slate-950/80 p-2.5">
                  <div className="flex items-center gap-1 text-[11px] text-slate-400">
                    <Wallet className="h-3 w-3" />
                    Purse Left
                  </div>
                  <div
                    className={`mt-0.5 font-mono text-xl font-black ${
                      lowPurse ? "text-amber-400" : "text-emerald-400"
                    }`}
                  >
                    {team.remaining_purse}
                  </div>
                  {auction.min_squad_reserve_enabled && team.available_slots > 0 && (
                    <div className="text-[10px] text-slate-400">
                      Max bid: <span className="font-mono text-slate-200">{team.max_allowed_bid}</span>
                    </div>
                  )}
                </div>

                <div className="rounded-xl bg-slate-950/80 p-2.5">
                  <div className="flex items-center gap-1 text-[11px] text-slate-400">
                    <Users className="h-3 w-3" />
                    Squad
                  </div>
                  <div className="mt-0.5 font-mono text-xl font-black text-white">
                    {totalSquadCount}
                    <span className="text-sm font-normal text-slate-400">/{totalSquadMax}</span>
                  </div>
                  <div className="text-[10px] text-slate-400">
                    {isFull ? "Squad Full" : `${team.available_slots} auction slots open`}
                  </div>
                </div>
              </div>
            </div>

            {/* Category distribution pills */}
            <div className="mt-3 flex flex-wrap gap-1.5 border-t border-slate-800/80 pt-2.5">
              {Object.entries(team.category_counts).map(([cat, cnt]) => (
                <span
                  key={cat}
                  className="rounded-md bg-slate-800/80 px-2 py-0.5 text-[10px] font-medium text-slate-300"
                >
                  {cat.slice(0, 4)}: <strong className="text-white">{cnt}</strong>
                </span>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}
