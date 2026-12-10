"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, Wifi, WifiOff } from "lucide-react";
import { ConnectionStatus } from "@/lib/ws";

export function ConnectionBanner({
  status,
  lastError,
  onRetry,
}: {
  status: ConnectionStatus;
  lastError: string | null;
  onRetry?: () => void;
}) {
  if (status === "CONNECTED" && !lastError) {
    return (
      <div className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
        <Wifi className="h-3.5 w-3.5" />
        Live Sync Connected
      </div>
    );
  }

  if (status === "RECOVERED" && !lastError) {
    return (
      <div className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/30 bg-sky-500/10 px-3 py-1 text-xs font-medium text-sky-300">
        <CheckCircle2 className="h-3.5 w-3.5" />
        Connection Restored &amp; Synced
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-950/70 px-4 py-2.5 text-sm text-rose-200 shadow-lg">
      <div className="flex items-center gap-2">
        {status === "DISCONNECTED" ? (
          <WifiOff className="h-4 w-4 text-rose-400" />
        ) : (
          <AlertTriangle className="h-4 w-4 text-amber-400" />
        )}
        <span className="font-semibold">
          {status === "DISCONNECTED"
            ? "SERVER CONNECTION LOST — Reconnecting automatically. Auction state is safely persisted on the server."
            : lastError || "Connecting to auction server..."}
        </span>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="rounded-lg bg-rose-500/20 px-3 py-1 text-xs font-semibold text-rose-100 hover:bg-rose-500/30"
        >
          Sync Snapshot
        </button>
      )}
    </div>
  );
}
