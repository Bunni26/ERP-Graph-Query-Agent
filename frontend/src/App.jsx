import ChatPanel from "./components/ChatPanel";
import GraphControls from "./components/GraphControls";
import GraphSkeleton from "./components/GraphSkeleton";
import GraphViewer from "./components/GraphViewer";
import { useQuery } from "./hooks/useQuery";


const styles = {
  app: {
    height: "100vh",
    display: "flex",
    flexDirection: "row",
    background: "#0d0d1a",
    fontFamily: "'Segoe UI', sans-serif",
  },
  leftPane: {
    width: 380,
    height: "100%",
    flexShrink: 0,
    background: "#fff",
  },
  rightPane: {
    flex: 1,
    height: "100%",
    position: "relative",
    minWidth: 0,
  },
  loading: {
    height: "100%",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    color: "#fff",
    fontSize: 16,
  },
  refreshButton: {
    position: "absolute",
    top: 12,
    right: 14,
    zIndex: 5,
    border: "1px solid rgba(255,255,255,0.3)",
    background: "rgba(255,255,255,0.08)",
    color: "#fff",
    borderRadius: 8,
    padding: "6px 10px",
    cursor: "pointer",
    fontSize: 12,
  },
  loadMoreButton: {
    position: "absolute",
    right: 14,
    bottom: 12,
    zIndex: 6,
    border: "1px solid rgba(148,163,184,0.5)",
    background: "rgba(15,23,42,0.8)",
    color: "#e2e8f0",
    borderRadius: 8,
    padding: "6px 10px",
    cursor: "pointer",
    fontSize: 12,
  },
  error: {
    position: "absolute",
    left: 14,
    top: 12,
    zIndex: 5,
    fontSize: 12,
    color: "#fecaca",
    background: "rgba(127,29,29,0.55)",
    border: "1px solid rgba(248,113,113,0.4)",
    borderRadius: 8,
    padding: "6px 10px",
    maxWidth: "55%",
    whiteSpace: "nowrap",
    overflow: "hidden",
    textOverflow: "ellipsis",
  },
};


export default function App() {
  const {
    graphData,
    highlightedIds,
    selectedNode,
    setSelectedNode,
    isGraphLoading,
    isAppending,
    error,
    handleQueryResult,
    refreshGraph,
    graphMeta,
    filters,
    updateFilters,
    applyFilters,
    loadMoreGraph,
    layoutMode,
    setLayoutMode,
    clusterMode,
    setClusterMode,
  } = useQuery();

  return (
    <div style={styles.app}>
      <div style={styles.leftPane}>
        <ChatPanel onQueryResult={handleQueryResult} />
      </div>

      <div style={styles.rightPane}>
        <GraphControls
          filters={filters}
          updateFilters={updateFilters}
          applyFilters={applyFilters}
          layoutMode={layoutMode}
          setLayoutMode={setLayoutMode}
          clusterMode={clusterMode}
          setClusterMode={setClusterMode}
          isBusy={isGraphLoading}
        />
        <button type="button" style={styles.refreshButton} onClick={() => void refreshGraph()}>
          ↻ Refresh
        </button>
        {error ? <div style={styles.error}>{error}</div> : null}
        {isGraphLoading ? (
          <GraphSkeleton />
        ) : (
          <GraphViewer
            graphData={graphData}
            highlightedIds={highlightedIds}
            selectedNode={selectedNode}
            onSelectNode={setSelectedNode}
            layoutMode={layoutMode}
            clusterMode={clusterMode}
          />
        )}
        {graphMeta?.has_more ? (
          <button type="button" style={styles.loadMoreButton} onClick={() => void loadMoreGraph()} disabled={isAppending}>
            {isAppending ? "Loading..." : "Load More Nodes"}
          </button>
        ) : null}
      </div>
    </div>
  );
}
