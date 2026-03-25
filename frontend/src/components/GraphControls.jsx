const styles = {
  container: {
    position: "absolute",
    left: 14,
    top: 12,
    zIndex: 6,
    display: "flex",
    flexWrap: "wrap",
    gap: 8,
    maxWidth: "72%",
    background: "rgba(15, 23, 42, 0.72)",
    border: "1px solid rgba(148, 163, 184, 0.45)",
    borderRadius: 12,
    padding: 10,
    backdropFilter: "blur(8px)",
  },
  control: {
    borderRadius: 8,
    border: "1px solid rgba(148, 163, 184, 0.45)",
    background: "rgba(15, 23, 42, 0.9)",
    color: "#e2e8f0",
    fontSize: 12,
    padding: "6px 8px",
    minHeight: 30,
  },
  button: {
    borderRadius: 8,
    border: "1px solid rgba(96, 165, 250, 0.7)",
    background: "rgba(37, 99, 235, 0.32)",
    color: "#e2e8f0",
    fontSize: 12,
    padding: "6px 10px",
    cursor: "pointer",
  },
  label: {
    display: "inline-flex",
    alignItems: "center",
    gap: 6,
    color: "#e2e8f0",
    fontSize: 12,
    padding: "0 4px",
  },
};

export default function GraphControls({
  filters,
  updateFilters,
  applyFilters,
  layoutMode,
  setLayoutMode,
  clusterMode,
  setClusterMode,
  isBusy = false,
}) {
  return (
    <div style={styles.container}>
      <input
        style={{ ...styles.control, minWidth: 180 }}
        placeholder="Search Order/Customer ID"
        value={filters.search}
        onChange={(event) => updateFilters({ search: event.target.value })}
      />

      <select
        style={styles.control}
        value={filters.payment_status}
        onChange={(event) => updateFilters({ payment_status: event.target.value })}
      >
        <option value="">All Payments</option>
        <option value="PENDING">Pending</option>
        <option value="COMPLETED">Completed</option>
      </select>

      <input
        style={styles.control}
        type="date"
        value={filters.date_from}
        onChange={(event) => updateFilters({ date_from: event.target.value })}
      />
      <input
        style={styles.control}
        type="date"
        value={filters.date_to}
        onChange={(event) => updateFilters({ date_to: event.target.value })}
      />

      <input
        style={{ ...styles.control, width: 120 }}
        type="number"
        min="0"
        step="1"
        value={filters.min_amount}
        onChange={(event) => updateFilters({ min_amount: event.target.value })}
        placeholder="Min amount"
      />

      <label style={styles.label}>
        <input
          type="checkbox"
          checked={filters.high_value_only}
          onChange={(event) => updateFilters({ high_value_only: event.target.checked })}
        />
        High value
      </label>

      <select style={styles.control} value={layoutMode} onChange={(e) => setLayoutMode(e.target.value)}>
        <option value="force">Force Layout</option>
        <option value="hierarchy">Hierarchy Layout</option>
      </select>

      <select style={styles.control} value={clusterMode} onChange={(e) => setClusterMode(e.target.value)}>
        <option value="none">No Grouping</option>
        <option value="customer">Group by Customer</option>
        <option value="payment-status">Group by Payment Status</option>
      </select>

      <button type="button" style={styles.button} onClick={() => void applyFilters()} disabled={isBusy}>
        Apply Filters
      </button>
    </div>
  );
}
