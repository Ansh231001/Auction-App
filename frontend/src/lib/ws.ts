"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, getStoredToken, getWsUrl, setStoredToken } from "./api";
import { AuctionSnapshot, WsEnvelope } from "./types";

export type ConnectionStatus = "CONNECTING" | "CONNECTED" | "DISCONNECTED" | "RECOVERED";

export interface UseAuctionSyncOptions {
  auctionId: string;
  mode?: "ROOM" | "BIG_SCREEN";
  onEvent?: (ev: WsEnvelope, prevSnapshot: AuctionSnapshot | null) => void;
}

export function useAuctionSync({ auctionId, mode = "ROOM", onEvent }: UseAuctionSyncOptions) {
  const [snapshot, setSnapshot] = useState<AuctionSnapshot | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("CONNECTING");
  const [clockOffsetMs, setClockOffsetMs] = useState<number>(0);
  const [lastError, setLastError] = useState<string | null>(null);

  const lastVersionRef = useRef<number>(0);
  const wsRef = useRef<WebSocket | null>(null);
  const snapshotRef = useRef<AuctionSnapshot | null>(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const applySnapshot = useCallback((snap: AuctionSnapshot) => {
    const srvMs = Date.parse(snap.server_time);
    if (!Number.isNaN(srvMs)) {
      setClockOffsetMs(srvMs - Date.now());
    }
    lastVersionRef.current = snap.auction.version;
    snapshotRef.current = snap;
    setSnapshot(snap);
  }, []);

  const refreshSnapshot = useCallback(async () => {
    try {
      const snap = await api.getSnapshot(auctionId);
      applySnapshot(snap);
      setLastError(null);
      return snap;
    } catch (err) {
      setLastError(err instanceof Error ? err.message : "Failed to fetch auction state");
      return null;
    }
  }, [auctionId, applySnapshot]);

  useEffect(() => {
    if (!auctionId) return;
    let cancelled = false;
    let reconnectAttempt = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let hasConnectedOnce = false;

    const connect = async () => {
      if (cancelled) return;
      setConnectionStatus("CONNECTING");

      // Fetch authoritative REST snapshot first
      const snap = await refreshSnapshot();
      if (cancelled) return;
      if (!snap) {
        reconnectAttempt += 1;
        const delayMs = Math.min(8000, 1000 * Math.pow(1.5, reconnectAttempt));
        setConnectionStatus("DISCONNECTED");
        reconnectTimer = setTimeout(connect, delayMs);
        return;
      }

      const token = getStoredToken();
      const params = new URLSearchParams({ mode });
      if (token) params.set("token", token);
      const url = `${getWsUrl()}/ws/auctions/${auctionId}?${params.toString()}`;

      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (cancelled) {
          ws.close();
          return;
        }
        reconnectAttempt = 0;
        setConnectionStatus(hasConnectedOnce ? "RECOVERED" : "CONNECTED");
        hasConnectedOnce = true;
        setLastError(null);

        if (pingTimer) clearInterval(pingTimer);
        pingTimer = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "PING" }));
          }
        }, 15000);
      };

      ws.onmessage = (msgEvent) => {
        try {
          const ev = JSON.parse(msgEvent.data) as WsEnvelope;
          const srvMs = Date.parse(ev.server_time);
          if (!Number.isNaN(srvMs)) {
            setClockOffsetMs(srvMs - Date.now());
          }

          if (ev.event_type === "PONG") return;

          if (ev.event_type === "PARTICIPANT_CONNECTED" || ev.event_type === "PARTICIPANT_DISCONNECTED") {
            const participants = ev.payload?.participants as AuctionSnapshot["connected_participants"] | undefined;
            if (participants && snapshotRef.current) {
              const updated = { ...snapshotRef.current, connected_participants: participants };
              snapshotRef.current = updated;
              setSnapshot(updated);
            }
            return;
          }

          if (ev.event_type === "BID_REJECTED") {
            const rejSnap = ev.payload?.snapshot as AuctionSnapshot | undefined;
            if (rejSnap) applySnapshot(rejSnap);
            onEventRef.current?.(ev, snapshotRef.current);
            return;
          }

          if (ev.event_type === "STATE_SNAPSHOT") {
            const snap = ev.payload?.snapshot as AuctionSnapshot | undefined;
            if (snap) {
              applySnapshot(snap);
              onEventRef.current?.(ev, snapshotRef.current);
            }
            return;
          }

          // Strict version ordering check: ignore outdated/duplicate events
          if (ev.version <= lastVersionRef.current) {
            return;
          }

          const prevSnap = snapshotRef.current;
          const incomingSnap = ev.payload?.snapshot as AuctionSnapshot | undefined;

          if (incomingSnap) {
            applySnapshot(incomingSnap);
            onEventRef.current?.(ev, prevSnap);
          } else if (ev.version > lastVersionRef.current + 1) {
            // Gap detected -> fetch full snapshot
            refreshSnapshot();
          } else {
            lastVersionRef.current = ev.version;
            refreshSnapshot();
            onEventRef.current?.(ev, prevSnap);
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = (closeEvent) => {
        if (pingTimer) clearInterval(pingTimer);
        if (cancelled) return;
        if (closeEvent.code === 4001) {
          // Stale/invalid JWT (e.g., DB was reset) -> clear token and reconnect cleanly as Spectator
          setStoredToken(null);
          setLastError("Session expired or invalid — reconnected in read-only mode. Sign in again to bid.");
        } else if (closeEvent.code === 4003) {
          setLastError("WebSocket origin rejected by server (check WS_ALLOWED_ORIGINS).");
        }
        setConnectionStatus("DISCONNECTED");
        const delayMs = Math.min(8000, 800 * Math.pow(1.6, reconnectAttempt));
        reconnectAttempt += 1;
        reconnectTimer = setTimeout(connect, delayMs);
      };

      ws.onerror = () => {
        setLastError("WebSocket connection error — attempting to reconnect");
      };
    };

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (pingTimer) clearInterval(pingTimer);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [auctionId, mode, applySnapshot, refreshSnapshot]);

  return {
    snapshot,
    applySnapshot,
    refreshSnapshot,
    connectionStatus,
    clockOffsetMs,
    lastError,
  };
}
