/**
 * App.jsx — Root component (Neobrutalist redesign).
 * Components: VoiceInterface (mic + transcript + talkback) + ListingsPanel.
 * StatusBar removed — only essential UI shown.
 */
import React, { useState, useCallback, useEffect } from "react";
import { useWebSocket } from "./hooks/useWebSocket";
import { useVoice } from "./hooks/useVoice";
import VoiceInterface from "./components/VoiceInterface";
import ListingsPanel from "./components/ListingsPanel";
import "./index.css";

const API_BASE = import.meta.env.VITE_API_URL || "";

export default function App() {
  const [sessionId, setSessionId] = useState(null);
  const [listings, setListings] = useState([]);
  const [transcript, setTranscript] = useState("");
  const [talkback, setTalkback] = useState("");
  const [awaiting, setAwaiting] = useState(false);

  const {
    isRecording, isSpeaking, volume, error,
    startRecording, stopRecording, speak,
  } = useVoice(sessionId);

  /* ── Session init ─────────────────────────────────────────────────────── */
  useEffect(() => {
    async function initSession() {
      try {
        const res = await fetch(`${API_BASE}/audio/session/create`, { method: "POST" });
        const { session_id } = await res.json();
        setSessionId(session_id);
      } catch (e) {
        console.error("[App] session init failed:", e);
      }
    }
    initSession();
  }, []);

  /* ── Initial listings fetch ───────────────────────────────────────────── */
  useEffect(() => {
    fetch(`${API_BASE}/listings/`)
      .then((r) => r.json())
      .then((data) => Array.isArray(data) && setListings(data))
      .catch(console.error);
  }, []);

  /* ── Derive awaiting state ────────────────────────────────────────────── */
  useEffect(() => {
    if (talkback) {
      setAwaiting(
        talkback.toLowerCase().includes("already exists") ||
        talkback.toLowerCase().includes("update it instead") ||
        talkback.toLowerCase().includes("say yes or no")
      );
    } else {
      setAwaiting(false);
    }
  }, [talkback]);

  /* ── WebSocket message handler ────────────────────────────────────────── */
  const handleWsMessage = useCallback((data) => {
    switch (data.type) {
      case "talkback":
        setTalkback(data.message);
        speak(data.message);
        break;
      case "transcript":
        setTranscript(data.text);
        setTalkback("");
        break;
      case "listings_update":
        setListings(data.listings || []);
        break;
      default:
        break;
    }
  }, [speak]);

  const { connected } = useWebSocket(sessionId, handleWsMessage);

  return (
    <div style={{ minHeight: "100vh", padding: "32px 20px" }}>

      {/* ── Header ──────────────────────────────────────────────────────── */}
      <header style={{ maxWidth: 1120, margin: "0 auto 36px" }}>
        <div className="app-header">
          <div className="app-logo">🏠</div>
          <div>
            <h1 className="app-title">VoiceEstate</h1>
            <p className="app-subtitle">AI-powered real estate</p>
          </div>

          {/* connection indicator */}
          <div style={{
            marginLeft: "auto",
            display: "flex", alignItems: "center", gap: 8,
            padding: "6px 14px",
            background: connected ? "#c6ffd4" : "#ffb3b3",
            border: "2.5px solid #0a0a0a",
            borderRadius: 4,
            boxShadow: "3px 3px 0px #0a0a0a",
            fontSize: 12,
            fontWeight: 800,
            letterSpacing: "0.06em",
            textTransform: "uppercase",
          }}>
            <span style={{
              width: 8, height: 8, borderRadius: "50%",
              background: "#0a0a0a",
              opacity: connected ? 1 : 0.3,
            }} />
            {connected ? "Connected" : "Offline"}
          </div>
        </div>
      </header>

      {/* ── Two-column layout ────────────────────────────────────────────── */}
      <main style={{
        maxWidth: 1120,
        margin: "0 auto",
        display: "grid",
        gridTemplateColumns: "360px 1fr",
        gap: 24,
        alignItems: "start",
      }}>
        {/* Left — mic + transcript + talkback */}
        <VoiceInterface
          isRecording={isRecording}
          isSpeaking={isSpeaking}
          volume={volume}
          onStart={startRecording}
          onStop={stopRecording}
          transcript={transcript}
          talkback={talkback}
          error={error}
          awaiting={awaiting}
        />

        {/* Right — listings */}
        <ListingsPanel listings={listings} />
      </main>

      {/* ── Footer ──────────────────────────────────────────────────────── */}
      <footer style={{
        textAlign: "center",
        marginTop: 48,
        fontSize: 12,
        fontWeight: 600,
        color: "var(--text-muted)",
        letterSpacing: "0.04em",
      }}>
      </footer>
    </div>
  );
}
