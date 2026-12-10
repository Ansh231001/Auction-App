"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Save } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import { Auction } from "@/lib/types";

function AdminConfigInner() {
  const sp = useSearchParams();
  const [auctionId, setAuctionId] = useState(sp.get("auctionId") || "");
  const [auction, setAuction] = useState<Auction | null>(null);
  const [overrideReason, setOverrideReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const init = async () => {
      let id = auctionId;
      if (!id) {
        const list = await api.listAuctions();
        if (list[0]) {
          id = list[0].id;
          setAuctionId(id);
        }
      }
      if (id) {
        const snap = await api.getSnapshot(id);
        setAuction(snap.auction);
      }
    };
    init().catch(() => {});
  }, [auctionId]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!auction) return;
    setMsg(null);
    setErr(null);
    try {
      const updated = await api.updateAuctionConfig(auction.id, {
        name: auction.name,
        num_teams: Number(auction.num_teams),
        initial_purse: Number(auction.initial_purse),
        base_price: Number(auction.base_price),
        min_increment: Number(auction.min_increment),
        max_squad_size: Number(auction.max_squad_size),
        bidding_duration_sec: Number(auction.bidding_duration_sec),
        anti_sniping_enabled: auction.anti_sniping_enabled,
        anti_sniping_threshold_sec: Number(auction.anti_sniping_threshold_sec),
        anti_sniping_reset_sec: Number(auction.anti_sniping_reset_sec),
        min_squad_reserve_enabled: auction.min_squad_reserve_enabled,
        randomize_categories: auction.randomize_categories,
        ...(auction.status !== "DRAFT" && overrideReason ? { override_reason: overrideReason } : {}),
      });
      setAuction(updated);
      setOverrideReason("");
      setMsg("Configuration saved.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to save config");
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={auctionId} />
      <main className="mx-auto max-w-4xl px-4 pt-6">
        <h1 className="text-2xl font-black text-white">Auction Configuration</h1>
        <p className="mt-1 text-sm text-slate-400">
          Settings are locked once the auction starts unless an explicit override reason is recorded.
        </p>

        {msg && <div className="mt-4 rounded-xl border border-emerald-500/40 bg-emerald-950/60 p-3 text-sm text-emerald-200">{msg}</div>}
        {err && <div className="mt-4 rounded-xl border border-rose-500/40 bg-rose-950/60 p-3 text-sm text-rose-200">{err}</div>}

        {auction && (
          <form onSubmit={handleSave} className="mt-6 space-y-5 rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="text-xs font-semibold text-slate-300">
                Auction Name
                <input
                  value={auction.name}
                  onChange={(e) => setAuction({ ...auction, name: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Number of Teams
                <input
                  type="number"
                  value={auction.num_teams}
                  onChange={(e) => setAuction({ ...auction, num_teams: Number(e.target.value) })}
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Initial Purse (Points)
                <input
                  type="number"
                  value={auction.initial_purse}
                  onChange={(e) => setAuction({ ...auction, initial_purse: Number(e.target.value) })}
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Default Base Price
                <input
                  type="number"
                  value={auction.base_price}
                  onChange={(e) => setAuction({ ...auction, base_price: Number(e.target.value) })}
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Minimum Bid Increment
                <input
                  type="number"
                  value={auction.min_increment}
                  onChange={(e) => setAuction({ ...auction, min_increment: Number(e.target.value) })}
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Maximum Squad Size
                <input
                  type="number"
                  value={auction.max_squad_size}
                  onChange={(e) => setAuction({ ...auction, max_squad_size: Number(e.target.value) })}
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Bidding Timer Duration (sec)
                <input
                  type="number"
                  value={auction.bidding_duration_sec}
                  onChange={(e) => setAuction({ ...auction, bidding_duration_sec: Number(e.target.value) })}
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Anti-Sniping Threshold (sec)
                <input
                  type="number"
                  value={auction.anti_sniping_threshold_sec}
                  onChange={(e) =>
                    setAuction({ ...auction, anti_sniping_threshold_sec: Number(e.target.value) })
                  }
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
              <label className="text-xs font-semibold text-slate-300">
                Anti-Sniping Reset Duration (sec)
                <input
                  type="number"
                  value={auction.anti_sniping_reset_sec}
                  onChange={(e) =>
                    setAuction({ ...auction, anti_sniping_reset_sec: Number(e.target.value) })
                  }
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>
            </div>

            <div className="flex flex-wrap gap-6 border-t border-slate-800 pt-4 text-sm">
              <label className="flex items-center gap-2 text-slate-200">
                <input
                  type="checkbox"
                  checked={auction.anti_sniping_enabled}
                  onChange={(e) => setAuction({ ...auction, anti_sniping_enabled: e.target.checked })}
                />
                Anti-Sniping Enabled
              </label>
              <label className="flex items-center gap-2 text-slate-200">
                <input
                  type="checkbox"
                  checked={auction.min_squad_reserve_enabled}
                  onChange={(e) =>
                    setAuction({ ...auction, min_squad_reserve_enabled: e.target.checked })
                  }
                />
                Minimum Squad Reserve Mandatory
              </label>
              <label className="flex items-center gap-2 text-slate-200">
                <input
                  type="checkbox"
                  checked={auction.randomize_categories}
                  onChange={(e) => setAuction({ ...auction, randomize_categories: e.target.checked })}
                />
                Randomize Category Order
              </label>
            </div>

            {auction.status !== "DRAFT" && (
              <div>
                <label className="text-xs font-bold uppercase text-amber-400">
                  Admin Override Reason (Required because auction is {auction.status})
                </label>
                <input
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="Explain why config is modified mid-auction..."
                  className="mt-1 w-full rounded-xl border border-amber-500/40 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
            )}

            <button
              type="submit"
              className="inline-flex items-center gap-2 rounded-xl bg-amber-500 px-5 py-2.5 text-sm font-black text-slate-950 hover:bg-amber-400"
            >
              <Save className="h-4 w-4" />
              Save Configuration
            </button>
          </form>
        )}
      </main>
    </div>
  );
}

export default function AdminConfigPage() {
  return (
    <Suspense fallback={<div className="p-8 text-slate-400">Loading config...</div>}>
      <AdminConfigInner />
    </Suspense>
  );
}
