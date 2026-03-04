/**
 * VoiceInterface.jsx — Neobrutalist mic button + waveform + talkback
 */
import React from "react";

function WaveBar({ height }) {
    return (
        <div
            className="wave-bar"
            style={{ height: `${Math.max(10, height * 44)}px` }}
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
        return isRecording ? volume * (1 - offset * 0.4) : (isSpeaking ? 0.5 : 0.18);
    });

    const getLabel = () => {
        if (isRecording) return "Release to Send";
        if (isSpeaking) return "AI Speaking…";
        if (awaiting) return "Say Yes or No";
        return "Hold to Speak";
    };

    const getIcon = () => {
        if (isRecording) return "⏹";
        if (isSpeaking) return "🔊";
        return "🎙";
    };

    return (
        <div className="neo-card mic-section">
            {/* Section label */}
            <span className="section-label">Voice Command</span>

            {/* Hint text */}
            <p style={{ fontSize: 13, color: "var(--text-muted)", fontWeight: 600, textAlign: "center", marginTop: -8 }}>
                {awaiting
                    ? '⚠ Awaiting confirmation — say "Yes" or "No"'
                    : "Click and Hold the mic button to record "}
            </p>

            {/* Waveform */}
            <div className="waveform">
                {waveHeights.map((h, i) => (
                    <WaveBar key={i} height={h} />
                ))}
            </div>

            {/* Mic button */}
            <button
                id="mic-button"
                className={`mic-btn ${isRecording ? "recording" : isSpeaking ? "speaking" : ""}`}
                onMouseDown={onStart}
                onMouseUp={onStop}
                onTouchStart={(e) => { e.preventDefault(); onStart(); }}
                onTouchEnd={(e) => { e.preventDefault(); onStop(); }}
                title={getLabel()}
            >
                <span className="mic-icon">{getIcon()}</span>
            </button>

            {/* Label under mic */}
            <p className="mic-label">{getLabel()}</p>

            {/* Live transcript */}
            {transcript && (
                <div className="transcript-box slide-in">
                    <p className="label">You said</p>
                    <p className="text">"{transcript}"</p>
                </div>
            )}

            {/* AI Talkback */}
            {talkback && (
                <div className="talkback-box slide-in">
                    <span className="bot-icon">🤖</span>
                    <div>
                        <p className="label">AI Response</p>
                        <p className="text">{talkback}</p>
                    </div>
                </div>
            )}

            {/* Error */}
            {error && (
                <div className="error-box slide-in">
                    ⚠ {error}
                </div>
            )}
        </div>
    );
}
