/**
 * ListingsPanel.jsx — Live real estate listings table.
 * Updates in real-time via WebSocket `listings_update` events.
 */
import React from "react";

const STATUS_BADGE = {
    vacant: "badge-green",
    available: "badge-green",
    occupied: "badge-amber",
    sold: "badge-red",
    rented: "badge-cyan",
};

function EmptyState() {
    return (
        <div style={{
            display: "flex", flexDirection: "column", alignItems: "center",
            justifyContent: "center", padding: "60px 20px", gap: 16,
        }}>
            <div style={{ fontSize: 48, opacity: 0.3 }}>🏠</div>
            <p style={{ color: "#475569", fontSize: 14, textAlign: "center" }}>
                No listings yet.<br />
                <span style={{ color: "#7c3aed" }}>Speak a voice command</span> to create your first listing.
            </p>
        </div>
    );
}

export default function ListingsPanel({ listings }) {
    const formatDate = (iso) => {
        if (!iso) return "—";
        return new Date(iso).toLocaleDateString("en-IN", {
            day: "2-digit", month: "short", year: "numeric",
        });
    };

    return (
        <div className="glass" style={{ overflow: "hidden" }}>
            {/* Header */}
            <div style={{
                padding: "20px 24px 16px",
                borderBottom: "1px solid rgba(255,255,255,0.06)",
                display: "flex", alignItems: "center", justifyContent: "space-between",
            }}>
                <div>
                    <h2 style={{ fontSize: 16, fontWeight: 700, marginBottom: 2 }}>
                        Active Listings
                    </h2>
                    <p style={{ fontSize: 12, color: "#475569" }}>
                        {listings.length} listing{listings.length !== 1 ? "s" : ""} · Live sync
                    </p>
                </div>
                <div style={{
                    display: "flex", alignItems: "center", gap: 6,
                    padding: "5px 12px", borderRadius: 99,
                    background: "rgba(16,185,129,0.1)",
                    border: "1px solid rgba(16,185,129,0.2)",
                }}>
                    <div style={{
                        width: 6, height: 6, borderRadius: "50%",
                        background: "#10b981",
                        boxShadow: "0 0 6px #10b981",
                        animation: "pulse-ring 2s ease infinite",
                    }} />
                    <span style={{ fontSize: 11, color: "#34d399", fontWeight: 600 }}>LIVE</span>
                </div>
            </div>

            {/* Table */}
            {listings.length === 0 ? (
                <EmptyState />
            ) : (
                <div className="scrollable" style={{ maxHeight: 420 }}>
                    <table className="listing-table">
                        <thead>
                            <tr>
                                <th>Name</th>
                                <th>Price</th>
                                <th>Size</th>
                                <th>Status</th>
                                <th>Notes</th>
                                <th>Created</th>
                            </tr>
                        </thead>
                        <tbody>
                            {listings.map((l, idx) => (
                                <tr key={l._id || idx} className="fade-up">
                                    <td>
                                        <span style={{ fontWeight: 600, color: "#e2e8f0" }}>{l.name}</span>
                                    </td>
                                    <td>
                                        <span style={{ color: "#a78bfa", fontFamily: "'JetBrains Mono', monospace", fontSize: 13 }}>
                                            {l.price || "—"}
                                        </span>
                                    </td>
                                    <td>{l.size || "—"}</td>
                                    <td>
                                        {l.status ? (
                                            <span className={`badge ${STATUS_BADGE[l.status?.toLowerCase()] || "badge-violet"}`}>
                                                {l.status}
                                            </span>
                                        ) : "—"}
                                    </td>
                                    <td style={{ maxWidth: 160, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                                        {l.notes || <span style={{ color: "#2d3748" }}>—</span>}
                                    </td>
                                    <td style={{ fontSize: 12 }}>{formatDate(l.created_at)}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
        </div>
    );
}
