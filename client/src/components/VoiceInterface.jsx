/**
 * VoiceInterface.jsx — Central mic button with waveform visualization, 
 * live transcript display, and last talk-back message.
 */
import React from "react";

function WaveBar({ height }) {
    return (
        <div
            className="wave-bar"
            style={{ height: `${Math.max(12, height * 50)}px` }}
        />
    );
}

export default function VoiceInterface({
    isRecording,
    isSpeaking,
    volume,
    onStart,
    onStop,
    transcript,
    talkback,
    error,
    awaiting,
}) {
    const waveHeights = Array.from({ length: 7 }, (_, i) => {
        const offset = Math.abs(3 - i) / 3;
        return isRecording ? volume * (1 - offset * 0.4) : 0.2;
    });

    const getButtonLabel = () => {
        if (isRecording) return "Release to Send";
        if (isSpeaking) return "Speaking…";
        if (awaiting) return "Say Yes or No";
        return "Hold to Speak";
    };

    const getButtonIcon = () => {
        if (isRecording) return "⏹";
        if (isSpeaking) return "🔊";
        return "🎙";
    };

    return (
        <div className="glass fade-up" style={{
            display: "flex", flexDirection: "column", alignItems: "center",
            padding: "48px 32px", gap: 32,
        }}>
            {/* Title */}
            <div style={{ textAlign: "center" }}>
                <p style={{ fontSize: 13, color: "#7c3aed", fontWeight: 600, letterSpacing: "0.1em", marginBottom: 8 }}>
                    VOICE COMMAND
                </p>
                <p style={{ fontSize: 14, color: "#475569" }}>
                    {awaiting
                        ? "Awaiting confirmation — say \"Yes\" to update or \"No\" to cancel"
                        : "Say: Create · Update · Delete · Show listings"}
                </p>
            </div>

            {/* Waveform */}
            <div style={{
                display: "flex", alignItems: "center", gap: 5,
                height: 56, padding: "0 16px",
            }}>
                {waveHeights.map((h, i) => (
                    <WaveBar key={i} height={isRecording ? h : (isSpeaking ? 0.5 : 0.15)} />
                ))}
            </div>

            {/* Mic button */}
            <div style={{ position: "relative", display: "flex", alignItems: "center", justifyContent: "center" }}>
                {isRecording && (
                    <>
                        <div className="pulse-ring" />
                        <div className="pulse-ring" />
                    </>
                )}
                <button
                    id="mic-button"
                    className={`mic-btn ${isRecording ? "recording glow-red" : isSpeaking ? "speaking glow-cyan" : "glow-violet"}`}
                    onMouseDown={onStart}
                    onMouseUp={onStop}
                    onTouchStart={(e) => { e.preventDefault(); onStart(); }}
                    onTouchEnd={(e) => { e.preventDefault(); onStop(); }}
                    title={getButtonLabel()}
                >
                    <span style={{ fontSize: 32 }}>{getButtonIcon()}</span>
                </button>
            </div>

            <p style={{ fontSize: 13, color: "#475569", fontWeight: 500 }}>
                {getButtonLabel()}
            </p>

            {/* Live transcript */}
            {transcript && (
                <div style={{
                    width: "100%", padding: "12px 16px",
                    background: "rgba(124,58,237,0.08)",
                    border: "1px solid rgba(124,58,237,0.2)",
                    borderRadius: 10,
                }}>
                    <p style={{ fontSize: 11, color: "#7c3aed", fontWeight: 600, marginBottom: 4, letterSpacing: "0.05em" }}>
                        TRANSCRIPT
                    </p>
                    <p style={{ fontSize: 14, color: "#c4b5fd", fontFamily: "'JetBrains Mono', monospace" }}>
                        "{transcript}"
                    </p>
                </div>
            )}

            {/* Talk-back bubble */}
            {talkback && (
                <div style={{
                    width: "100%", padding: "14px 18px",
                    background: "rgba(6,182,212,0.08)",
                    border: "1px solid rgba(6,182,212,0.2)",
                    borderRadius: 10,
                    display: "flex", alignItems: "flex-start", gap: 10,
                }}>
                    <span style={{ fontSize: 18 }}>🤖</span>
                    <div>
                        <p style={{ fontSize: 11, color: "#06b6d4", fontWeight: 600, marginBottom: 4, letterSpacing: "0.05em" }}>
                            AI RESPONSE
                        </p>
                        <p style={{ fontSize: 14, color: "#a5f3fc" }}>{talkback}</p>
                    </div>
                </div>
            )}

            {/* Error */}
            {error && (
                <div style={{
                    width: "100%", padding: "12px 16px",
                    background: "rgba(239,68,68,0.08)",
                    border: "1px solid rgba(239,68,68,0.2)",
                    borderRadius: 10,
                }}>
                    <p style={{ fontSize: 13, color: "#f87171" }}>⚠ {error}</p>
                </div>
            )}
        </div>
    );
}
