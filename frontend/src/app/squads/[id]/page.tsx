"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Users, Wallet } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import { AuctionSnapshot } from "@/lib/types";

export default function SquadsOverviewPage() {
  const params = useParams<{ id: string }>();
  const auctionId = params.id;
  const [snapshot, setSnapshot] = useState<AuctionSnapshot | null>(null);

  useEffect(() => {
    api.getSnapshot(auctionId).then(setSnapshot).catch(() => {});
  }, [auctionId]);

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={auctionId} />
      <main className="mx-auto max-w-6xl space-y-6 px-4 pt-6">
        <h1 className="text-2xl font-black text-white">Team Squads Overview</h1>

        {!snapshot ? (
          <div className="text-sm text-slate-400">Loading squads...</div>
        ) : (
          <div className="grid gap-6 md:grid-cols-2">
            {snapshot.teams.map((team) => {
              const totalSpent = team.initial_purse - team.remaining_purse;
              const hasCaptain = Boolean(team.captain_name);
              const totalSquadCount = team.purchased_count + (hasCaptain ? 1 : 0);
              const totalSquadMax = team.max_squad_size + (hasCaptain ? 1 : 0);
              const byCat: Record<string, typeof team.squad> = {};
              for (const p of team.squad) {
                byCat[p.category_name] = byCat[p.category_name] || [];
                byCat[p.category_name].push(p);
              }

              return (
                <div
                  key={team.id}
                  className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5"
                  style={{ borderTopWidth: 4, borderTopColor: team.color }}
                >
                  <div className="flex items-start justify-between">
                    <div>
                      <h2 className="text-lg font-black text-white">{team.name}</h2>
                      <p className="text-xs text-slate-400">Captain: {team.captain_name || "Unassigned"}</p>
                    </div>
                    <div className="text-right text-xs">
                      <div className="inline-flex items-center gap-1 font-mono font-bold text-emerald-400">
                        <Wallet className="h-3.5 w-3.5" />
                        {team.remaining_purse} pts left
                      </div>
                      <div className="mt-0.5 text-slate-400">
                        Spent: <strong className="font-mono text-white">{totalSpent}</strong> •{" "}
                        <Users className="inline h-3 w-3" /> {totalSquadCount}/{totalSquadMax}
                      </div>
                    </div>
                  </div>

                  <div className="mt-4 space-y-3">
                    {team.captain_name && (
                      <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-bold text-amber-200">{team.captain_name}</span>
                          <span className="rounded bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-300">
                            Captain (Pre-assigned)
                          </span>
                        </div>
                      </div>
                    )}
                    {team.squad.length === 0 ? (
                      <div className="rounded-xl bg-slate-950/70 py-6 text-center text-xs text-slate-500">
                        No players purchased yet.
                      </div>
                    ) : (
                      Object.entries(byCat).map(([catName, players]) => (
                        <div key={catName} className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400">
                            {catName} ({players.length})
                          </div>
                          <div className="mt-2 space-y-1.5">
                            {players.map((p) => (
                              <div key={p.player_id} className="flex items-center justify-between text-xs">
                                <span className="font-medium text-slate-100">
                                  <span className="mr-2 font-mono text-slate-500">{p.player_code}</span>
                                  {p.full_name}
                                </span>
                                <span className="font-mono font-bold text-emerald-400">{p.purchase_price} pts</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>
    </div>
  );
}
