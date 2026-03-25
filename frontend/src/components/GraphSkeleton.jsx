const styles = {
  container: {
    height: "100%",
    width: "100%",
    display: "grid",
    placeItems: "center",
    background: "#0d0d1a",
    color: "#cbd5e1",
  },
  box: {
    width: "70%",
    maxWidth: 520,
    border: "1px solid rgba(148,163,184,0.35)",
    borderRadius: 12,
    background: "rgba(15,23,42,0.55)",
    padding: 16,
  },
  bar: {
    height: 10,
    borderRadius: 999,
    background: "linear-gradient(90deg, rgba(148,163,184,0.2), rgba(148,163,184,0.45), rgba(148,163,184,0.2))",
    marginBottom: 10,
  },
};

export default function GraphSkeleton() {
  return (
    <div style={styles.container}>
      <div style={styles.box}>
        <div style={{ ...styles.bar, width: "72%" }} />
        <div style={{ ...styles.bar, width: "56%" }} />
        <div style={{ ...styles.bar, width: "84%" }} />
      </div>
    </div>
  );
}
