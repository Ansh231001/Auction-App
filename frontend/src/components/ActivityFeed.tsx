"use client";

import React from "react";
import { Activity, CheckCircle, XCircle } from "lucide-react";
import { BidRecord } from "@/lib/types";

export function ActivityFeed({ bids }: { bids: BidRecord[] }) {
  return (
    <div className="flex h-full flex-col rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-amber-400" />
          <h3 className="text-sm font-bold uppercase tracking-wider text-slate-200">
            Live Bidding Feed
          </h3>
        </div>
        <span className="font-mono text-xs text-slate-400">{bids.length} events</span>
      </div>

      <div className="max-h-[360px] flex-1 space-y-2 overflow-y-auto pr-1">
        {bids.length === 0 ? (
          <div className="py-10 text-center text-xs text-slate-500">
            No bids recorded yet. Bids will appear here in real time.
          </div>
        ) : (
          bids.map((b) => {
            const isAccepted = b.status === "ACCEPTED";
            const timeStr = new Date(b.created_at).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
              second: "2-digit",
            });

            return (
              <div
                key={b.id}
                className={`flex items-start justify-between gap-2 rounded-xl border px-3 py-2 text-xs ${
                  isAccepted
                    ? "border-slate-800 bg-slate-950/70"
                    : "border-rose-900/50 bg-rose-950/30"
                }`}
              >
                <div className="flex items-start gap-2">
                  {isAccepted ? (
                    <CheckCircle className="mt-0.5 h-3.5 w-3.5 flex-shrink-0 text-emerald-400" />
                  ) : (
                    <XCircle className="mt-0.5 h-3.5 w-3.5 flex-shrink-0 text-rose-400" />
                  )}
                  <div>
                    <div className="font-semibold text-slate-100">
                      <span style={{ color: b.team_color }}>{b.team_name}</span>{" "}
                      {isAccepted ? (
                        <>
                          bid <span className="font-mono text-amber-300">{b.amount} pts</span>
                        </>
                      ) : (
                        <span className="text-rose-300">bid rejected</span>
                      )}
                      {b.player_name ? (
                        <span className="text-slate-400"> • {b.player_name}</span>
                      ) : null}
                    </div>
                    {!isAccepted && b.rejection_reason && (
                      <div className="mt-0.5 text-[11px] text-rose-300/90">
                        {b.rejection_reason}
                      </div>
                    )}
                  </div>
                </div>
                <span className="flex-shrink-0 font-mono text-[10px] text-slate-500">
                  {timeStr}
                </span>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
