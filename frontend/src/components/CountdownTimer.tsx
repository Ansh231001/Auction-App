"use client";

import React, { useEffect, useRef, useState } from "react";
import { PauseCircle, Timer, AlertOctagon } from "lucide-react";
import { Auction } from "@/lib/types";
import { soundEngine } from "./AudioEffects";

export function CountdownTimer({
  auction,
  clockOffsetMs,
  large = false,
}: {
  auction: Auction;
  clockOffsetMs: number;
  large?: boolean;
}) {
  const [remainingMs, setRemainingMs] = useState<number>(auction.bidding_duration_sec * 1000);
  const lastBeepSecRef = useRef<number | null>(null);

  useEffect(() => {
    const update = () => {
      if (auction.bidding_state === "PAUSED") {
        setRemainingMs(auction.paused_remaining_ms ?? 0);
        return;
      }
      if (auction.bidding_state !== "ACTIVE" || !auction.bidding_deadline_at) {
        setRemainingMs(
          auction.bidding_state === "EXPIRED" ? 0 : auction.bidding_duration_sec * 1000
        );
        return;
      }
      const deadlineMs = Date.parse(auction.bidding_deadline_at);
      const serverNow = Date.now() + clockOffsetMs;
      const diff = Math.max(0, deadlineMs - serverNow);
      setRemainingMs(diff);

      const secCeil = Math.ceil(diff / 1000);
      if (secCeil > 0 && secCeil <= 5 && lastBeepSecRef.current !== secCeil) {
        lastBeepSecRef.current = secCeil;
        soundEngine.playTick();
      }
      if (secCeil > 5) {
        lastBeepSecRef.current = null;
      }
    };

    update();
    const id = setInterval(update, 80);
    return () => clearInterval(id);
  }, [
    auction.bidding_state,
    auction.bidding_deadline_at,
    auction.paused_remaining_ms,
    auction.bidding_duration_sec,
    clockOffsetMs,
  ]);

  const totalSec = Math.ceil(remainingMs / 1000);
  const pct = Math.min(
    100,
    Math.max(0, (remainingMs / (auction.bidding_duration_sec * 1000)) * 100)
  );
  const isDanger = auction.bidding_state === "ACTIVE" && totalSec <= auction.anti_sniping_threshold_sec;

  const badgeText =
    auction.bidding_state === "ACTIVE"
      ? isDanger
        ? "ANTI-SNIPE ZONE"
        : "BIDDING LIVE"
      : auction.bidding_state === "PAUSED"
      ? "TIMER PAUSED"
      : auction.bidding_state === "EXPIRED"
      ? "TIME EXPIRED"
      : "READY";

  return (
    <div
      className={`rounded-2xl border p-4 transition-colors ${
        isDanger
          ? "border-rose-500/70 bg-rose-950/50 shadow-[0_0_25px_rgba(244,63,94,0.25)]"
          : auction.bidding_state === "ACTIVE"
          ? "border-emerald-500/40 bg-slate-900/90"
          : auction.bidding_state === "EXPIRED"
          ? "border-amber-500/50 bg-amber-950/30"
          : "border-slate-700/80 bg-slate-900/80"
      }`}
    >
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          {auction.bidding_state === "PAUSED" ? (
            <PauseCircle className="h-5 w-5 text-amber-400" />
          ) : auction.bidding_state === "EXPIRED" ? (
            <AlertOctagon className="h-5 w-5 text-amber-400" />
          ) : (
            <Timer className={`h-5 w-5 ${isDanger ? "animate-pulse text-rose-400" : "text-emerald-400"}`} />
          )}
          <span
            className={`text-xs font-bold uppercase tracking-wider ${
              isDanger
                ? "text-rose-300"
                : auction.bidding_state === "ACTIVE"
                ? "text-emerald-300"
                : "text-amber-300"
            }`}
          >
            {badgeText}
          </span>
        </div>

        <div
          className={`font-mono font-black tabular-nums ${
            large ? "text-5xl md:text-6xl" : "text-3xl md:text-4xl"
          } ${
            isDanger
              ? "text-rose-400"
              : auction.bidding_state === "ACTIVE"
              ? "text-white"
              : "text-slate-300"
          }`}
        >
          {auction.bidding_state === "EXPIRED" ? "00s" : `${String(totalSec).padStart(2, "0")}s`}
        </div>
      </div>

      <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
        <div
          className={`h-full transition-all duration-100 ${
            isDanger
              ? "bg-gradient-to-r from-rose-600 to-amber-500"
              : auction.bidding_state === "ACTIVE"
              ? "bg-gradient-to-r from-emerald-500 to-cyan-400"
              : "bg-slate-600"
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}
