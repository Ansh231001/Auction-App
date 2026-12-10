"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Plus, Trash2, Upload, UserPlus } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { api, resolveMediaUrl } from "@/lib/api";
import { TeamState, User } from "@/lib/types";

function AdminTeamsInner() {
  const sp = useSearchParams();
  const [auctionId, setAuctionId] = useState(sp.get("auctionId") || "");
  const [teams, setTeams] = useState<TeamState[]>([]);
  const [captains, setCaptains] = useState<User[]>([]);
  const [auctionStatus, setAuctionStatus] = useState("DRAFT");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [teamName, setTeamName] = useState("");
  const [shortName, setShortName] = useState("");
  const [color, setColor] = useState("#6366F1");

  const [capUsername, setCapUsername] = useState("");
  const [capFullName, setCapFullName] = useState("");
  const [capPassword, setCapPassword] = useState("captain123");

  const load = async (id: string) => {
    const [snap, capList] = await Promise.all([api.getSnapshot(id), api.listUsers("CAPTAIN")]);
    setTeams(snap.teams);
    setAuctionStatus(snap.auction.status);
    setCaptains(capList);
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

  const handleCreateTeam = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      await api.createTeam(auctionId, { name: teamName, short_name: shortName, color });
      setTeamName("");
      setShortName("");
      await load(auctionId);
      setMsg("Team created.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to create team");
    }
  };

  const handleCreateCaptain = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      await api.createUser({
        username: capUsername,
        full_name: capFullName,
        password: capPassword,
        role: "CAPTAIN",
      });
      setCapUsername("");
      setCapFullName("");
      await load(auctionId);
      setMsg("Captain account created.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to create captain");
    }
  };

  const handleAssignCaptain = async (teamId: string, userId: string) => {
    if (!userId) return;
    setErr(null);
    try {
      await api.assignCaptain(auctionId, teamId, userId);
      await load(auctionId);
      setMsg("Captain assigned.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to assign captain");
    }
  };

  const handleLogoUpload = async (teamId: string, file: File) => {
    try {
      await api.uploadTeamLogo(auctionId, teamId, file);
      await load(auctionId);
      setMsg("Team logo uploaded.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Logo upload failed");
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 pb-16">
      <Navbar auctionId={auctionId} />
      <main className="mx-auto max-w-6xl space-y-6 px-4 pt-6">
        <h1 className="text-2xl font-black text-white">Team &amp; Captain Management</h1>

        {msg && <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/60 p-3 text-sm text-emerald-200">{msg}</div>}
        {err && <div className="rounded-xl border border-rose-500/40 bg-rose-950/60 p-3 text-sm text-rose-200">{err}</div>}

        <div className="grid gap-5 md:grid-cols-2">
          <form onSubmit={handleCreateTeam} className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <h2 className="text-sm font-bold uppercase text-slate-300">Add Team</h2>
            <div className="grid grid-cols-3 gap-2">
              <input
                value={teamName}
                onChange={(e) => setTeamName(e.target.value)}
                placeholder="Team Name"
                required
                className="col-span-2 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <input
                value={shortName}
                onChange={(e) => setShortName(e.target.value)}
                placeholder="Short (e.g. RS)"
                required
                className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div className="flex items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-xs text-slate-300">
                Color:
                <input type="color" value={color} onChange={(e) => setColor(e.target.value)} className="h-8 w-12 rounded bg-transparent" />
              </label>
              <button
                type="submit"
                disabled={auctionStatus !== "DRAFT"}
                className="inline-flex items-center gap-1 rounded-xl bg-amber-500 px-4 py-2 text-xs font-black text-slate-950 disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" />
                Create Team
              </button>
            </div>
          </form>

          <form onSubmit={handleCreateCaptain} className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <h2 className="text-sm font-bold uppercase text-slate-300">Create Captain Account</h2>
            <div className="grid grid-cols-3 gap-2">
              <input
                value={capUsername}
                onChange={(e) => setCapUsername(e.target.value)}
                placeholder="Username"
                required
                className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <input
                value={capFullName}
                onChange={(e) => setCapFullName(e.target.value)}
                placeholder="Full Name"
                required
                className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <input
                value={capPassword}
                onChange={(e) => setCapPassword(e.target.value)}
                placeholder="Password"
                required
                className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div className="flex justify-end">
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-xl bg-sky-500 px-4 py-2 text-xs font-black text-slate-950"
              >
                <UserPlus className="h-3.5 w-3.5" />
                Create Captain
              </button>
            </div>
          </form>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          {teams.map((t) => {
            const logo = resolveMediaUrl(t.logo_url);
            return (
              <div key={t.id} className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    {logo ? (
                      <img src={logo} alt={t.short_name} className="h-11 w-11 rounded-xl object-cover" />
                    ) : (
                      <div className="flex h-11 w-11 items-center justify-center rounded-xl font-black text-white" style={{ backgroundColor: t.color }}>
                        {t.short_name}
                      </div>
                    )}
                    <div>
                      <h3 className="font-bold text-white">{t.name}</h3>
                      <div className="text-xs text-slate-400">
                        Purse: {t.remaining_purse}/{t.initial_purse} • Max Squad: {t.max_squad_size}
                      </div>
                    </div>
                  </div>
                  {auctionStatus === "DRAFT" && (
                    <button
                      onClick={() => api.deleteTeam(auctionId, t.id).then(() => load(auctionId))}
                      className="rounded-lg p-2 text-slate-500 hover:bg-slate-800 hover:text-rose-400"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <select
                    value={t.captain_user_id || ""}
                    onChange={(e) => handleAssignCaptain(t.id, e.target.value)}
                    className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
                  >
                    <option value="">Assign captain...</option>
                    {captains.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.full_name} (@{c.username})
                      </option>
                    ))}
                  </select>

                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-semibold text-slate-300 hover:text-white">
                    <Upload className="h-3.5 w-3.5" />
                    Logo
                    <input
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleLogoUpload(t.id, f);
                      }}
                    />
                  </label>
                </div>
              </div>
            );
          })}
        </div>
      </main>
    </div>
  );
}

export default function AdminTeamsPage() {
  return (
    <Suspense fallback={<div className="p-8 text-slate-400">Loading teams...</div>}>
      <AdminTeamsInner />
    </Suspense>
  );
}
