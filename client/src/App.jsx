/**
 * App.jsx — Root component. Orchestrates:
 * - Session creation on mount
 * - WebSocket connection + message routing
 * - SpeechSynthesis talk-back from WS messages
 * - State: listings, transcript, talkback, status, lastParsed, awaiting
 */
import React, { useState, useCallback, useEffect, useRef } from "react";
import { useWebSocket } from "./hooks/useWebSocket";
import { useVoice } from "./hooks/useVoice";
import VoiceInterface from "./components/VoiceInterface";
import ListingsPanel from "./components/ListingsPanel";
import StatusBar from "./components/StatusBar";

const API_BASE = import.meta.env.VITE_API_URL || "";

export default function App() {
  const [sessionId, setSessionId] = useState(null);
  const [listings, setListings] = useState([]);
  const [transcript, setTranscript] = useState("");
  const [talkback, setTalkback] = useState("");
  const [status, setStatus] = useState("ready");
  const [lastParsed, setLastParsed] = useState(null);
  const [awaiting, setAwaiting] = useState(false);

  // ── Single useVoice instance — exposes speak + recording controls ────────
  // IMPORTANT: Only call useVoice once. Each call creates its own MediaRecorder
  // and WebAudio context. Two instances = stale closures + duplicate state.
  const {
    isRecording, isSpeaking, volume, error,
    startRecording, stopRecording, speak,
  } = useVoice(sessionId);

  // ── Session init ────────────────────────────────────────────────────────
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

  // ── Initial listings fetch ───────────────────────────────────────────────
  useEffect(() => {
    fetch(`${API_BASE}/listings/`)
      .then((r) => r.json())
      .then((data) => Array.isArray(data) && setListings(data))
      .catch(console.error);
  }, []);

  // ── Derive awaiting state from talkback content ─────────────────────────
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

  // ── WebSocket message handler ────────────────────────────────────────────
  const handleWsMessage = useCallback((data) => {
    switch (data.type) {
      case "talkback":
        setTalkback(data.message);
        speak(data.message);   // SpeechSynthesis — pure voice, no UI reliance
        break;

      case "transcript":
        setTranscript(data.text);
        setTalkback("");       // Clear previous talk-back while processing
        break;

      case "parsed":
        setLastParsed({
          operation: data.operation,
          confidence: data.confidence,
          reasoning: data.reasoning,
        });
        break;

      case "status":
        setStatus(data.status || "ready");
        break;

      case "listings_update":
        setListings(data.listings || []);
        break;

      default:
        break;
    }
  }, [speak]);   // speak is stable (useCallback with no deps), safe dependency

  const { connected } = useWebSocket(sessionId, handleWsMessage);

  return (
    <div style={{ minHeight: "100vh", padding: "24px 16px" }}>
      {/* ── Header ─────────────────────────────────────────────────────── */}
      <header style={{ maxWidth: 1100, margin: "0 auto 32px", textAlign: "center" }}>
        <div style={{ display: "inline-flex", alignItems: "center", gap: 12, marginBottom: 12 }}>
          <div style={{
            width: 42, height: 42, borderRadius: 12,
            background: "linear-gradient(135deg,#7c3aed,#06b6d4)",
            display: "flex", alignItems: "center", justifyContent: "center",
            fontSize: 22,
            boxShadow: "0 0 24px rgba(124,58,237,0.5)",
          }}>🏠</div>
          <h1 style={{ fontSize: 26, fontWeight: 800 }}>
            <span className="gradient-text">VoiceEstate</span>
          </h1>
        </div>
        <p style={{ fontSize: 14, color: "#475569", maxWidth: 500, margin: "0 auto" }}>
          AI-powered real estate listing management. Speak commands to create, update, delete, and search.
        </p>
      </header>

      {/* ── Main Grid ──────────────────────────────────────────────────── */}
      <main style={{
        maxWidth: 1100, margin: "0 auto",
        display: "grid",
        gridTemplateColumns: "380px 1fr",
        gridTemplateRows: "auto auto",
        gap: 20,
      }}>
        {/* Voice Interface — left column spanning both rows */}
        <div style={{ gridRow: "1 / 3" }}>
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
        </div>

        {/* Status Bar — top right */}
        <StatusBar
          connected={connected}
          status={status}
          lastParsed={lastParsed}
          awaiting={awaiting}
        />

        {/* Listings Panel — bottom right */}
        <ListingsPanel listings={listings} />
      </main>

      {/* ── Footer ─────────────────────────────────────────────────────── */}
      <footer style={{ textAlign: "center", marginTop: 40, color: "#1e293b", fontSize: 12 }}>
        VoiceEstate · Groq Whisper STT · LLaMA LLM · MongoDB · FastAPI · WebSocket
      </footer>
    </div>
  );
}
