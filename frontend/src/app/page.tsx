"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Gavel, Monitor, Settings, ShieldCheck, Trophy } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Auction } from "@/lib/types";

export default function HomePage() {
  const { user } = useAuth();
  const [auctions, setAuctions] = useState<Auction[]>([]);
  const [health, setHealth] = useState<{ status: string; database: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listAuctions().then(setAuctions).catch((e) => setError(e.message));
    api.health().then(setHealth).catch(() => setHealth({ status: "down", database: "unavailable" }));
  }, []);

  const primary = auctions[0];

  return (
    <div className="min-h-screen bg-slate-950">
      <Navbar auctionId={primary?.id} />

      <main className="mx-auto max-w-6xl px-4 py-12">
        <div className="rounded-3xl border border-slate-800 bg-gradient-to-br from-slate-900 via-slate-900 to-slate-950 p-8 shadow-2xl md:p-12">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <span className="inline-flex items-center gap-2 rounded-full border border-amber-500/30 bg-amber-500/10 px-3.5 py-1 text-xs font-bold uppercase tracking-wider text-amber-300">
              <Trophy className="h-3.5 w-3.5" />
              SDCC Tournament Auction Control
            </span>
            {health && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                  health.database === "connected"
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-rose-500/20 text-rose-300"
                }`}
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                Backend: {health.status.toUpperCase()} • PostgreSQL: {health.database}
              </span>
            )}
          </div>

          <h1 className="mt-6 text-4xl font-black tracking-tight text-white md:text-5xl">
            Real-Time Cricket Player Auction Platform
          </h1>
          <p className="mt-3 max-w-2xl text-base text-slate-300">
            Authoritative server-side bidding, randomized category sequencing, anti-sniping countdowns,
            minimum squad reserve protection, and synchronized Big-Screen broadcast mode.
          </p>

          <div className="mt-8 flex flex-wrap gap-3">
            {primary && (
              <>
                <Link
                  href={`/auction/${primary.id}`}
                  className="inline-flex items-center gap-2 rounded-xl bg-amber-500 px-6 py-3 text-sm font-black text-slate-950 shadow-lg hover:bg-amber-400"
                >
                  <Gavel className="h-4 w-4" />
                  Enter Live Auction Room
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  href={`/big-screen/${primary.id}`}
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/80 px-5 py-3 text-sm font-bold text-white hover:bg-slate-800"
                >
                  <Monitor className="h-4 w-4 text-sky-400" />
                  Big-Screen TV Mode
                </Link>
              </>
            )}

            {user?.role === "ADMIN" ? (
              <Link
                href="/admin"
                className="inline-flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-5 py-3 text-sm font-bold text-emerald-300 hover:bg-emerald-500/20"
              >
                <Settings className="h-4 w-4" />
                Admin Console
              </Link>
            ) : (
              <Link
                href="/login"
                className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-5 py-3 text-sm font-bold text-slate-200 hover:bg-slate-800"
              >
                Sign In as Auctioneer or Captain
              </Link>
            )}
          </div>
        </div>

        {error && (
          <div className="mt-6 rounded-xl border border-rose-500/40 bg-rose-950/50 p-4 text-sm text-rose-200">
            Unable to load auctions from backend ({error}). Verify FastAPI is running on{" "}
            <code>{process.env.NEXT_PUBLIC_API_URL || (typeof window !== "undefined" ? window.location.origin : "http://localhost:8000")}</code>.
          </div>
        )}

        <section className="mt-10">
          <h2 className="text-lg font-bold text-white">Configured Auctions</h2>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            {auctions.map((a) => (
              <div
                key={a.id}
                className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-5"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-lg font-bold text-white">{a.name}</h3>
                    <span className="rounded-full bg-slate-800 px-3 py-1 text-xs font-bold text-amber-300">
                      {a.status}
                    </span>
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-2 text-xs text-slate-400">
                    <div className="rounded-lg bg-slate-950/70 p-2">
                      Purse: <strong className="text-white">{a.initial_purse}</strong>
                    </div>
                    <div className="rounded-lg bg-slate-950/70 p-2">
                      Squad Max: <strong className="text-white">{a.max_squad_size + 1} (incl. Cap)</strong>
                    </div>
                    <div className="rounded-lg bg-slate-950/70 p-2">
                      Timer: <strong className="text-white">{a.bidding_duration_sec}s</strong>
                    </div>
                  </div>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Link
                    href={`/auction/${a.id}`}
                    className="rounded-lg bg-amber-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400"
                  >
                    Live Room
                  </Link>
                  <Link
                    href={`/big-screen/${a.id}`}
                    className="rounded-lg bg-slate-800 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-700"
                  >
                    Big Screen
                  </Link>
                  <Link
                    href={`/squads/${a.id}`}
                    className="rounded-lg bg-slate-800 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-700"
                  >
                    Squads
                  </Link>
                  <Link
                    href={`/analytics/${a.id}`}
                    className="rounded-lg bg-slate-800 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-700"
                  >
                    Analytics &amp; Exports
                  </Link>
                </div>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
