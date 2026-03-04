/**
 * StatusBar.jsx — Shows real-time system state:
 * WebSocket connectivity, processing status, last parsed operation,
 * confidence score with visual bar, and session confirmation state.
 */
import React from "react";

const STATUS_LABELS = {
    ready: { label: "Ready", color: "#10b981" },
    transcribing: { label: "Transcribing…", color: "#f59e0b" },
    parsing: { label: "Parsing…", color: "#7c3aed" },
    processing: { label: "Processing…", color: "#06b6d4" },
};

const OP_COLOR = {
    CREATE: "badge-green",
    UPDATE: "badge-amber",
    DELETE: "badge-red",
    READ: "badge-cyan",
    CONFIRMATION: "badge-violet",
    UNKNOWN: "badge-red",
};

const CONF_COLOR = (c) => {
    if (c >= 0.8) return "#10b981";
    if (c >= 0.7) return "#f59e0b";
    return "#ef4444";
};

export default function StatusBar({ connected, status, lastParsed, awaiting }) {
    const st = STATUS_LABELS[status] || STATUS_LABELS.ready;

    return (
        <div className="glass" style={{ padding: "16px 20px" }}>
            {/* Row 1: Connection + Status */}
            <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap", marginBottom: 12 }}>
                {/* WS indicator */}
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <div style={{
                        width: 8, height: 8, borderRadius: "50%",
                        background: connected ? "#10b981" : "#ef4444",
                        boxShadow: connected ? "0 0 8px #10b981" : "0 0 8px #ef4444",
                        transition: "all 0.3s",
                    }} />
                    <span style={{ fontSize: 12, color: "#94a3b8", fontWeight: 500 }}>
                        {connected ? "Connected" : "Reconnecting…"}
                    </span>
                </div>

                {/* Status */}
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <div style={{
                        width: 8, height: 8, borderRadius: "50%",
                        background: st.color,
                        animation: status !== "ready" ? "pulse-ring 1s ease infinite" : "none",
                    }} />
                    <span style={{ fontSize: 12, color: st.color, fontWeight: 500 }}>{st.label}</span>
                </div>

                {/* Awaiting confirmation badge */}
                {awaiting && (
                    <span className="badge badge-amber" style={{ fontSize: 11 }}>
                        ⏳ Awaiting Confirmation
                    </span>
                )}
            </div>

            {/* Row 2: Last parsed operation */}
            {lastParsed && (
                <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                    <span style={{ fontSize: 12, color: "#475569" }}>Last:</span>
                    {/* Operation badge */}
                    <span className={`badge op-tag ${OP_COLOR[lastParsed.operation] || "badge-violet"}`}>
                        {lastParsed.operation}
                    </span>

                    {/* Extracted listing ID — shown when LLM found one in speech */}
                    {lastParsed.listing_id && (
                        <span
                            className="listing-id-badge"
                            title="Listing ID extracted from your voice command"
                            style={{ fontSize: 11, padding: "2px 8px" }}
                        >
                            {lastParsed.listing_id}
                        </span>
                    )}

                    {/* Confidence bar */}
                    <div style={{ flex: 1, minWidth: 120, maxWidth: 200 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                            <span style={{ fontSize: 11, color: "#475569" }}>Confidence</span>
                            <span style={{
                                fontSize: 11, fontFamily: "'JetBrains Mono', monospace",
                                color: CONF_COLOR(lastParsed.confidence),
                            }}>
                                {(lastParsed.confidence * 100).toFixed(0)}%
                            </span>
                        </div>
                        <div style={{
                            height: 5, background: "rgba(255,255,255,0.06)",
                            borderRadius: 99, overflow: "hidden",
                        }}>
                            <div className="confidence-fill" style={{
                                width: `${lastParsed.confidence * 100}%`,
                                background: `linear-gradient(90deg, ${CONF_COLOR(lastParsed.confidence)}, ${CONF_COLOR(lastParsed.confidence)}aa)`,
                            }} />
                        </div>
                    </div>

                    {/* Reasoning */}
                    {lastParsed.reasoning && (
                        <span style={{
                            fontSize: 11, color: "#475569", fontStyle: "italic",
                            overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                            maxWidth: 260,
                        }}>
                            {lastParsed.reasoning}
                        </span>
                    )}
                </div>
            )}
        </div>
    );
}
