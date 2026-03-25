import { useCallback, useEffect, useRef, useState } from "react";

import { getFullGraph } from "../api/client";


const EMPTY_GRAPH = { nodes: [], links: [] };
const ELEMENT_ID_PATTERN = /^\d+:[0-9a-zA-Z-]+:\d+$/;


const mergeGraphData = (currentGraph, incomingGraph) => {
  const nodeMap = new Map((currentGraph?.nodes || []).map((node) => [String(node.id), node]));
  const linkMap = new Map(
    (currentGraph?.links || []).map((link) => [
      `${String(link.source)}|${String(link.target)}|${String(link.type || "")}`,
      link,
    ]),
  );

  for (const node of incomingGraph?.nodes || []) {
    const nodeId = String(node.id);
    if (!nodeMap.has(nodeId)) {
      nodeMap.set(nodeId, node);
    }
  }

  for (const link of incomingGraph?.links || []) {
    const linkKey = `${String(link.source)}|${String(link.target)}|${String(link.type || "")}`;
    if (!linkMap.has(linkKey)) {
      linkMap.set(linkKey, link);
    }
  }

  return {
    nodes: Array.from(nodeMap.values()),
    links: Array.from(linkMap.values()),
  };
};


const collectHighlightedIds = (rows) => {
  const ids = new Set();

  for (const row of rows || []) {
    if (!row || typeof row !== "object") {
      continue;
    }

    for (const value of Object.values(row)) {
      if (value && typeof value === "object" && "id" in value && value.id != null) {
        ids.add(String(value.id));
        continue;
      }

      if (typeof value === "string" && ELEMENT_ID_PATTERN.test(value)) {
        ids.add(value);
      }
    }
  }

  return ids;
};


const extractGraphFragment = (rows) => {
  const nodes = [];
  const links = [];

  for (const row of rows || []) {
    if (!row || typeof row !== "object") {
      continue;
    }
    for (const value of Object.values(row)) {
      if (value && typeof value === "object") {
        const hasNodeShape =
          Object.prototype.hasOwnProperty.call(value, "id") &&
          Object.prototype.hasOwnProperty.call(value, "label") &&
          Object.prototype.hasOwnProperty.call(value, "properties");
        const hasLinkShape =
          Object.prototype.hasOwnProperty.call(value, "source") &&
          Object.prototype.hasOwnProperty.call(value, "target");

        if (hasNodeShape) {
          nodes.push(value);
        } else if (hasLinkShape) {
          links.push(value);
        }
      }
    }
  }

  return { nodes, links };
};


export function useQuery() {
  const [graphData, setGraphData] = useState(EMPTY_GRAPH);
  const [highlightedIds, setHighlightedIds] = useState(new Set());
  const [selectedNode, setSelectedNode] = useState(null);
  const [isGraphLoading, setIsGraphLoading] = useState(false);
  const [isAppending, setIsAppending] = useState(false);
  const [error, setError] = useState(null);
  const [graphMeta, setGraphMeta] = useState({ has_more: false, limit: 400, offset: 0 });
  const [filters, setFilters] = useState({
    payment_status: "",
    date_from: "",
    date_to: "",
    min_amount: "",
    search: "",
    high_value_only: false,
    high_value_threshold: 1000,
  });
  const [layoutMode, setLayoutMode] = useState("force");
  const [clusterMode, setClusterMode] = useState("none");
  const highlightTimeoutRef = useRef(null);

  const buildParams = useCallback(
    (offset = 0) => {
      const minAmountFromFilters = filters.min_amount ? Number(filters.min_amount) : undefined;
      const minAmount = filters.high_value_only
        ? Math.max(minAmountFromFilters || 0, filters.high_value_threshold)
        : minAmountFromFilters;

      return {
        payment_status: filters.payment_status || undefined,
        date_from: filters.date_from || undefined,
        date_to: filters.date_to || undefined,
        min_amount: Number.isFinite(minAmount) ? minAmount : undefined,
        search: filters.search || undefined,
        limit: 500,
        offset,
      };
    },
    [filters],
  );

  const loadFullGraph = useCallback(async (offset = 0) => {
    if (offset === 0) {
      setIsGraphLoading(true);
    } else {
      setIsAppending(true);
    }
    setError(null);
    try {
      const data = await getFullGraph(buildParams(offset));
      const incoming = {
        nodes: data?.nodes || [],
        links: data?.links || [],
      };
      setGraphMeta(data?.meta || { has_more: false, limit: 500, offset });
      setGraphData((current) => (offset > 0 ? mergeGraphData(current, incoming) : incoming));
    } catch (loadError) {
      setError(loadError?.message || "Failed to load graph data.");
    } finally {
      if (offset === 0) {
        setIsGraphLoading(false);
      } else {
        setIsAppending(false);
      }
    }
  }, [buildParams]);

  useEffect(() => {
    void loadFullGraph();
  }, [loadFullGraph]);

  useEffect(() => {
    return () => {
      if (highlightTimeoutRef.current) {
        clearTimeout(highlightTimeoutRef.current);
      }
    };
  }, []);

  const handleQueryResult = useCallback((queryResult) => {
    const rows = queryResult?.result || [];
    const extractedIds = collectHighlightedIds(rows);
    const graphFragment = extractGraphFragment(rows);

    if (extractedIds.size > 0) {
      setHighlightedIds(extractedIds);
      if (highlightTimeoutRef.current) {
        clearTimeout(highlightTimeoutRef.current);
      }
      highlightTimeoutRef.current = setTimeout(() => {
        setHighlightedIds(new Set());
      }, 5000);
    }

    if (graphFragment.nodes.length > 0 || graphFragment.links.length > 0) {
      setGraphData((current) => mergeGraphData(current, graphFragment));
    }
  }, []);

  const updateFilters = useCallback((next) => {
    setFilters((prev) => ({ ...prev, ...next }));
  }, []);

  const applyFilters = useCallback(async () => {
    setSelectedNode(null);
    await loadFullGraph(0);
  }, [loadFullGraph]);

  const loadMoreGraph = useCallback(async () => {
    if (!graphMeta?.has_more || isAppending) {
      return;
    }
    const nextOffset = Number(graphMeta.offset || 0) + Number(graphMeta.limit || 500);
    await loadFullGraph(nextOffset);
  }, [graphMeta, isAppending, loadFullGraph]);

  return {
    graphData,
    highlightedIds,
    selectedNode,
    setSelectedNode,
    isGraphLoading,
    isAppending,
    error,
    handleQueryResult,
    refreshGraph: () => loadFullGraph(0),
    graphMeta,
    filters,
    updateFilters,
    applyFilters,
    loadMoreGraph,
    layoutMode,
    setLayoutMode,
    clusterMode,
    setClusterMode,
  };
}
