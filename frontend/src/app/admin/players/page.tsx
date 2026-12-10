"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Eye, Plus, Shuffle, Trash2, Upload } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { api, resolveMediaUrl } from "@/lib/api";
import { AuctionPlayer, Category } from "@/lib/types";

function AdminPlayersInner() {
  const sp = useSearchParams();
  const [auctionId, setAuctionId] = useState(sp.get("auctionId") || "");
  const [categories, setCategories] = useState<Category[]>([]);
  const [players, setPlayers] = useState<AuctionPlayer[]>([]);
  const [auctionStatus, setAuctionStatus] = useState("DRAFT");
  const [selectedCatFilter, setSelectedCatFilter] = useState<string>("ALL");
  const [previewSeq, setPreviewSeq] = useState<AuctionPlayer[] | null>(null);
  const [previewCatName, setPreviewCatName] = useState("");
  const [previewLocked, setPreviewLocked] = useState(false);

  const [newCatName, setNewCatName] = useState("");
  const [fullName, setFullName] = useState("");
  const [catId, setCatId] = useState("");
  const [basePrice, setBasePrice] = useState(100);
  const [batStyle, setBatStyle] = useState("Right-hand Bat");
  const [bowlStyle, setBowlStyle] = useState("None");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async (id: string) => {
    const snap = await api.getSnapshot(id);
    setCategories(snap.categories);
    setPlayers(snap.all_players);
    setAuctionStatus(snap.auction.status);
    if (!catId && snap.categories[0]) setCatId(snap.categories[0].id);
  };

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
      if (id) await load(id);
    };
    init().catch(() => {});
  }, [auctionId]);

  const handleAddCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api.createCategory(auctionId, {
        name: newCatName,
        display_order: categories.length + 1,
      });
      setNewCatName("");
      await load(auctionId);
      setMsg("Category added.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to add category");
    }
  };

  const handleAddPlayer = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api.createPlayer(auctionId, {
        category_id: catId,
        full_name: fullName,
        base_price: Number(basePrice),
        batting_style: batStyle,
        bowling_style: bowlStyle,
      });
      setFullName("");
      await load(auctionId);
      setMsg("Player added.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to add player");
    }
  };

  const handleCsvUpload = async (file: File) => {
    setErr(null);
    try {
      const res = await api.importPlayersCsv(auctionId, file);
      await load(auctionId);
      setMsg(`Imported ${res.created_count} players from CSV.`);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "CSV import failed");
    }
  };

  const handlePreviewSequence = async (c: Category, regenerate = false) => {
    setErr(null);
    try {
      const seq = await api.previewCategorySequence(auctionId, c.id, regenerate);
      setPreviewSeq(seq);
      setPreviewCatName(c.name);
      setPreviewLocked(c.sequence_locked);
      await load(auctionId);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to preview sequence");
    }
  };

  const filteredPlayers =
    selectedCatFilter === "ALL" ? players : players.filter((p) => p.category_id === selectedCatFilter);

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={auctionId} />
      <main className="mx-auto max-w-6xl space-y-6 px-4 pt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl font-black text-white">Player &amp; Category Management</h1>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 text-xs font-bold text-emerald-300 hover:bg-emerald-500/20">
            <Upload className="h-4 w-4" />
            Import Players CSV
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) handleCsvUpload(f);
              }}
            />
          </label>
        </div>

        {msg && <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/60 p-3 text-sm text-emerald-200">{msg}</div>}
        {err && <div className="rounded-xl border border-rose-500/40 bg-rose-950/60 p-3 text-sm text-rose-200">{err}</div>}

        {/* Categories & Randomized Sequence Preview */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-bold uppercase text-slate-300">
              Categories &amp; Backend Randomized Sequence Preview
            </h2>
            <form onSubmit={handleAddCategory} className="flex gap-2">
              <input
                value={newCatName}
                onChange={(e) => setNewCatName(e.target.value)}
                placeholder="New category..."
                className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
              />
              <button
                type="submit"
                disabled={auctionStatus !== "DRAFT"}
                className="rounded-xl bg-slate-800 px-3 py-1.5 text-xs font-bold text-white disabled:opacity-40"
              >
                Add Category
              </button>
            </form>
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {categories.map((c) => (
              <div key={c.id} className="rounded-xl border border-slate-800 bg-slate-950/80 p-3.5">
                <div className="flex items-center justify-between">
                  <div className="font-bold text-white">{c.name}</div>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] font-bold text-amber-300">
                    {c.player_count} players
                  </span>
                </div>
                <div className="mt-1 text-[11px] text-slate-400">
                  Status: {c.status} {c.sequence_locked ? "• LOCKED" : ""}
                </div>
                <div className="mt-3 flex gap-2">
                  <button
                    onClick={() => handlePreviewSequence(c, false)}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-slate-800 px-2 py-1.5 text-[11px] font-semibold text-white hover:bg-slate-700"
                  >
                    <Eye className="h-3 w-3" />
                    Preview Order
                  </button>
                  {!c.sequence_locked && (
                    <button
                      onClick={() => handlePreviewSequence(c, true)}
                      title="Re-shuffle before category starts"
                      className="inline-flex items-center justify-center rounded-lg bg-amber-500/20 px-2 py-1.5 text-[11px] font-semibold text-amber-300 hover:bg-amber-500/30"
                    >
                      <Shuffle className="h-3 w-3" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          {previewSeq && (
            <div className="mt-4 rounded-xl border border-amber-500/30 bg-slate-950 p-4">
              <div className="flex items-center justify-between">
                <div className="text-xs font-bold uppercase text-amber-300">
                  Persisted Random Sequence: {previewCatName}{" "}
                  {previewLocked ? "(LOCKED)" : "(Preview — can re-shuffle until activated)"}
                </div>
                <button onClick={() => setPreviewSeq(null)} className="text-xs text-slate-400 hover:text-white">
                  Close
                </button>
              </div>
              <div className="mt-3 grid gap-2 sm:grid-cols-3 md:grid-cols-5">
                {previewSeq.map((p) => (
                  <div key={p.auction_player_id} className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-xs">
                    <span className="font-mono font-bold text-amber-400">#{p.sequence_order}</span>{" "}
                    <span className="font-semibold text-white">{p.full_name}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Add Player Form */}
        <form onSubmit={handleAddPlayer} className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
          <h2 className="text-sm font-bold uppercase text-slate-300">Add Player Manually</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-5">
            <input
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Full Name"
              required
              className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white sm:col-span-2"
            />
            <select
              value={catId}
              onChange={(e) => setCatId(e.target.value)}
              className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            >
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <input
              type="number"
              value={basePrice}
              onChange={(e) => setBasePrice(Number(e.target.value))}
              placeholder="Base Price"
              className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            />
            <button
              type="submit"
              disabled={auctionStatus !== "DRAFT"}
              className="inline-flex items-center justify-center gap-1 rounded-xl bg-amber-500 px-4 py-2 text-xs font-black text-slate-950 disabled:opacity-40"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Player
            </button>
          </div>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            <input
              value={batStyle}
              onChange={(e) => setBatStyle(e.target.value)}
              placeholder="Batting style"
              className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            />
            <input
              value={bowlStyle}
              onChange={(e) => setBowlStyle(e.target.value)}
              placeholder="Bowling style"
              className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            />
          </div>
        </form>

        {/* Player Roster */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-bold uppercase text-slate-300">
              Player Roster ({filteredPlayers.length})
            </h2>
            <select
              value={selectedCatFilter}
              onChange={(e) => setSelectedCatFilter(e.target.value)}
              className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            >
              <option value="ALL">All Categories</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Code</th>
                  <th className="py-2 pr-3">Player</th>
                  <th className="py-2 pr-3">Category</th>
                  <th className="py-2 pr-3">Base</th>
                  <th className="py-2 pr-3">Order</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Photo / Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredPlayers.map((p) => {
                  const photo = resolveMediaUrl(p.photo_url);
                  return (
                    <tr key={p.player_id} className="hover:bg-slate-950/50">
                      <td className="py-2 pr-3 font-mono text-slate-400">{p.player_code}</td>
                      <td className="py-2 pr-3 font-semibold text-white">
                        <div className="flex items-center gap-2">
                          {photo && <img src={photo} alt="" className="h-7 w-7 rounded-lg object-cover" />}
                          <span>{p.full_name}</span>
                        </div>
                      </td>
                      <td className="py-2 pr-3 text-slate-300">{p.category_name}</td>
                      <td className="py-2 pr-3 font-mono text-amber-300">{p.base_price}</td>
                      <td className="py-2 pr-3 font-mono text-slate-300">{p.sequence_order ?? "-"}</td>
                      <td className="py-2 pr-3">
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] font-bold text-slate-200">
                          {p.status}
                        </span>
                      </td>
                      <td className="py-2 pr-3">
                        <div className="flex items-center gap-2">
                          <label className="cursor-pointer rounded bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700">
                            Photo
                            <input
                              type="file"
                              accept="image/*"
                              className="hidden"
                              onChange={(e) => {
                                const f = e.target.files?.[0];
                                if (f) api.uploadPlayerPhoto(auctionId, p.player_id, f).then(() => load(auctionId));
                              }}
                            />
                          </label>
                          {auctionStatus === "DRAFT" && (
                            <button
                              onClick={() => api.deletePlayer(auctionId, p.player_id).then(() => load(auctionId))}
                              className="text-slate-500 hover:text-rose-400"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}

export default function AdminPlayersPage() {
  return (
    <Suspense fallback={<div className="p-8 text-slate-400">Loading players...</div>}>
      <AdminPlayersInner />
    </Suspense>
  );
}
