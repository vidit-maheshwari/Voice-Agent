/**
 * ListingsPanel.jsx — Neobrutalist real estate listings table.
 * Click any row to open a detail modal.
 */
import React, { useState } from "react";
import ListingModal from "./ListingModal";

const STATUS_BADGE = {
    vacant: "badge-green",
    available: "badge-green",
    occupied: "badge-amber",
    sold: "badge-red",
    rented: "badge-cyan",
};

function EmptyState() {
    return (
        <div className="empty-state">
            <div className="empty-icon">🏠</div>
            <p className="empty-title">No listings yet</p>
            <p className="empty-subtitle">Speak a command to create your first listing.</p>
        </div>
    );
}

export default function ListingsPanel({ listings }) {
    const [selectedId, setSelectedId] = useState(null);

    // Find the current object from the list to avoid stale modal data
    const selected = listings.find(l => (l._id || l.listing_id) === selectedId);

    const formatDate = (iso) => {
        if (!iso) return "—";
        return new Date(iso).toLocaleDateString("en-IN", {
            day: "2-digit", month: "short", year: "numeric",
        });
    };

    return (
        <>
            <div className="neo-card" style={{ overflow: "hidden" }}>
                {/* Header */}
                <div className="listings-header">
                    <div>
                        <h2 className="listings-title">Active Listings</h2>
                        <p className="listings-count">
                            {listings.length} listing{listings.length !== 1 ? "s" : ""} · click any row for details
                        </p>
                    </div>
                    <div className="live-badge">
                        <div className="live-dot" />
                        LIVE
                    </div>
                </div>

                {/* ID tip — only when listings exist */}
                {listings.length > 0 && (
                    <div className="id-callout">
                        <span>💡</span>
                        <span>
                            Say the <strong>ID</strong> to update or delete — e.g.{" "}
                            <em style={{ fontFamily: "'JetBrains Mono', monospace" }}>"Update L001 to 8 crore"</em>
                        </span>
                    </div>
                )}

                {/* Table / empty */}
                {listings.length === 0 ? (
                    <EmptyState />
                ) : (
                    <div className="scrollable">
                        <table className="listing-table">
                            <thead>
                                <tr>
                                    <th>ID</th>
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
                                    <tr
                                        key={l._id || idx}
                                        className="fade-up listing-row"
                                        onClick={() => setSelectedId(l._id || l.listing_id)}
                                        title="Click to view details"
                                        style={{ cursor: "pointer" }}
                                    >
                                        <td>
                                            {l.listing_id ? (
                                                <span
                                                    className="listing-id-badge"
                                                    title={`Say "${l.listing_id}" to update or delete`}
                                                >
                                                    {l.listing_id}
                                                </span>
                                            ) : (
                                                <span style={{ color: "var(--text-muted)" }}>—</span>
                                            )}
                                        </td>
                                        <td>
                                            <span style={{ fontWeight: 700 }}>{l.name}</span>
                                        </td>
                                        <td>
                                            <span style={{
                                                fontFamily: "'JetBrains Mono', monospace",
                                                fontWeight: 700,
                                            }}>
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
                                        <td style={{
                                            maxWidth: 160, overflow: "hidden",
                                            textOverflow: "ellipsis", whiteSpace: "nowrap",
                                            color: "var(--text-muted)",
                                        }}>
                                            {l.notes || "—"}
                                        </td>
                                        <td style={{ fontSize: 12, color: "var(--text-muted)" }}>
                                            {formatDate(l.created_at)}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>

            {/* Detail modal — rendered outside the card via portal-like sibling */}
            {selected && (
                <ListingModal
                    listing={selected}
                    onClose={() => setSelectedId(null)}
                />
            )}
        </>
    );
}
