"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Download, FileSpreadsheet, FileText, Trophy } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { api, API_URL } from "@/lib/api";

const EXPORT_REPORTS = [
  { key: "squads", label: "Final Team Squads" },
  { key: "allocations", label: "Player Allocation Report" },
  { key: "expenditure", label: "Team Expenditure" },
  { key: "history", label: "Auction Bidding History" },
  { key: "unsold", label: "Unsold Players" },
];

export default function AnalyticsPage() {
  const params = useParams<{ id: string }>();
  const auctionId = params.id;
  const [data, setData] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    api.getAnalytics(auctionId).then(setData).catch(() => {});
  }, [auctionId]);

  const highestPlayer = data?.highest_priced_player as Record<string, unknown> | null;
  const cheapestPlayer = data?.cheapest_purchased_player as Record<string, unknown> | null;
  const highestTeam = data?.highest_spending_team as Record<string, unknown> | null;
  const catSpending = (data?.category_spending as Array<Record<string, unknown>>) || [];
  const teamBreakdown = (data?.team_breakdown as Array<Record<string, unknown>>) || [];

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={auctionId} />
      <main className="mx-auto max-w-6xl space-y-6 px-4 pt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-black text-white">Auction Analytics &amp; Final Results</h1>
            <p className="text-sm text-slate-400">
              {data ? `${String(data.auction_name)} • ${String(data.status)}` : "Loading analytics..."}
            </p>
          </div>
        </div>

        {data && (
          <>
            {/* Top KPI Grid */}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
                <div className="text-xs font-semibold uppercase text-slate-400">Players Sold / Unsold</div>
                <div className="mt-1 font-mono text-2xl font-black text-white">
                  {String(data.sold_count)} <span className="text-sm text-emerald-400">Sold</span> •{" "}
                  {String(data.unsold_count)} <span className="text-sm text-amber-400">Unsold</span>
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  Out of {String(data.total_players)} registered players
                </div>
              </div>

              <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
                <div className="text-xs font-semibold uppercase text-slate-400">Total Points Spent</div>
                <div className="mt-1 font-mono text-2xl font-black text-amber-400">
                  {String(data.total_points_spent)} pts
                </div>
                <div className="mt-1 text-xs text-slate-400">
                  Avg price: <strong className="font-mono text-white">{String(data.average_purchase_price)} pts</strong>
                </div>
              </div>

              <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
                <div className="text-xs font-semibold uppercase text-slate-400">Highest Priced Player</div>
                {highestPlayer ? (
                  <>
                    <div className="mt-1 flex items-center gap-1.5 text-lg font-black text-white">
                      <Trophy className="h-4 w-4 text-amber-400" />
                      {String(highestPlayer.full_name)}
                    </div>
                    <div className="mt-1 text-xs text-emerald-400">
                      {String(highestPlayer.purchase_price)} pts • {String(highestPlayer.team_name)}
                    </div>
                  </>
                ) : (
                  <div className="mt-2 text-xs text-slate-500">No sales yet</div>
                )}
              </div>

              <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
                <div className="text-xs font-semibold uppercase text-slate-400">Cheapest &amp; Top Spender</div>
                <div className="mt-1 text-xs text-slate-300">
                  Cheapest:{" "}
                  <strong className="text-white">
                    {cheapestPlayer
                      ? `${String(cheapestPlayer.full_name)} (${String(cheapestPlayer.purchase_price)} pts)`
                      : "N/A"}
                  </strong>
                </div>
                <div className="mt-1.5 text-xs text-slate-300">
                  Top Team:{" "}
                  <strong className="text-amber-300">
                    {highestTeam
                      ? `${String(highestTeam.team_name)} (${String(highestTeam.total_spent)} pts)`
                      : "N/A"}
                  </strong>
                </div>
              </div>
            </div>

            {/* Category-wise Spending */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">
                Category-Wise Spending
              </h2>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {catSpending.map((c) => (
                  <div key={String(c.category_id)} className="rounded-xl border border-slate-800 bg-slate-950/80 p-4">
                    <div className="font-bold text-white">{String(c.category_name)}</div>
                    <div className="mt-2 font-mono text-xl font-black text-amber-400">
                      {String(c.total_spent)} pts
                    </div>
                    <div className="mt-1 text-xs text-slate-400">
                      Sold: {String(c.sold_count)}/{String(c.total_players)} • Avg: {String(c.average_price)}
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {/* Team-wise Expenditure */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">
                Team Expenditure &amp; Composition
              </h2>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-2 pr-3">Team</th>
                      <th className="py-2 pr-3">Spent</th>
                      <th className="py-2 pr-3">Remaining</th>
                      <th className="py-2 pr-3">Squad</th>
                      <th className="py-2 pr-3">Avg Price</th>
                      <th className="py-2 pr-3">Category Breakdown</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {teamBreakdown.map((t) => (
                      <tr key={String(t.team_id)}>
                        <td className="py-2.5 pr-3 font-bold" style={{ color: String(t.color) }}>
                          {String(t.team_name)}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-amber-300">{String(t.total_spent)}</td>
                        <td className="py-2.5 pr-3 font-mono text-emerald-400">{String(t.remaining_purse)}</td>
                        <td className="py-2.5 pr-3 font-mono text-white">
                          {String(t.players_bought)}/{String(t.max_squad_size)}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-slate-300">{String(t.average_price)}</td>
                        <td className="py-2.5 pr-3 text-slate-300">
                          {Object.entries((t.category_composition as Record<string, number>) || {})
                            .map(([k, v]) => `${k}: ${v}`)
                            .join(" • ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* CSV & PDF Exports */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <div className="flex items-center gap-2">
                <Download className="h-4 w-4 text-amber-400" />
                <h2 className="text-sm font-bold uppercase tracking-wider text-white">
                  Official Tournament Exports (CSV &amp; PDF)
                </h2>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {EXPORT_REPORTS.map((r) => (
                  <div
                    key={r.key}
                    className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/80 px-4 py-3"
                  >
                    <span className="text-xs font-bold text-slate-200">{r.label}</span>
                    <div className="flex gap-2">
                      <a
                        href={`${API_URL}/api/auctions/${auctionId}/export/${r.key}.csv`}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1 text-[11px] font-bold text-emerald-300 hover:bg-emerald-500/30"
                      >
                        <FileSpreadsheet className="h-3 w-3" />
                        CSV
                      </a>
                      <a
                        href={`${API_URL}/api/auctions/${auctionId}/export/${r.key}.pdf`}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg bg-rose-500/20 px-2.5 py-1 text-[11px] font-bold text-rose-300 hover:bg-rose-500/30"
                      >
                        <FileText className="h-3 w-3" />
                        PDF
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </>
        )}
      </main>
    </div>
  );
}
