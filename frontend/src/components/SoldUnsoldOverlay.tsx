"use client";

import React from "react";

export interface OverlayState {
  type: "SOLD" | "UNSOLD";
  playerName: string;
  teamName?: string;
  price?: number;
  teamColor?: string;
}

export function SoldUnsoldOverlay({ overlay }: { overlay: OverlayState | null }) {
  if (!overlay) return null;

  return (
    <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 backdrop-blur-sm">
      <div
        className="animate-stamp-in flex flex-col items-center rounded-3xl border-4 px-12 py-8 text-center shadow-2xl"
        style={{
          borderColor: overlay.type === "SOLD" ? overlay.teamColor || "#10B981" : "#F59E0B",
          background:
            overlay.type === "SOLD"
              ? "linear-gradient(135deg, rgba(6,78,59,0.95), rgba(15,23,42,0.96))"
              : "linear-gradient(135deg, rgba(120,53,15,0.95), rgba(15,23,42,0.96))",
        }}
      >
        <div
          className={`text-6xl font-black tracking-widest md:text-7xl ${
            overlay.type === "SOLD" ? "text-emerald-400" : "text-amber-400"
          }`}
        >
          {overlay.type}
        </div>
        <div className="mt-3 text-2xl font-bold text-white md:text-3xl">{overlay.playerName}</div>
        {overlay.type === "SOLD" && (
          <div className="mt-2 flex items-center gap-3 text-lg font-semibold text-slate-200">
            <span>to</span>
            <span
              className="rounded-lg px-3 py-1 font-bold text-white"
              style={{ backgroundColor: overlay.teamColor || "#10B981" }}
            >
              {overlay.teamName}
            </span>
            <span className="font-mono text-2xl font-black text-amber-300">
              {overlay.price} pts
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
