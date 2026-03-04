/**
 * ListingModal.jsx — Neobrutalist full-detail modal for a single listing.
 * Opens when the user clicks any row in ListingsPanel.
 */
import React, { useEffect } from "react";

const STATUS_COLOR = {
    vacant: { bg: "#c6ffd4", label: "Vacant" },
    available: { bg: "#c6ffd4", label: "Available" },
    occupied: { bg: "#ffcc00", label: "Occupied" },
    sold: { bg: "#ffb3b3", label: "Sold" },
    rented: { bg: "#b3f5ff", label: "Rented" },
};

export default function ListingModal({ listing, onClose }) {
    /* Close on Escape key */
    useEffect(() => {
        const handler = (e) => e.key === "Escape" && onClose();
        window.addEventListener("keydown", handler);
        return () => window.removeEventListener("keydown", handler);
    }, [onClose]);

    if (!listing) return null;

    const statusKey = listing.status?.toLowerCase();
    const statusInfo = STATUS_COLOR[statusKey] || { bg: "#d8b4fe", label: listing.status };

    const formatDate = (iso) => {
        if (!iso) return "—";
        return new Date(iso).toLocaleDateString("en-IN", {
            day: "2-digit", month: "long", year: "numeric",
        });
    };

    const Field = ({ label, value, mono = false, accent = false }) => (
        <div style={{
            padding: "14px 16px",
            background: accent ? "#fff9d6" : "var(--surface)",
            border: "var(--border)",
            borderRadius: "var(--radius)",
            boxShadow: "3px 3px 0px var(--black)",
        }}>
            <p style={{
                fontSize: 12, fontWeight: 800,
                letterSpacing: "0.12em", textTransform: "uppercase",
                color: "var(--text-muted)", marginBottom: 6,
            }}>
                {label}
            </p>
            <p style={{
                fontSize: 15, fontWeight: 700,
                fontFamily: mono ? "'JetBrains Mono', monospace" : "inherit",
                color: "var(--black)",
                wordBreak: "break-word",
            }}>
                {value || "—"}
            </p>
        </div>
    );

    return (
        /* Backdrop */
        <div
            onClick={onClose}
            style={{
                position: "fixed", inset: 0, zIndex: 1000,
                background: "rgba(10,10,10,0.55)",
                display: "flex", alignItems: "center", justifyContent: "center",
                padding: "20px",
                animation: "fade-up 0.2s ease forwards",
            }}
        >
            {/* Modal panel — stop propagation so clicking inside doesn't close */}
            <div
                onClick={(e) => e.stopPropagation()}
                style={{
                    background: "var(--surface)",
                    border: "var(--border)",
                    borderRadius: "var(--radius)",
                    boxShadow: "10px 10px 0px var(--black)",
                    width: "100%",
                    maxWidth: 540,
                    maxHeight: "90vh",
                    overflowY: "auto",
                    animation: "slide-in 0.2s ease forwards",
                }}
            >
                {/* ── Modal header ──────────────────────────────────────── */}
                <div style={{
                    padding: "20px 24px 18px",
                    borderBottom: "var(--border)",
                    display: "flex",
                    alignItems: "flex-start",
                    justifyContent: "space-between",
                    gap: 12,
                    background: "#f5f0e8",
                }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                        {/* ID badge */}
                        {listing.listing_id && (
                            <span className="listing-id-badge" style={{ fontSize: 14, padding: "5px 12px" }}>
                                {listing.listing_id}
                            </span>
                        )}
                        <div>
                            <h2 style={{
                                fontSize: 20, fontWeight: 800,
                                letterSpacing: "-0.02em", lineHeight: 1.1,
                                color: "var(--black)",
                            }}>
                                {listing.name}
                            </h2>
                            {/* Status inline */}
                            <span style={{
                                display: "inline-block",
                                marginTop: 6,
                                padding: "3px 10px",
                                background: statusInfo.bg,
                                border: "2px solid var(--black)",
                                borderRadius: "var(--radius)",
                                boxShadow: "2px 2px 0px var(--black)",
                                fontSize: 11,
                                fontWeight: 800,
                                letterSpacing: "0.08em",
                                textTransform: "uppercase",
                            }}>
                                {statusInfo.label}
                            </span>
                        </div>
                    </div>

                    {/* Close button */}
                    <button
                        onClick={onClose}
                        id="modal-close-btn"
                        style={{
                            width: 38, height: 38,
                            border: "var(--border)",
                            borderRadius: "var(--radius)",
                            background: "#ff3f3f",
                            color: "#fff",
                            fontWeight: 900,
                            fontSize: 18,
                            cursor: "pointer",
                            boxShadow: "3px 3px 0px var(--black)",
                            display: "flex", alignItems: "center", justifyContent: "center",
                            flexShrink: 0,
                            transition: "var(--transition)",
                        }}
                        onMouseEnter={e => { e.currentTarget.style.transform = "translate(-2px,-2px)"; e.currentTarget.style.boxShadow = "5px 5px 0px var(--black)"; }}
                        onMouseLeave={e => { e.currentTarget.style.transform = ""; e.currentTarget.style.boxShadow = "3px 3px 0px var(--black)"; }}
                    >
                        ✕
                    </button>
                </div>

                {/* ── Fields grid ───────────────────────────────────────── */}
                <div style={{ padding: "24px", display: "grid", gap: 14 }}>
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
                        <Field label="Price" value={listing.price} mono accent />
                        <Field label="Size" value={listing.size} />
                    </div>


                    {listing.notes && (
                        <Field label="Notes" value={listing.notes} />
                    )}

                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
                        <Field label="Created" value={formatDate(listing.created_at)} />
                        <Field label="Updated" value={formatDate(listing.updated_at)} />
                    </div>
                </div>

                {/* ── Voice hint footer ──────────────────────────────────── */}
                <div style={{
                    margin: "0 24px 24px",
                    padding: "12px 16px",
                    background: "#c6ffd4",
                    border: "var(--border)",
                    borderRadius: "var(--radius)",
                    boxShadow: "3px 3px 0px var(--black)",
                    fontSize: 13,
                    fontWeight: 600,
                    color: "var(--black)",
                }}>
                    🎙 Say{" "}
                    <span style={{ fontFamily: "'JetBrains Mono', monospace", fontWeight: 800 }}>
                        "Update {listing.listing_id}"
                    </span>{" "}
                    or{" "}
                    <span style={{ fontFamily: "'JetBrains Mono', monospace", fontWeight: 800 }}>
                        "Delete {listing.listing_id}"
                    </span>{" "}
                    to modify this listing.
                </div>
            </div>
        </div>
    );
}
