"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Gavel,
  Monitor,
  Settings,
  Users,
  BarChart3,
  History,
  LogOut,
  LogIn,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { soundEngine } from "./AudioEffects";

export function Navbar({ auctionId }: { auctionId?: string }) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const [soundOn, setSoundOn] = useState(soundEngine.enabled);

  const toggleSound = () => {
    soundEngine.enabled = !soundOn;
    setSoundOn(soundEngine.enabled);
  };

  const navItems = [
    ...(auctionId
      ? [
          { href: `/auction/${auctionId}`, label: "Live Room", icon: Gavel },
          { href: `/big-screen/${auctionId}`, label: "Big Screen", icon: Monitor },
          { href: `/squads/${auctionId}`, label: "Squads", icon: Users },
          { href: `/history/${auctionId}`, label: "History", icon: History },
          { href: `/analytics/${auctionId}`, label: "Analytics", icon: BarChart3 },
        ]
      : []),
    ...(user?.role === "ADMIN"
      ? [{ href: "/admin", label: "Admin Console", icon: Settings }]
      : []),
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-amber-500 to-orange-600 font-black text-slate-950 shadow">
            SD
          </div>
          <div>
            <div className="text-sm font-black tracking-wide text-white">SDCC AUCTION</div>
            <div className="text-[10px] font-medium uppercase tracking-widest text-amber-400">
              Live Player Draft
            </div>
          </div>
        </Link>

        <nav className="flex flex-wrap items-center gap-1.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || (item.href === "/admin" && pathname.startsWith("/admin"));
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "bg-amber-500 text-slate-950"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          <button
            onClick={toggleSound}
            title={soundOn ? "Mute broadcast audio" : "Enable broadcast audio"}
            className="rounded-lg border border-slate-800 bg-slate-900 p-2 text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            {soundOn ? <Volume2 className="h-4 w-4 text-emerald-400" /> : <VolumeX className="h-4 w-4 text-slate-500" />}
          </button>

          {user ? (
            <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900 px-3 py-1.5">
              <div className="text-right">
                <div className="text-xs font-bold text-white">{user.full_name}</div>
                <div className="text-[10px] font-semibold uppercase text-amber-400">
                  {user.role}
                  {user.assigned_team_name ? ` • ${user.assigned_team_name}` : ""}
                </div>
              </div>
              <button
                onClick={logout}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                title="Logout"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <Link
              href="/login"
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-700"
            >
              <LogIn className="h-3.5 w-3.5" />
              Sign In
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
