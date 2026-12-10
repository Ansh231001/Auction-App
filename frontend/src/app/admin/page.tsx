"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  BarChart3,
  Gavel,
  Layers,
  Plus,
  RotateCcw,
  Settings,
  ShieldAlert,
  Trash2,
  Users,
} from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Auction, AuctionSnapshot } from "@/lib/types";

export default function AdminDashboardPage() {
  const { user, loading } = useAuth();
  const [auctions, setAuctions] = useState<Auction[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [snapshot, setSnapshot] = useState<AuctionSnapshot | null>(null);
  const [newName, setNewName] = useState("");
  const [prefillSdcc, setPrefillSdcc] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [reopenTarget, setReopenTarget] = useState("");
  const [reopenReason, setReopenReason] = useState("");

  const loadAuctions = async (preferredId?: string) => {
    const list = await api.listAuctions();
    setAuctions(list);
    const targetId = preferredId ?? selectedId;
    if (targetId && list.some((a) => a.id === targetId)) {
      setSelectedId(targetId);
    } else if (list.length > 0) {
      setSelectedId(list[0].id);
    } else {
      setSelectedId("");
      setSnapshot(null);
    }
  };

  useEffect(() => {
    loadAuctions().catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedId) {
      setSnapshot(null);
      return;
    }
    api.getSnapshot(selectedId).then(setSnapshot).catch(() => {});
  }, [selectedId]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setErr(null);
    setMsg(null);
    try {
      const created = await api.createAuction({ name: newName.trim() });
      if (prefillSdcc) {
        const snap = await api.seedSdccRoster(created.id);
        setSnapshot(snap);
      }
      setNewName("");
      await loadAuctions(created.id);
      setMsg(
        prefillSdcc
          ? `Created auction "${created.name}" with 4 SDCC teams, 4 captains, and 28 players.`
          : `Created auction "${created.name}"`
      );
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Failed to create auction");
    }
  };

  const handleLoadSdcc = async () => {
    if (!selectedId) return;
    setErr(null);
    setMsg(null);
    try {
      const snap = await api.seedSdccRoster(selectedId);
      setSnapshot(snap);
      await loadAuctions(selectedId);
      setMsg("Loaded 4 SDCC teams (Kanav, Gorish, Avish, Chirag) and 28 players (GOAT + Players).");
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Failed to load SDCC roster");
    }
  };

  const handleDeleteAuction = async (auction: Auction) => {
    setErr(null);
    setMsg(null);
    setDeletingId(auction.id);
    try {
      await api.deleteAuction(auction.id);
      setConfirmDeleteId(null);
      await loadAuctions(selectedId === auction.id ? "" : selectedId);
      setMsg(`Deleted auction "${auction.name}"`);
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Failed to delete auction");
    } finally {
      setDeletingId(null);
    }
  };

  const handleReopen = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !reopenTarget || !reopenReason.trim()) return;
    try {
      const next = await api.reopenPlayer(selectedId, reopenTarget, reopenReason.trim());
      setSnapshot(next);
      setReopenReason("");
      setMsg("Player reopened and previous purse/allocation reverted cleanly.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to reopen player");
    }
  };

  if (!loading && user?.role !== "ADMIN") {
    return (
      <div className="min-h-screen bg-slate-950">
        <Navbar />
        <div className="mx-auto max-w-xl px-4 py-16 text-center">
          <ShieldAlert className="mx-auto h-12 w-12 text-amber-400" />
          <h1 className="mt-4 text-xl font-bold text-white">Auctioneer / Admin Access Required</h1>
          <p className="mt-2 text-sm text-slate-400">Sign in with an ADMIN account to access the control console.</p>
          <Link href="/login" className="mt-4 inline-block rounded-xl bg-amber-500 px-5 py-2.5 text-sm font-bold text-slate-950">
            Go to Sign In
          </Link>
        </div>
      </div>
    );
  }

  const finalizedPlayers =
    snapshot?.all_players.filter((p) => p.status === "SOLD" || p.status === "UNSOLD") || [];

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={selectedId} />
      <main className="mx-auto max-w-6xl space-y-6 px-4 pt-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-black text-white">Admin &amp; Auctioneer Dashboard</h1>
            <p className="text-sm text-slate-400">Configure rules, teams, players, sequences, and live overrides.</p>
          </div>

          <form onSubmit={handleCreate} className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={prefillSdcc}
                onChange={(e) => setPrefillSdcc(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-amber-500"
              />
              Pre-fill SDCC teams &amp; 28 players
            </label>
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="New auction title..."
              className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-black text-slate-950 hover:bg-amber-400"
            >
              <Plus className="h-4 w-4" />
              Create Auction
            </button>
          </form>
        </div>

        {msg && (
          <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/50 px-4 py-2.5 text-sm text-emerald-200">
            {msg}
          </div>
        )}

        {err && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-950/50 px-4 py-2.5 text-sm text-rose-200">
            {err}
          </div>
        )}

        {/* Existing Auctions List */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold uppercase tracking-wider text-white">
                Existing Auctions ({auctions.length})
              </h2>
              <p className="text-xs text-slate-400">
                Select an auction workspace to configure or delete old/test auctions.
              </p>
            </div>
            {selectedId && (
              <div className="flex flex-wrap items-center gap-2">
                {snapshot && snapshot.auction.status === "DRAFT" && snapshot.teams.length === 0 && (
                  <button
                    type="button"
                    onClick={handleLoadSdcc}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-bold text-emerald-300 hover:bg-emerald-500/25"
                  >
                    <Users className="h-3.5 w-3.5" />
                    Load SDCC Teams &amp; 28 Players
                  </button>
                )}
                <Link
                  href={`/auction/${selectedId}`}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-black text-slate-950 hover:bg-amber-400"
                >
                  <Gavel className="h-3.5 w-3.5" />
                  Open Live Control Room
                </Link>
              </div>
            )}
          </div>

          {auctions.length === 0 ? (
            <div className="mt-4 rounded-xl border border-dashed border-slate-800 bg-slate-950/60 p-6 text-center text-sm text-slate-400">
              No auctions exist yet. Create a new auction above to get started.
            </div>
          ) : (
            <div className="mt-4 space-y-2.5">
              {auctions.map((a) => {
                const isSelected = a.id === selectedId;
                const confirming = confirmDeleteId === a.id;
                const deleting = deletingId === a.id;
                return (
                  <div
                    key={a.id}
                    className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 transition ${
                      isSelected
                        ? "border-amber-500/50 bg-slate-950"
                        : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                    }`}
                  >
                    <div className="min-w-[220px]">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold text-white">{a.name}</span>
                        <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-[11px] font-bold text-amber-300">
                          {a.status}
                        </span>
                        {isSelected && (
                          <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold text-amber-300">
                            ACTIVE WORKSPACE
                          </span>
                        )}
                      </div>
                      <div className="mt-1 text-xs text-slate-400">
                        Purse: <strong className="text-slate-200">{a.initial_purse}</strong> • Base:{" "}
                        <strong className="text-slate-200">{a.base_price}</strong> • Squad:{" "}
                        <strong className="text-slate-200">{a.max_squad_size + 1}</strong> • Timer:{" "}
                        <strong className="text-slate-200">{a.bidding_duration_sec}s</strong>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {!isSelected && (
                        <button
                          type="button"
                          onClick={() => setSelectedId(a.id)}
                          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-slate-800"
                        >
                          Select
                        </button>
                      )}
                      <Link
                        href={`/auction/${a.id}`}
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-700"
                      >
                        <Gavel className="h-3 w-3 text-amber-400" />
                        Live Room
                      </Link>
                      {confirming ? (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={deleting}
                            onClick={() => handleDeleteAuction(a)}
                            className="rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-rose-500 disabled:opacity-50"
                          >
                            {deleting ? "Deleting..." : "Confirm Delete"}
                          </button>
                          <button
                            type="button"
                            disabled={deleting}
                            onClick={() => setConfirmDeleteId(null)}
                            className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(a.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-bold text-rose-300 hover:bg-rose-500/20"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          Delete
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Navigation Cards */}
        {selectedId && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Link
              href={`/admin/config?auctionId=${selectedId}`}
              className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-amber-500/50"
            >
              <Settings className="h-6 w-6 text-amber-400" />
              <h2 className="mt-3 font-bold text-white">Auction Configuration</h2>
              <p className="mt-1 text-xs text-slate-400">Purse, increments, squad cap, timer, anti-sniping &amp; reserve.</p>
            </Link>

            <Link
              href={`/admin/teams?auctionId=${selectedId}`}
              className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-sky-500/50"
            >
              <Users className="h-6 w-6 text-sky-400" />
              <h2 className="mt-3 font-bold text-white">Teams &amp; Captains</h2>
              <p className="mt-1 text-xs text-slate-400">
                {snapshot ? `${snapshot.teams.length} teams configured` : "Manage teams, logos, and captain logins."}
              </p>
            </Link>

            <Link
              href={`/admin/players?auctionId=${selectedId}`}
              className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-emerald-500/50"
            >
              <Layers className="h-6 w-6 text-emerald-400" />
              <h2 className="mt-3 font-bold text-white">Players &amp; Categories</h2>
              <p className="mt-1 text-xs text-slate-400">
                {snapshot ? `${snapshot.all_players.length} players • ${snapshot.categories.length} categories` : "CSV import, photos, and randomized sequence preview."}
              </p>
            </Link>

            <Link
              href={`/analytics/${selectedId}`}
              className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-purple-500/50"
            >
              <BarChart3 className="h-6 w-6 text-purple-400" />
              <h2 className="mt-3 font-bold text-white">Analytics &amp; Exports</h2>
              <p className="mt-1 text-xs text-slate-400">Live spend analytics, CSV &amp; PDF tournament reports.</p>
            </Link>
          </div>
        )}

        {/* Exceptional Correction / Reopen Workflow */}
        {snapshot && (
          <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <div className="flex items-center gap-2">
              <RotateCcw className="h-4 w-4 text-amber-400" />
              <h2 className="text-sm font-bold uppercase tracking-wider text-white">
                Authorized Correction Workflow (Reopen Finalized Player)
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Refunds team purse if previously SOLD, deactivates prior allocation, logs an audit entry, and places the player back on the block.
            </p>
            <form onSubmit={handleReopen} className="mt-4 flex flex-wrap gap-3">
              <select
                value={reopenTarget}
                onChange={(e) => setReopenTarget(e.target.value)}
                className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              >
                <option value="">Select SOLD/UNSOLD player...</option>
                {finalizedPlayers.map((p) => (
                  <option key={p.auction_player_id} value={p.auction_player_id}>
                    {p.full_name} ({p.status}{p.sold_price ? ` - ${p.sold_price} pts` : ""})
                  </option>
                ))}
              </select>
              <input
                value={reopenReason}
                onChange={(e) => setReopenReason(e.target.value)}
                placeholder="Mandatory audit reason..."
                className="min-w-[240px] flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <button
                type="submit"
                disabled={!reopenTarget || !reopenReason.trim()}
                className="rounded-xl bg-amber-500 px-4 py-2 text-xs font-black text-slate-950 hover:bg-amber-400 disabled:opacity-40"
              >
                Reopen Player
              </button>
            </form>
          </section>
        )}
      </main>
    </div>
  );
}
