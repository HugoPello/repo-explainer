import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from 'react';
import {
  AlertCircle,
  ArrowDownLeft,
  ArrowUpRight,
  Braces,
  Check,
  Code2,
  Copy,
  Cpu,
  FileCode2,
  KeyRound,
  Loader2,
  Network,
  Package,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import {
  ApiError,
  explainNode,
  fetchFileContent,
  isApiKeyError,
  isModelError,
  isPermissionError,
} from '../api/client';
import { formatRoleLabel, getLanguageColor, getRoleColor } from '../lib/colors';
import type {
  ExplainNodeResponse,
  FileContentResponse,
  GraphEdge,
  GraphNode,
} from '../types/graph';

const CodeViewer = lazy(() => import('./CodeViewer'));

type InspectorTab = 'connections' | 'ai' | 'code';

interface NodeInspectorProps {
  repoId: string;
  node: GraphNode | null;
  allNodes: GraphNode[];
  allEdges: GraphEdge[];
  onClose: () => void;
  onNavigateNode: (nodeId: string) => void;
  nodeExplanations: Record<string, ExplainNodeResponse>;
  onCacheNodeExplanation: (cacheKey: string, data: ExplainNodeResponse) => void;
  fileCache: Record<string, FileContentResponse>;
  onCacheFileContent: (cacheKey: string, data: FileContentResponse) => void;
  onOpenApiKeyModal: () => void;
}

export function NodeInspector({
  repoId,
  node,
  allNodes,
  allEdges,
  onClose,
  onNavigateNode,
  nodeExplanations,
  onCacheNodeExplanation,
  fileCache,
  onCacheFileContent,
  onOpenApiKeyModal,
}: NodeInspectorProps) {
  const [activeTab, setActiveTab] = useState<InspectorTab>('connections');
  const [copiedPath, setCopiedPath] = useState(false);
  const [highlightLine, setHighlightLine] = useState<number | null>(null);

  // AI Explanation state
  const [autoExplain, setAutoExplain] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState<{ status: number; message: string } | null>(
    null,
  );

  // Source Code state
  const [codeLoading, setCodeLoading] = useState(false);
  const [codeError, setCodeError] = useState<string | null>(null);

  const nodeById = useMemo(() => {
    const map = new Map<string, GraphNode>();
    for (const n of allNodes) map.set(n.id, n);
    return map;
  }, [allNodes]);

  const nodeByPath = useMemo(() => {
    const map = new Map<string, GraphNode>();
    for (const n of allNodes) map.set(n.path, n);
    return map;
  }, [allNodes]);

  const { importedBy, imports } = useMemo(() => {
    if (!node) return { importedBy: [], imports: [] };
    const inc: Array<{ node: GraphNode; edge: GraphEdge }> = [];
    const out: Array<{ node: GraphNode; edge: GraphEdge }> = [];

    for (const edge of allEdges) {
      if (edge.target === node.id) {
        const src = nodeById.get(edge.source);
        if (src) inc.push({ node: src, edge });
      }
      if (edge.source === node.id) {
        const tgt = nodeById.get(edge.target);
        if (tgt) out.push({ node: tgt, edge });
      }
    }
    return { importedBy: inc, imports: out };
  }, [node, allEdges, nodeById]);

  const cacheKey = node ? `${repoId}::${node.path}` : '';
  const cachedExplanation = cacheKey ? nodeExplanations[cacheKey] : undefined;
  const cachedFile = cacheKey ? fileCache[cacheKey] : undefined;

  const runExplainNode = useCallback(
    async (forceRefresh = false) => {
      if (!node) return;
      const key = `${repoId}::${node.path}`;
      setAiLoading(true);
      setAiError(null);
      try {
        const res = await explainNode({
          repo_id: repoId,
          path: node.path,
          refresh: forceRefresh,
        });
        onCacheNodeExplanation(key, res);
      } catch (err) {
        if (err instanceof ApiError) {
          setAiError({ status: err.status, message: err.detail });
        } else {
          setAiError({
            status: 500,
            message: err instanceof Error ? err.message : 'Failed to explain module.',
          });
        }
      } finally {
        setAiLoading(false);
      }
    },
    [node, repoId, onCacheNodeExplanation],
  );

  // Reset transient error & highlight line when switching nodes
  useEffect(() => {
    setAiError(null);
    setCodeError(null);
    setHighlightLine(null);
  }, [node?.id]);

  // Auto-explain when enabled and node changes
  useEffect(() => {
    if (
      autoExplain &&
      node &&
      !cachedExplanation &&
      !aiLoading &&
      activeTab === 'ai'
    ) {
      void runExplainNode();
    }
  }, [autoExplain, node, cachedExplanation, aiLoading, activeTab, runExplainNode]);

  // Fetch source file lazily when Source Code tab is active
  useEffect(() => {
    if (activeTab !== 'code' || !node || cachedFile) return;
    let cancelled = false;
    const key = `${repoId}::${node.path}`;

    setCodeLoading(true);
    setCodeError(null);
    fetchFileContent(repoId, node.path)
      .then((res) => {
        if (!cancelled) {
          onCacheFileContent(key, res);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setCodeError(
            err instanceof Error ? err.message : 'Failed to load file content.',
          );
        }
      })
      .finally(() => {
        if (!cancelled) setCodeLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeTab, node, repoId, cachedFile, onCacheFileContent]);

  if (!node) return null;

  const handleCopyPath = async () => {
    try {
      await navigator.clipboard.writeText(node.path);
      setCopiedPath(true);
      setTimeout(() => setCopiedPath(false), 1600);
    } catch {
      // ignore
    }
  };

  const handleJumpToSymbol = (line: number) => {
    setHighlightLine(line);
    setActiveTab('code');
  };

  return (
    <aside className="z-20 flex w-[420px] max-w-[92vw] shrink-0 flex-col border-l border-slate-800/90 bg-[#0c1220] shadow-2xl shadow-black/50">
      {/* Header */}
      <div className="border-b border-slate-800/80 px-4 py-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <FileCode2 className="h-4 w-4 shrink-0 text-indigo-400" />
              <h2 className="truncate font-mono text-sm font-semibold text-white">
                {node.label}
              </h2>
            </div>
            <div className="mt-1 flex items-center gap-1.5">
              <p
                className="truncate font-mono text-[11px] text-slate-400"
                title={node.path}
              >
                {node.path}
              </p>
              <button
                type="button"
                onClick={handleCopyPath}
                className="shrink-0 rounded p-0.5 text-slate-500 transition hover:bg-slate-800 hover:text-slate-200"
                title="Copy full path"
                aria-label="Copy full path"
              >
                {copiedPath ? (
                  <Check className="h-3 w-3 text-emerald-400" />
                ) : (
                  <Copy className="h-3 w-3" />
                )}
              </button>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
            aria-label="Close inspector"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* 3 Tabs */}
        <div className="mt-3 grid grid-cols-3 gap-1 rounded-lg bg-[#090d16] p-1">
          <button
            type="button"
            onClick={() => setActiveTab('connections')}
            className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-[11px] font-medium transition ${
              activeTab === 'connections'
                ? 'bg-slate-800 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Network className="h-3.5 w-3.5" />
            <span>Connections</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('ai')}
            className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-[11px] font-medium transition ${
              activeTab === 'ai'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>AI Explain</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('code')}
            className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-[11px] font-medium transition ${
              activeTab === 'code'
                ? 'bg-slate-800 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Code2 className="h-3.5 w-3.5" />
            <span>Source</span>
          </button>
        </div>
      </div>

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto p-4">
        {/* TAB 1: CONNECTIONS & SYMBOLS */}
        {activeTab === 'connections' && (
          <div className="space-y-5">
            {/* Metadata Badges */}
            <div className="flex flex-wrap gap-1.5">
              <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 text-[11px] font-medium text-slate-200">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: getLanguageColor(node.language) }}
                />
                {node.language}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 text-[11px] font-medium text-slate-200">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: getRoleColor(node.role) }}
                />
                {formatRoleLabel(node.role)}
              </span>
              <span className="rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                {node.lines.toLocaleString()} lines
              </span>
              <span className="rounded-md border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
                ↓ {node.in_degree} in
              </span>
              <span className="rounded-md border border-amber-500/25 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-300">
                ↑ {node.out_degree} out
              </span>
            </div>

            {node.summary_hint && (
              <div className="rounded-xl border border-slate-800/80 bg-slate-900/60 p-3 text-xs leading-relaxed text-slate-300">
                {node.summary_hint}
              </div>
            )}

            {/* Imported By (Incoming) */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                  <ArrowDownLeft className="h-3.5 w-3.5" />
                  <span>Imported by ({importedBy.length})</span>
                </h3>
              </div>
              {importedBy.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No internal modules import this file.
                </p>
              ) : (
                <div className="space-y-1">
                  {importedBy.map(({ node: related, edge }) => (
                    <button
                      key={edge.id}
                      type="button"
                      onClick={() => onNavigateNode(related.id)}
                      className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-800/70 bg-slate-900/50 px-2.5 py-1.5 text-left transition hover:border-emerald-500/40 hover:bg-emerald-500/10"
                    >
                      <span className="truncate font-mono text-[11px] text-slate-200">
                        {related.path}
                      </span>
                      {edge.symbols.length > 0 && (
                        <span className="shrink-0 truncate max-w-[110px] rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                          {edge.symbols.slice(0, 2).join(', ')}
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Imports (Outgoing) */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-amber-400">
                  <ArrowUpRight className="h-3.5 w-3.5" />
                  <span>Imports ({imports.length})</span>
                </h3>
              </div>
              {imports.length === 0 ? (
                <p className="text-xs text-slate-500">
                  This file does not import other internal modules.
                </p>
              ) : (
                <div className="space-y-1">
                  {imports.map(({ node: related, edge }) => (
                    <button
                      key={edge.id}
                      type="button"
                      onClick={() => onNavigateNode(related.id)}
                      className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-800/70 bg-slate-900/50 px-2.5 py-1.5 text-left transition hover:border-amber-500/40 hover:bg-amber-500/10"
                    >
                      <span className="truncate font-mono text-[11px] text-slate-200">
                        {related.path}
                      </span>
                      {edge.symbols.length > 0 && (
                        <span className="shrink-0 truncate max-w-[110px] rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                          {edge.symbols.slice(0, 2).join(', ')}
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* External Imports */}
            {node.external_imports.length > 0 && (
              <div className="space-y-2">
                <h3 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <Package className="h-3.5 w-3.5" />
                  <span>External Imports ({node.external_imports.length})</span>
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {node.external_imports.map((pkg) => (
                    <span
                      key={pkg}
                      className="rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-300"
                    >
                      {pkg}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Symbols */}
            <div className="space-y-2">
              <h3 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                <Braces className="h-3.5 w-3.5" />
                <span>Symbols ({node.symbols.length})</span>
              </h3>
              {node.symbols.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No top-level symbols extracted for this file.
                </p>
              ) : (
                <div className="space-y-1">
                  {node.symbols.map((sym, idx) => (
                    <button
                      key={`${sym.name}-${sym.line}-${idx}`}
                      type="button"
                      onClick={() => handleJumpToSymbol(sym.line)}
                      className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-800/70 bg-slate-900/40 px-2.5 py-1.5 text-left transition hover:border-indigo-500/40 hover:bg-indigo-500/10"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300">
                          {sym.kind}
                        </span>
                        <span className="truncate font-mono text-xs text-slate-200">
                          {sym.name}
                        </span>
                      </div>
                      <span className="shrink-0 font-mono text-[10px] text-slate-500">
                        L{sym.line}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 2: AI EXPLANATION */}
        {activeTab === 'ai' && (
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-2 rounded-xl border border-slate-800/80 bg-slate-900/50 px-3 py-2">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={autoExplain}
                  onChange={(e) => setAutoExplain(e.target.checked)}
                  className="h-3.5 w-3.5 rounded accent-indigo-500"
                />
                <span>Auto-explain on select</span>
              </label>

              {cachedExplanation && (
                <button
                  type="button"
                  onClick={() => void runExplainNode(true)}
                  disabled={aiLoading}
                  className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-slate-400 transition hover:bg-slate-800 hover:text-slate-200 disabled:opacity-50"
                  title="Refresh explanation"
                >
                  <RefreshCw
                    className={`h-3 w-3 ${aiLoading ? 'animate-spin' : ''}`}
                  />
                  <span>Refresh</span>
                </button>
              )}
            </div>

            {!cachedExplanation && !aiLoading && !aiError && (
              <div className="rounded-xl border border-indigo-500/25 bg-indigo-500/5 p-5 text-center">
                <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-400">
                  <Sparkles className="h-5 w-5" />
                </div>
                <h3 className="mt-3 text-sm font-semibold text-slate-100">
                  Explain this module with Gemini
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">
                  Generate a structured summary of responsibilities, incoming &amp;
                  outgoing relationships, and architectural notes.
                </p>
                <button
                  type="button"
                  onClick={() => void runExplainNode()}
                  className="mt-4 inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-md shadow-indigo-600/25 transition hover:bg-indigo-500"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>Explain Module with Gemini</span>
                </button>
              </div>
            )}

            {aiLoading && (
              <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/40 p-4">
                <div className="flex items-center gap-2 text-xs text-indigo-300">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Analyzing module with Gemini…</span>
                </div>
                <div className="space-y-2 animate-pulse">
                  <div className="h-3 w-3/4 rounded bg-slate-800" />
                  <div className="h-3 w-full rounded bg-slate-800" />
                  <div className="h-3 w-5/6 rounded bg-slate-800" />
                  <div className="mt-4 h-16 w-full rounded-lg bg-slate-800/70" />
                </div>
              </div>
            )}

            {aiError && (() => {
              const apiKeyErr = isApiKeyError(aiError.status, aiError.message);
              const permissionErr =
                !apiKeyErr && isPermissionError(aiError.status, aiError.message);
              const modelErr =
                !apiKeyErr &&
                !permissionErr &&
                isModelError(aiError.status, aiError.message);
              const errorTitle = apiKeyErr
                ? aiError.status === 400
                  ? 'Gemini API Key Required'
                  : 'Invalid Gemini API Key (401)'
                : permissionErr
                  ? 'Gemini Permission / Tier Denied (403)'
                  : modelErr
                    ? 'Gemini Model Unavailable'
                    : 'Could not generate explanation';

              return (
                <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200">
                  <div className="flex items-start gap-2">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                    <div className="space-y-2">
                      <div className="font-semibold text-rose-100">
                        {errorTitle}
                      </div>
                      <p className="leading-relaxed text-rose-200/90">
                        {aiError.message}
                      </p>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {apiKeyErr && (
                          <button
                            type="button"
                            onClick={onOpenApiKeyModal}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-indigo-500"
                          >
                            <KeyRound className="h-3.5 w-3.5" />
                            <span>Set Gemini API Key</span>
                          </button>
                        )}
                        {permissionErr && (
                          <button
                            type="button"
                            onClick={onOpenApiKeyModal}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-indigo-500"
                          >
                            <ShieldAlert className="h-3.5 w-3.5" />
                            <span>Verify Key / Switch Model</span>
                          </button>
                        )}
                        {modelErr && (
                          <button
                            type="button"
                            onClick={onOpenApiKeyModal}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-indigo-500"
                          >
                            <Cpu className="h-3.5 w-3.5" />
                            <span>Change Model in Settings</span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void runExplainNode()}
                          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-800"
                        >
                          Retry
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })()}

            {cachedExplanation && !aiLoading && (
              <div className="space-y-4">
                {/* Badges */}
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-md border border-indigo-500/30 bg-indigo-500/15 px-2 py-0.5 font-mono text-[10px] text-indigo-200">
                    {cachedExplanation.model}
                  </span>
                  {cachedExplanation.cached && (
                    <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                      Cached
                    </span>
                  )}
                </div>

                {/* Purpose */}
                <div className="space-y-1.5">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Purpose
                  </h3>
                  <p className="rounded-xl border border-slate-800/80 bg-slate-900/60 p-3 text-xs leading-relaxed text-slate-200">
                    {cachedExplanation.purpose}
                  </p>
                </div>

                {/* Responsibilities */}
                {cachedExplanation.responsibilities.length > 0 && (
                  <div className="space-y-1.5">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Key Responsibilities
                    </h3>
                    <ul className="space-y-1.5 rounded-xl border border-slate-800/80 bg-slate-900/40 p-3 text-xs text-slate-300">
                      {cachedExplanation.responsibilities.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-2">
                          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                          <span className="leading-relaxed">{item}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Connections */}
                {cachedExplanation.connections.length > 0 && (
                  <div className="space-y-1.5">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Relationships
                    </h3>
                    <div className="space-y-1.5">
                      {cachedExplanation.connections.map((conn, idx) => {
                        const targetNode = nodeByPath.get(conn.related_path);
                        const isIncoming = conn.direction === 'imported_by';
                        return (
                          <button
                            key={`${conn.related_path}-${idx}`}
                            type="button"
                            disabled={!targetNode}
                            onClick={() => {
                              if (targetNode) onNavigateNode(targetNode.id);
                            }}
                            className={`w-full rounded-xl border p-2.5 text-left transition ${
                              targetNode
                                ? 'cursor-pointer border-slate-800/90 bg-slate-900/50 hover:border-indigo-500/40 hover:bg-slate-900'
                                : 'cursor-default border-slate-800/50 bg-slate-900/30 opacity-85'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="truncate font-mono text-[11px] font-medium text-slate-200">
                                {conn.related_path}
                              </span>
                              <span
                                className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                  isIncoming
                                    ? 'bg-emerald-500/15 text-emerald-300'
                                    : 'bg-amber-500/15 text-amber-300'
                                }`}
                              >
                                {isIncoming ? 'imported by' : 'imports'}
                              </span>
                            </div>
                            <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                              {conn.relationship}
                            </p>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Architectural Notes */}
                {cachedExplanation.architectural_notes && (
                  <div className="space-y-1.5">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Architectural Notes
                    </h3>
                    <p className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-3 text-xs leading-relaxed text-slate-300">
                      {cachedExplanation.architectural_notes}
                    </p>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* TAB 3: SOURCE CODE */}
        {activeTab === 'code' && (
          <div className="flex h-full flex-col">
            {codeLoading && (
              <div className="flex flex-1 items-center justify-center gap-2 text-xs text-slate-400">
                <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
                <span>Loading source code…</span>
              </div>
            )}

            {codeError && (
              <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200">
                <div className="font-semibold">Unable to load source file</div>
                <p className="mt-1 text-rose-200/90">{codeError}</p>
              </div>
            )}

            {cachedFile && !codeLoading && (
              <Suspense
                fallback={
                  <div className="flex flex-1 items-center justify-center gap-2 text-xs text-slate-400">
                    <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
                    <span>Loading syntax highlighter…</span>
                  </div>
                }
              >
                <CodeViewer file={cachedFile} highlightLine={highlightLine} />
              </Suspense>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
