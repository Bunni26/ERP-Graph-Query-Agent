import ForceGraph2D from "react-force-graph-2d";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import NodeDetailPanel from "./NodeDetailPanel";

const NODE_COLOR_MAP = {
  Customer: "#4A90D9",
  Order: "#E67E22",
  Product: "#27AE60",
  Delivery: "#8E44AD",
  Invoice: "#E74C3C",
  Payment: "#2ECC71",
  DocumentFlow: "#95A5A6",
  Cluster: "#38bdf8",
  default: "#BDC3C7",
};

const styles = {
  container: { position: "relative", display: "flex", flexDirection: "column", height: "100%", background: "#0d0d1a", overflow: "hidden" },
  topBar: { padding: "8px 16px", background: "rgba(255,255,255,0.05)", color: "#fff", display: "flex", alignItems: "center", justifyContent: "space-between", borderBottom: "1px solid rgba(255,255,255,0.08)" },
  title: { fontWeight: 700, fontSize: 16 },
  counts: { fontSize: 12, opacity: 0.85 },
  legend: { display: "flex", gap: 12, flexWrap: "wrap", padding: "10px 16px", borderBottom: "1px solid rgba(255,255,255,0.08)", background: "rgba(255,255,255,0.03)" },
  legendItem: { display: "inline-flex", alignItems: "center", gap: 6, color: "#d1d5db", fontSize: 12 },
  legendDot: { width: 10, height: 10, borderRadius: "50%", display: "inline-block" },
  graphArea: { position: "relative", flex: 1, minHeight: 320 },
  emptyState: { flex: 1, display: "flex", alignItems: "center", justifyContent: "center", color: "#fff", fontSize: 15, textAlign: "center", padding: 24 },
  focusToggle: {
    position: "absolute",
    left: 12,
    bottom: 12,
    zIndex: 6,
    border: "1px solid rgba(148,163,184,0.5)",
    background: "rgba(15,23,42,0.72)",
    color: "#e2e8f0",
    borderRadius: 8,
    padding: "6px 10px",
    fontSize: 12,
    cursor: "pointer",
  },
};

const getNodeId = (nodeLike) => String(nodeLike?.id || nodeLike);

const buildClusterKey = (node, mode) => {
  const props = node.properties || {};
  if (mode === "customer") {
    return String(props.customer_id || (node.label === "Customer" ? props.customer_id || props.name || node.id : "UNASSIGNED"));
  }
  if (mode === "payment-status") {
    return node.label === "Payment" ? String(props.status || "UNKNOWN").toUpperCase() : "OTHER";
  }
  return null;
};

const aggregateGraphByCluster = (graphData, clusterMode) => {
  if (clusterMode === "none") return graphData;
  const groups = new Map();
  for (const node of graphData.nodes || []) {
    const key = buildClusterKey(node, clusterMode);
    if (!key) continue;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(node);
  }
  const clusterNodes = Array.from(groups.entries()).map(([key, members]) => ({
    id: `cluster:${clusterMode}:${key}`,
    label: "Cluster",
    properties: { cluster_key: key, member_count: members.length, cluster_mode: clusterMode },
  }));
  const keyByNode = new Map();
  for (const [key, members] of groups.entries()) {
    for (const member of members) keyByNode.set(String(member.id), key);
  }
  const linkCounts = new Map();
  for (const link of graphData.links || []) {
    const src = keyByNode.get(getNodeId(link.source));
    const tgt = keyByNode.get(getNodeId(link.target));
    if (!src || !tgt) continue;
    const lk = `${src}|${tgt}|${link.type || "RELATED"}`;
    linkCounts.set(lk, (linkCounts.get(lk) || 0) + 1);
  }
  const clusterLinks = Array.from(linkCounts.entries()).map(([key, count]) => {
    const [source, target, type] = key.split("|");
    return {
      source: `cluster:${clusterMode}:${source}`,
      target: `cluster:${clusterMode}:${target}`,
      type: `${type} (${count})`,
    };
  });
  return { nodes: clusterNodes, links: clusterLinks };
};

const filterToNeighborhood = (graph, selectedNode) => {
  if (!selectedNode) return graph;
  const selectedId = String(selectedNode.id);
  const ids = new Set([selectedId]);
  for (const link of graph.links || []) {
    const source = getNodeId(link.source);
    const target = getNodeId(link.target);
    if (source === selectedId || target === selectedId) {
      ids.add(source);
      ids.add(target);
    }
  }
  return {
    nodes: (graph.nodes || []).filter((node) => ids.has(String(node.id))),
    links: (graph.links || []).filter((link) => ids.has(getNodeId(link.source)) && ids.has(getNodeId(link.target))),
  };
};

export default function GraphViewer({
  graphData,
  highlightedIds = new Set(),
  layoutMode = "force",
  clusterMode = "none",
  selectedNode,
  onSelectNode,
}) {
  const graphRef = useRef();
  const containerRef = useRef(null);
  const [size, setSize] = useState({ width: 800, height: 600 });
  const [focusConnected, setFocusConnected] = useState(true);

  const preparedGraph = useMemo(() => {
    const base = {
      nodes: (graphData?.nodes || []).map((node) => ({
        ...node,
        color: NODE_COLOR_MAP[node.label] || NODE_COLOR_MAP.default,
      })),
      links: (graphData?.links || []).map((link) => ({ ...link })),
    };
    const grouped = aggregateGraphByCluster(base, clusterMode);
    return focusConnected ? filterToNeighborhood(grouped, selectedNode) : grouped;
  }, [graphData, clusterMode, focusConnected, selectedNode]);

  useEffect(() => {
    if (!containerRef.current) return undefined;
    const update = () => {
      const { clientWidth, clientHeight } = containerRef.current || {};
      setSize({ width: clientWidth || 800, height: clientHeight || 600 });
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(containerRef.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!graphRef.current) return;
    graphRef.current.d3Force("charge").strength(-130);
    graphRef.current.d3Force("link").distance(clusterMode === "none" ? 80 : 110);
    graphRef.current.d3Force("center").strength(0.05);
  }, [preparedGraph, clusterMode]);

  const handleNodeClick = useCallback(
    (node) => {
      onSelectNode?.(node);
      if (graphRef.current) {
        graphRef.current.centerAt(node.x || 0, node.y || 0, 500);
        graphRef.current.zoom(2.2, 500);
      }
    },
    [onSelectNode],
  );

  const hasData = preparedGraph.nodes.length > 0;
  const dagMode = layoutMode === "hierarchy" ? "radialout" : null;

  return (
    <div style={styles.container}>
      <div style={styles.topBar}>
        <div style={styles.title}>Graph Explorer</div>
        <div style={styles.counts}>{`${preparedGraph.nodes.length} nodes • ${preparedGraph.links.length} links`}</div>
      </div>

      <div style={styles.legend}>
        {Object.entries(NODE_COLOR_MAP)
          .filter(([label]) => label !== "default")
          .map(([label, color]) => (
            <span key={label} style={styles.legendItem}>
              <span style={{ ...styles.legendDot, background: color }} />
              {label}
            </span>
          ))}
      </div>

      <div ref={containerRef} style={styles.graphArea}>
        {!hasData ? (
          <div style={styles.emptyState}>No graph data. Ask a question or apply different filters.</div>
        ) : (
          <ForceGraph2D
            ref={graphRef}
            graphData={preparedGraph}
            width={size.width}
            height={size.height}
            backgroundColor="#0d0d1a"
            d3AlphaDecay={0.02}
            d3VelocityDecay={0.3}
            dagMode={dagMode}
            onDagError={() => {}}
            nodeLabel={(node) => `${node.label}: ${node.properties?.name || node.properties?.order_id || node.properties?.cluster_key || node.id}`}
            nodeColor={(node) => (highlightedIds.has(String(node.id)) ? "#FFD700" : node.color)}
            nodeVal={(node) => {
              if (node.label === "Cluster") return Math.max(8, Math.min(26, (node.properties?.member_count || 1) / 2));
              const sizeMap = { Customer: 8, Order: 5, Invoice: 5, Payment: 4, Delivery: 4, Product: 3, DocumentFlow: 2 };
              return sizeMap[node.label] || 4;
            }}
            linkColor={(link) => {
              if (!selectedNode) return "rgba(255,255,255,0.22)";
              const selectedId = String(selectedNode.id);
              const src = getNodeId(link.source);
              const tgt = getNodeId(link.target);
              return src === selectedId || tgt === selectedId ? "rgba(96,165,250,0.9)" : "rgba(255,255,255,0.1)";
            }}
            linkWidth={(link) => {
              if (!selectedNode) return 1.2;
              const selectedId = String(selectedNode.id);
              const src = getNodeId(link.source);
              const tgt = getNodeId(link.target);
              return src === selectedId || tgt === selectedId ? 2.8 : 0.8;
            }}
            linkDirectionalArrowLength={6}
            linkDirectionalArrowRelPos={1}
            linkLabel={(link) => link.type}
            onNodeClick={handleNodeClick}
            cooldownTicks={350}
            enableNodeDrag
            enablePanInteraction
            enableZoomInteraction
          />
        )}

        <button type="button" style={styles.focusToggle} onClick={() => setFocusConnected((v) => !v)}>
          {focusConnected ? "Show Full Graph" : "Focus Connected Subgraph"}
        </button>

        {selectedNode ? <NodeDetailPanel node={selectedNode} graphData={preparedGraph} onClose={() => onSelectNode?.(null)} /> : null}
      </div>
    </div>
  );
}
