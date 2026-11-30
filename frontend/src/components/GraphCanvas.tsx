import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDownUp,
  ArrowLeftRight,
  Download,
  Maximize2,
  XCircle,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import {
  buildLegendItems,
  formatRoleLabel,
  getNodeColor,
} from '../lib/colors';
import {
  getCytoscape,
  type Core,
  type ElementDefinition,
  type LayoutOptions,
  type StylesheetStyle,
} from '../lib/cytoscape';
import type {
  ColorMode,
  GraphEdge,
  GraphNode,
  LayoutMode,
} from '../types/graph';

interface GraphCanvasProps {
  repoName: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string | null) => void;
  focusRequest: { nodeId: string; seq: number } | null;
  layoutMode: LayoutMode;
  onLayoutModeChange: (mode: LayoutMode) => void;
  colorMode: ColorMode;
  onColorModeChange: (mode: ColorMode) => void;
}

interface TooltipState {
  node: GraphNode;
  x: number;
  y: number;
}

const CYTOSCAPE_STYLE: StylesheetStyle[] = [
  {
    selector: 'node',
    style: {
      'background-color': 'data(color)',
      'background-opacity': 0.92,
      'border-width': 1.5,
      'border-color': '#0f172a',
      'border-opacity': 0.9,
      width: 'data(size)',
      height: 'data(size)',
      label: 'data(label)',
      color: '#cbd5e1',
      'font-family': '"JetBrains Mono", ui-monospace, monospace',
      'font-size': 10,
      'font-weight': 500,
      'text-valign': 'bottom',
      'text-halign': 'center',
      'text-margin-y': 5,
      'text-background-color': '#090d16',
      'text-background-opacity': 0.78,
      'text-background-padding': '2px',
      'text-background-shape': 'roundrectangle',
      'text-max-width': '130px',
      'text-wrap': 'ellipsis',
      'min-zoomed-font-size': 7,
      'transition-property': 'opacity, border-color, border-width',
      'transition-duration': 150,
    },
  },
  {
    selector: 'edge',
    style: {
      width: 1.25,
      'line-color': '#334155',
      'target-arrow-color': '#475569',
      'target-arrow-shape': 'triangle',
      'arrow-scale': 0.75,
      'curve-style': 'bezier',
      opacity: 0.45,
      'transition-property': 'opacity, line-color, width',
      'transition-duration': 150,
    },
  },
  {
    selector: '.dimmed',
    style: {
      opacity: 0.14,
    },
  },
  {
    selector: 'node.selected-node',
    style: {
      'border-width': 3,
      'border-color': '#ffffff',
      'border-opacity': 1,
      color: '#ffffff',
      'font-weight': 700,
      'z-index': 30,
      opacity: 1,
    },
  },
  {
    selector: 'node.neighbor-in',
    style: {
      'border-width': 2.5,
      'border-color': '#10b981',
      'border-opacity': 1,
      color: '#d1fae5',
      'z-index': 20,
      opacity: 1,
    },
  },
  {
    selector: 'node.neighbor-out',
    style: {
      'border-width': 2.5,
      'border-color': '#f59e0b',
      'border-opacity': 1,
      color: '#fef3c7',
      'z-index': 20,
      opacity: 1,
    },
  },
  {
    selector: 'edge.edge-in',
    style: {
      width: 2.2,
      'line-color': '#10b981',
      'target-arrow-color': '#10b981',
      opacity: 0.95,
      'z-index': 15,
    },
  },
  {
    selector: 'edge.edge-out',
    style: {
      width: 2.2,
      'line-color': '#f59e0b',
      'target-arrow-color': '#f59e0b',
      opacity: 0.95,
      'z-index': 15,
    },
  },
];

function computeNodeSize(inDegree: number): number {
  const scaled = 22 + Math.log2(Math.max(0, inDegree) + 1) * 10;
  return Math.round(Math.min(62, Math.max(22, scaled)));
}

function applySelectionClasses(cy: Core, nodeId: string | null) {
  cy.batch(() => {
    cy.elements().removeClass(
      'selected-node neighbor-in neighbor-out edge-in edge-out dimmed',
    );
    if (!nodeId) return;

    const target = cy.getElementById(nodeId);
    if (target.empty()) return;

    const incomingEdges = target.incomers('edge');
    const incomingNodes = incomingEdges.sources();
    const outgoingEdges = target.outgoers('edge');
    const outgoingNodes = outgoingEdges.targets();

    cy.elements().addClass('dimmed');

    target.removeClass('dimmed').addClass('selected-node');
    incomingEdges.removeClass('dimmed').addClass('edge-in');
    incomingNodes.removeClass('dimmed').addClass('neighbor-in');
    outgoingEdges.removeClass('dimmed').addClass('edge-out');
    outgoingNodes.removeClass('dimmed').addClass('neighbor-out');
  });
}

export function GraphCanvas({
  repoName,
  nodes,
  edges,
  selectedNodeId,
  onSelectNode,
  focusRequest,
  layoutMode,
  onLayoutModeChange,
  colorMode,
  onColorModeChange,
}: GraphCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const onSelectNodeRef = useRef(onSelectNode);
  const selectedNodeIdRef = useRef(selectedNodeId);
  const colorModeRef = useRef(colorMode);
  const nodesMapRef = useRef<Map<string, GraphNode>>(new Map());

  const [dagreDir, setDagreDir] = useState<'LR' | 'TB'>('LR');
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);

  onSelectNodeRef.current = onSelectNode;
  selectedNodeIdRef.current = selectedNodeId;
  colorModeRef.current = colorMode;

  useEffect(() => {
    const map = new Map<string, GraphNode>();
    for (const n of nodes) map.set(n.id, n);
    nodesMapRef.current = map;
  }, [nodes]);

  const legendItems = useMemo(
    () => buildLegendItems(nodes, colorMode, 8),
    [nodes, colorMode],
  );

  // Structural signature so layout ONLY reruns when filtered elements or layout change
  const graphSignature = useMemo(() => {
    const nodeSig = nodes.map((n) => n.id).join('|');
    const edgeSig = edges.map((e) => e.id).join('|');
    return `${layoutMode}:${dagreDir}:${nodeSig}::${edgeSig}`;
  }, [nodes, edges, layoutMode, dagreDir]);

  // 1. Mount & destroy Cytoscape ONCE
  useEffect(() => {
    if (!containerRef.current) return;
    const cytoscape = getCytoscape();

    const cy = cytoscape({
      container: containerRef.current,
      elements: [],
      style: CYTOSCAPE_STYLE,
      minZoom: 0.12,
      maxZoom: 3.5,
      wheelSensitivity: 0.25,
      pixelRatio: 'auto',
    });

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id();
      onSelectNodeRef.current(id);
    });

    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        onSelectNodeRef.current(null);
      }
    });

    cy.on('mouseover', 'node', (evt) => {
      const id = evt.target.id();
      const meta = nodesMapRef.current.get(id);
      if (!meta) return;
      const pos = evt.renderedPosition;
      setTooltip({ node: meta, x: pos.x, y: pos.y });
      if (containerRef.current) {
        containerRef.current.style.cursor = 'pointer';
      }
    });

    cy.on('mouseout', 'node', () => {
      setTooltip(null);
      if (containerRef.current) {
        containerRef.current.style.cursor = 'grab';
      }
    });

    cy.on('pan zoom', () => {
      setTooltip(null);
    });

    cyRef.current = cy;

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, []);

  // 2. Rebuild elements & run layout ONLY when graphSignature changes
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const currentColorMode = colorModeRef.current;
    const nodeSet = new Set(nodes.map((n) => n.id));
    const elements: ElementDefinition[] = [
      ...nodes.map((n) => ({
        group: 'nodes' as const,
        data: {
          id: n.id,
          label: n.label,
          color: getNodeColor(n, currentColorMode),
          size: computeNodeSize(n.in_degree),
        },
      })),
      ...edges
        .filter((e) => nodeSet.has(e.source) && nodeSet.has(e.target))
        .map((e) => ({
          group: 'edges' as const,
          data: {
            id: e.id,
            source: e.source,
            target: e.target,
          },
        })),
    ];

    cy.batch(() => {
      cy.elements().remove();
      if (elements.length > 0) {
        cy.add(elements);
      }
    });

    if (nodes.length === 0) return;

    let layoutOptions: LayoutOptions;
    if (layoutMode === 'dagre') {
      layoutOptions = {
        name: 'dagre',
        rankDir: dagreDir,
        acyclicer: 'greedy',
        ranker: 'network-simplex',
        nodeSep: 42,
        rankSep: 90,
        animate: false,
      } as unknown as LayoutOptions;
    } else if (layoutMode === 'fcose') {
      layoutOptions = {
        name: 'fcose',
        quality: nodes.length > 250 ? 'draft' : 'default',
        randomize: true,
        nodeDimensionsIncludeLabels: true,
        idealEdgeLength: 110,
        animate: false,
      } as unknown as LayoutOptions;
    } else {
      layoutOptions = {
        name: 'concentric',
        concentric: (node: { degree: (includeLoops: boolean) => number }) =>
          node.degree(false),
        levelWidth: () => 2,
        minNodeSpacing: 28,
        animate: false,
      } as unknown as LayoutOptions;
    }

    const layout = cy.layout(layoutOptions);
    layout.run();
    cy.fit(undefined, 48);

    // Re-apply selection highlight if selected node is still visible
    if (selectedNodeIdRef.current) {
      applySelectionClasses(cy, selectedNodeIdRef.current);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graphSignature]);

  // 3. Imperatively update node colors when ONLY colorMode changes (NO layout rerun)
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    cy.batch(() => {
      cy.nodes().forEach((cyNode) => {
        const meta = nodesMapRef.current.get(cyNode.id());
        if (meta) {
          cyNode.data('color', getNodeColor(meta, colorMode));
        }
      });
    });
  }, [colorMode]);

  // 4. Imperatively update selection & neighborhood classes (NO layout rerun)
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    applySelectionClasses(cy, selectedNodeId);
  }, [selectedNodeId]);

  // 5. Smoothly center/pan onto a node when selected via sidebar/inspector
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || !focusRequest) return;
    const target = cy.getElementById(focusRequest.nodeId);
    if (target.empty()) return;

    cy.animate({
      center: { eles: target },
      zoom: Math.min(1.6, Math.max(cy.zoom(), 1.0)),
      duration: 280,
      easing: 'ease-out-cubic',
    });
  }, [focusRequest]);

  const handleZoomIn = () => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.animate({
      zoom: {
        level: Math.min(cy.maxZoom(), cy.zoom() * 1.28),
        renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
      },
      duration: 180,
    });
  };

  const handleZoomOut = () => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.animate({
      zoom: {
        level: Math.max(cy.minZoom(), cy.zoom() / 1.28),
        renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
      },
      duration: 180,
    });
  };

  const handleFit = () => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.animate({
      fit: { eles: cy.elements(), padding: 48 },
      duration: 220,
    });
  };

  const handleExportPng = () => {
    const cy = cyRef.current;
    if (!cy) return;
    const dataUrl = cy.png({ full: true, scale: 2, bg: '#090d16' });
    const link = document.createElement('a');
    link.href = dataUrl;
    const safeName = repoName.replace(/[^a-zA-Z0-9_-]/g, '_') || 'repo';
    link.download = `${safeName}-graph.png`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="bg-dot-grid relative flex-1 overflow-hidden">
      {/* Cytoscape Mount Container */}
      <div
        ref={containerRef}
        className="h-full w-full cursor-grab active:cursor-grabbing"
      />

      {/* Empty filter state */}
      {nodes.length === 0 && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="rounded-xl border border-slate-800 bg-[#0f1624]/90 px-5 py-4 text-center shadow-xl backdrop-blur">
            <p className="text-sm font-medium text-slate-200">
              No modules match the active filters
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Try clearing your search or enabling more languages and roles.
            </p>
          </div>
        </div>
      )}

      {/* Top-Left Floating Toolbar: Layout & Color Mode */}
      <div className="pointer-events-auto absolute left-3.5 top-3.5 z-10 flex flex-wrap items-center gap-2">
        {/* Layout Switcher */}
        <div className="flex items-center rounded-xl border border-slate-800/90 bg-[#0f1624]/90 p-1 shadow-lg shadow-black/40 backdrop-blur-md">
          {(
            [
              { id: 'dagre', label: 'Dagre' },
              { id: 'fcose', label: 'Force' },
              { id: 'concentric', label: 'Concentric' },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => onLayoutModeChange(item.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                layoutMode === item.id
                  ? 'bg-indigo-600 text-white shadow-sm'
                  : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-200'
              }`}
            >
              {item.label}
            </button>
          ))}

          {layoutMode === 'dagre' && (
            <button
              type="button"
              onClick={() =>
                setDagreDir((prev) => (prev === 'LR' ? 'TB' : 'LR'))
              }
              className="ml-1 inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-900 px-2 py-1 text-[11px] font-medium text-slate-300 transition hover:border-slate-600 hover:text-white"
              title="Toggle Dagre direction (Left-to-Right / Top-to-Bottom)"
            >
              {dagreDir === 'LR' ? (
                <>
                  <ArrowLeftRight className="h-3 w-3 text-cyan-400" />
                  <span>LR</span>
                </>
              ) : (
                <>
                  <ArrowDownUp className="h-3 w-3 text-cyan-400" />
                  <span>TB</span>
                </>
              )}
            </button>
          )}
        </div>

        {/* Color Mode Switcher */}
        <div className="flex items-center rounded-xl border border-slate-800/90 bg-[#0f1624]/90 p-1 shadow-lg shadow-black/40 backdrop-blur-md">
          <span className="px-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Color
          </span>
          {(
            [
              { id: 'directory', label: 'Directory' },
              { id: 'language', label: 'Language' },
              { id: 'role', label: 'Role' },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => onColorModeChange(item.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                colorMode === item.id
                  ? 'bg-slate-800 text-white'
                  : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {/* Bottom-Left Compact Legend Overlay */}
      {legendItems.length > 0 && (
        <div className="pointer-events-auto absolute bottom-3.5 left-3.5 z-10 max-w-xs rounded-xl border border-slate-800/90 bg-[#0f1624]/88 px-3 py-2.5 shadow-lg shadow-black/40 backdrop-blur-md">
          <div className="mb-1.5 flex items-center justify-between gap-4 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            <span>Legend · {colorMode}</span>
            <span className="font-normal normal-case text-slate-500">
              size = in-degree
            </span>
          </div>
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {legendItems.map((item) => (
              <div
                key={item.label}
                className="flex items-center gap-1.5 text-[11px] text-slate-300"
              >
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{ backgroundColor: item.color }}
                />
                <span className="max-w-[110px] truncate font-mono text-[10px]">
                  {item.label}
                </span>
              </div>
            ))}
          </div>
          {selectedNodeId && (
            <div className="mt-2 flex items-center gap-3 border-t border-slate-800/80 pt-1.5 text-[10px]">
              <span className="inline-flex items-center gap-1 text-emerald-300">
                <span className="h-1.5 w-3 rounded-full bg-emerald-500" />
                Imported by
              </span>
              <span className="inline-flex items-center gap-1 text-amber-300">
                <span className="h-1.5 w-3 rounded-full bg-amber-500" />
                Imports
              </span>
            </div>
          )}
        </div>
      )}

      {/* Bottom-Right Floating Controls */}
      <div className="pointer-events-auto absolute bottom-3.5 right-3.5 z-10 flex items-center gap-1.5 rounded-xl border border-slate-800/90 bg-[#0f1624]/90 p-1.5 shadow-lg shadow-black/40 backdrop-blur-md">
        {selectedNodeId && (
          <button
            type="button"
            onClick={() => onSelectNode(null)}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-800 hover:text-white"
            title="Clear selection"
          >
            <XCircle className="h-3.5 w-3.5 text-slate-400" />
            <span className="hidden sm:inline">Clear</span>
          </button>
        )}
        <button
          type="button"
          onClick={handleZoomIn}
          className="rounded-lg p-1.5 text-slate-300 transition hover:bg-slate-800 hover:text-white"
          title="Zoom in"
          aria-label="Zoom in"
        >
          <ZoomIn className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={handleZoomOut}
          className="rounded-lg p-1.5 text-slate-300 transition hover:bg-slate-800 hover:text-white"
          title="Zoom out"
          aria-label="Zoom out"
        >
          <ZoomOut className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={handleFit}
          className="rounded-lg p-1.5 text-slate-300 transition hover:bg-slate-800 hover:text-white"
          title="Fit graph to screen"
          aria-label="Fit graph to screen"
        >
          <Maximize2 className="h-4 w-4" />
        </button>
        <div className="mx-0.5 h-4 w-px bg-slate-800" />
        <button
          type="button"
          onClick={handleExportPng}
          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-800 hover:text-white"
          title="Export full graph as PNG"
        >
          <Download className="h-3.5 w-3.5 text-cyan-400" />
          <span className="hidden sm:inline">Export PNG</span>
        </button>
      </div>

      {/* Hover Tooltip */}
      {tooltip && (
        <div
          className="pointer-events-none absolute z-30 max-w-xs rounded-lg border border-slate-700/90 bg-[#0c1220]/95 px-3 py-2 shadow-xl shadow-black/60 backdrop-blur"
          style={{
            left: Math.min(tooltip.x + 14, (containerRef.current?.clientWidth ?? 600) - 260),
            top: Math.max(12, tooltip.y - 12),
          }}
        >
          <div className="truncate font-mono text-[11px] font-semibold text-slate-100">
            {tooltip.node.path}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
            <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-300">
              {tooltip.node.language}
            </span>
            <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-300">
              {formatRoleLabel(tooltip.node.role)}
            </span>
            <span>{tooltip.node.lines} lines</span>
            <span className="text-emerald-400">↓{tooltip.node.in_degree}</span>
            <span className="text-amber-400">↑{tooltip.node.out_degree}</span>
          </div>
        </div>
      )}
    </div>
  );
}
