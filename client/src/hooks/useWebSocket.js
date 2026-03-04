/**
 * useWebSocket.js — Manages the persistent WebSocket connection to the backend.
 *
 * Features:
 * - Auto-reconnect with exponential backoff (max 30s)
 * - Dispatches events to registered handlers by `type` field
 * - Sends keep-alive ping every 25s
 * - Exposes connection state for status UI
 */
import { useEffect, useRef, useCallback, useState } from "react";

const WS_BASE = import.meta.env.VITE_WS_URL || `ws://${window.location.host}/audio/ws`;

export function useWebSocket(sessionId, onMessage) {
  const wsRef = useRef(null);
  const reconnectTimer = useRef(null);
  const pingTimer = useRef(null);
  const retryCount = useRef(0);
  const [connected, setConnected] = useState(false);
  const onMessageRef = useRef(onMessage);

  // Sync ref with latest handler
  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  const connect = useCallback(() => {
    if (!sessionId) return;
    if (wsRef.current?.readyState === WebSocket.OPEN) return;

    const url = `${WS_BASE}/${sessionId}`;
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      setConnected(true);
      retryCount.current = 0;
      // Keep-alive ping every 25s
      pingTimer.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send("ping");
      }, 25000);
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (onMessageRef.current) onMessageRef.current(data);
      } catch {
        // pong or non-JSON — ignore
      }
    };

    ws.onclose = () => {
      setConnected(false);
      clearInterval(pingTimer.current);
      // Exponential backoff: 1s, 2s, 4s … max 30s
      const delay = Math.min(1000 * 2 ** retryCount.current, 30000);
      retryCount.current++;
      reconnectTimer.current = setTimeout(connect, delay);
    };

    ws.onerror = (err) => {
      console.error("[WS] error:", err);
      ws.close();
    };
  }, [sessionId, onMessage]);

  useEffect(() => {
    connect();
    return () => {
      clearTimeout(reconnectTimer.current);
      clearInterval(pingTimer.current);
      wsRef.current?.close();
    };
  }, [connect]);

  return { connected };
}
