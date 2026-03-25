import { useMemo, useState } from "react";

const TAB_SUMMARY = "summary";
const TAB_RELATIONSHIPS = "relationships";
const TAB_TIMELINE = "timeline";

const styles = {
  panel: {
    position: "absolute",
    right: 0,
    top: 0,
    width: 320,
    height: "100%",
    background: "rgba(13,13,26,0.96)",
    color: "#e5e7eb",
    borderLeft: "1px solid rgba(255,255,255,0.14)",
    zIndex: 8,
    display: "flex",
    flexDirection: "column",
  },
  header: {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    padding: "12px 14px",
    borderBottom: "1px solid rgba(255,255,255,0.08)",
  },
  title: { margin: 0, fontSize: 16, fontWeight: 700 },
  close: {
    border: "none",
    background: "transparent",
    color: "#fff",
    fontSize: 20,
    lineHeight: 1,
    cursor: "pointer",
  },
  tabs: {
    display: "grid",
    gridTemplateColumns: "1fr 1fr 1fr",
    gap: 6,
    padding: 10,
    borderBottom: "1px solid rgba(255,255,255,0.08)",
  },
  tab: {
    border: "1px solid rgba(148,163,184,0.4)",
    background: "rgba(15,23,42,0.6)",
    color: "#e2e8f0",
    borderRadius: 8,
    padding: "6px 8px",
    fontSize: 12,
    cursor: "pointer",
  },
  tabActive: {
    background: "rgba(37,99,235,0.4)",
    borderColor: "rgba(96,165,250,0.8)",
  },
  body: { padding: 12, overflowY: "auto", fontSize: 12, lineHeight: 1.5 },
  card: {
    border: "1px solid rgba(148,163,184,0.35)",
    borderRadius: 10,
    padding: 10,
    marginBottom: 10,
    background: "rgba(15,23,42,0.45)",
  },
  key: { color: "#93c5fd" },
  value: { color: "#f8fafc", wordBreak: "break-word" },
  anomaly: {
    border: "1px solid rgba(248,113,113,0.5)",
    background: "rgba(127,29,29,0.32)",
    color: "#fecaca",
    borderRadius: 8,
    padding: "8px 10px",
    marginBottom: 8,
  },
};

const DATE_KEYS = new Set([
  "order_date",
  "payment_date",
  "invoice_date",
  "delivery_date",
  "due_date",
  "created_at",
  "updated_at",
  "ingested_at",
]);

const toDateText = (raw) => {
  if (raw == null || raw === "") return "-";
  const asString = String(raw);
  const maybeIso = asString.slice(0, 10);
  const date = new Date(asString);
  if (!Number.isNaN(date.getTime())) {
    return date.toLocaleString();
  }
  const shortDate = new Date(maybeIso);
  if (!Number.isNaN(shortDate.getTime())) {
    return shortDate.toLocaleDateString();
  }
  return asString;
};

const formatValue = (key, value) => {
  if (DATE_KEYS.has(key)) return toDateText(value);
  if (typeof value === "number") return value.toLocaleString();
  if (value == null || value === "") return "-";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
};

export default function NodeDetailPanel({ node, graphData, onClose }) {
  const [tab, setTab] = useState(TAB_SUMMARY);
  const relatedLinks = useMemo(() => {
    const nodeId = String(node?.id || "");
    return (graphData?.links || []).filter((link) => {
      const source = String(link.source?.id || link.source);
      const target = String(link.target?.id || link.target);
      return source === nodeId || target === nodeId;
    });
  }, [graphData, node?.id]);

  const anomalies = useMemo(() => {
    const list = [];
    const props = node?.properties || {};
    if (node?.label === "Payment" && String(props.status || "").toUpperCase() === "PENDING") {
      list.push("Payment is still pending.");
    }
    if (node?.label === "Invoice" && String(props.status || "").toUpperCase().includes("OVERDUE")) {
      list.push("Invoice is overdue.");
    }
    return list;
  }, [node]);

  const timelineItems = useMemo(() => {
    const props = node?.properties || {};
    const events = [
      { label: "Order", value: props.order_date || props.order_id },
      { label: "Invoice", value: props.invoice_date || props.invoice_id },
      { label: "Payment", value: props.payment_date || props.payment_id },
      { label: "Delivery", value: props.delivery_date || props.delivery_id },
    ].filter((item) => item.value);
    return events;
  }, [node]);

  return (
    <aside style={styles.panel}>
      <div style={styles.header}>
        <h3 style={styles.title}>{node?.label || "Node details"}</h3>
        <button type="button" style={styles.close} onClick={onClose} aria-label="Close details panel">
          ×
        </button>
      </div>

      <div style={styles.tabs}>
        <button
          type="button"
          style={{ ...styles.tab, ...(tab === TAB_SUMMARY ? styles.tabActive : {}) }}
          onClick={() => setTab(TAB_SUMMARY)}
        >
          Summary
        </button>
        <button
          type="button"
          style={{ ...styles.tab, ...(tab === TAB_RELATIONSHIPS ? styles.tabActive : {}) }}
          onClick={() => setTab(TAB_RELATIONSHIPS)}
        >
          Relationships
        </button>
        <button
          type="button"
          style={{ ...styles.tab, ...(tab === TAB_TIMELINE ? styles.tabActive : {}) }}
          onClick={() => setTab(TAB_TIMELINE)}
        >
          Timeline
        </button>
      </div>

      <div style={styles.body}>
        {anomalies.map((item) => (
          <div key={item} style={styles.anomaly}>
            {item}
          </div>
        ))}

        {tab === TAB_SUMMARY ? (
          <div style={styles.card}>
            {Object.entries(node?.properties || {}).map(([key, value]) => (
              <div key={key}>
                <span style={styles.key}>{key.replaceAll("_", " ")}:</span>{" "}
                <span style={styles.value}>{formatValue(key, value)}</span>
              </div>
            ))}
          </div>
        ) : null}

        {tab === TAB_RELATIONSHIPS ? (
          <div style={styles.card}>
            {relatedLinks.length === 0 ? (
              <div>No relationships found.</div>
            ) : (
              relatedLinks.map((link, index) => (
                <div key={`${link.type}-${index}`}>
                  {String(link.source?.id || link.source)} -[{link.type}]- {String(link.target?.id || link.target)}
                </div>
              ))
            )}
          </div>
        ) : null}

        {tab === TAB_TIMELINE ? (
          <div style={styles.card}>
            {timelineItems.length === 0 ? (
              <div>No timeline fields available for this node.</div>
            ) : (
              timelineItems.map((item) => (
                <div key={item.label}>
                  <span style={styles.key}>{item.label}:</span>{" "}
                  <span style={styles.value}>{formatValue(`${item.label.toLowerCase()}_date`, item.value)}</span>
                </div>
              ))
            )}
          </div>
        ) : null}
      </div>
    </aside>
  );
}
