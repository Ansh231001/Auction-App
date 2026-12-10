"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";

export default function HistoryPage() {
  const params = useParams<{ id: string }>();
  const auctionId = params.id;
  const [bids, setBids] = useState<Array<Record<string, unknown>>>([]);
  const [events, setEvents] = useState<Array<Record<string, unknown>>>([]);
  const [audits, setAudits] = useState<Array<Record<string, unknown>>>([]);
  const [tab, setTab] = useState<"bids" | "events" | "audits">("bids");

  useEffect(() => {
    api.getHistory(auctionId).then((h) => {
      setBids(h.bids);
      setEvents(h.events);
    });
    api.getAuditLogs(auctionId).then(setAudits).catch(() => {});
  }, [auctionId]);

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={auctionId} />
      <main className="mx-auto max-w-6xl space-y-5 px-4 pt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl font-black text-white">Immutable Auction History &amp; Audit Trail</h1>
          <div className="flex gap-2">
            {(["bids", "events", "audits"] as const).map((t) => (
              <button
                key={t}
                onClick={() => setTab(t)}
                className={`rounded-xl px-4 py-2 text-xs font-bold uppercase ${
                  tab === t ? "bg-amber-500 text-slate-950" : "bg-slate-900 text-slate-300"
                }`}
              >
                {t} ({t === "bids" ? bids.length : t === "events" ? events.length : audits.length})
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
          {tab === "bids" && (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 pr-3">Ver</th>
                  <th className="py-2 pr-3">Player</th>
                  <th className="py-2 pr-3">Team</th>
                  <th className="py-2 pr-3">Amount</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {bids.map((b) => (
                  <tr key={String(b.id)}>
                    <td className="py-2 pr-3 font-mono text-slate-400">
                      {new Date(String(b.created_at)).toLocaleTimeString()}
                    </td>
                    <td className="py-2 pr-3 font-mono text-slate-400">v{String(b.auction_version)}</td>
                    <td className="py-2 pr-3 font-semibold text-white">{String(b.player_name)}</td>
                    <td className="py-2 pr-3 font-semibold" style={{ color: String(b.team_color || "#fff") }}>
                      {String(b.team_name)}
                    </td>
                    <td className="py-2 pr-3 font-mono text-amber-300">{String(b.amount)}</td>
                    <td className="py-2 pr-3">
                      <span
                        className={`rounded px-2 py-0.5 text-[10px] font-bold ${
                          b.status === "ACCEPTED"
                            ? "bg-emerald-500/20 text-emerald-300"
                            : "bg-rose-500/20 text-rose-300"
                        }`}
                      >
                        {String(b.status)}
                      </span>
                    </td>
                    <td className="py-2 pr-3 text-slate-400">{String(b.rejection_reason || "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "events" && (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 pr-3">Version</th>
                  <th className="py-2 pr-3">Event Type</th>
                  <th className="py-2 pr-3">Payload</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {events.map((e) => (
                  <tr key={String(e.id)}>
                    <td className="py-2 pr-3 font-mono text-slate-400">
                      {new Date(String(e.created_at)).toLocaleTimeString()}
                    </td>
                    <td className="py-2 pr-3 font-mono text-amber-300">v{String(e.auction_version)}</td>
                    <td className="py-2 pr-3 font-bold text-white">{String(e.event_type)}</td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-400">
                      {JSON.stringify(e.payload)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "audits" && (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 pr-3">Actor</th>
                  <th className="py-2 pr-3">Action</th>
                  <th className="py-2 pr-3">Reason</th>
                  <th className="py-2 pr-3">After State</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {audits.map((a) => (
                  <tr key={String(a.id)}>
                    <td className="py-2 pr-3 font-mono text-slate-400">
                      {new Date(String(a.created_at)).toLocaleString()}
                    </td>
                    <td className="py-2 pr-3 font-semibold text-white">{String(a.actor_username)}</td>
                    <td className="py-2 pr-3 font-bold text-amber-300">{String(a.action)}</td>
                    <td className="py-2 pr-3 text-slate-300">{String(a.reason || "-")}</td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-400">
                      {JSON.stringify(a.after_state || {})}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </main>
    </div>
  );
}
