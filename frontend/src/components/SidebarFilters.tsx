import { useMemo } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  FileCode2,
  Filter,
  GitFork,
  Layers,
  Package,
  Search,
  X,
} from 'lucide-react';
import {
  formatRoleLabel,
  getLanguageColor,
  getRoleColor,
} from '../lib/colors';
import type { AnalyzeResponse, GraphNode, NodeRole } from '../types/graph';

interface SidebarFiltersProps {
  repoData: AnalyzeResponse;
  filteredNodes: GraphNode[];
  collapsed: boolean;
  onToggleCollapse: () => void;
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
  selectedLanguages: Set<string>;
  onToggleLanguage: (lang: string) => void;
  selectedRoles: Set<NodeRole>;
  onToggleRole: (role: NodeRole) => void;
  hideTests: boolean;
  onToggleHideTests: () => void;
  hideConfigs: boolean;
  onToggleHideConfigs: () => void;
  onClearFilters: () => void;
  selectedNodeId: string | null;
  onSelectHubNode: (nodeId: string) => void;
}

export function SidebarFilters({
  repoData,
  filteredNodes,
  collapsed,
  onToggleCollapse,
  searchQuery,
  onSearchQueryChange,
  selectedLanguages,
  onToggleLanguage,
  selectedRoles,
  onToggleRole,
  hideTests,
  onToggleHideTests,
  hideConfigs,
  onToggleHideConfigs,
  onClearFilters,
  selectedNodeId,
  onSelectHubNode,
}: SidebarFiltersProps) {
  const languageCounts = useMemo(() => {
    const map = new Map<string, number>();
    for (const node of repoData.nodes) {
      const lang = node.language || 'unknown';
      map.set(lang, (map.get(lang) ?? 0) + 1);
    }
    return Array.from(map.entries()).sort((a, b) => b[1] - a[1]);
  }, [repoData.nodes]);

  const roleCounts = useMemo(() => {
    const map = new Map<NodeRole, number>();
    for (const node of repoData.nodes) {
      map.set(node.role, (map.get(node.role) ?? 0) + 1);
    }
    return Array.from(map.entries()).sort((a, b) => b[1] - a[1]);
  }, [repoData.nodes]);

  const topHubs = useMemo(() => {
    return [...filteredNodes]
      .sort((a, b) => b.in_degree - a.in_degree || b.out_degree - a.out_degree)
      .slice(0, 8);
  }, [filteredNodes]);

  const hasActiveFilters =
    searchQuery.trim().length > 0 ||
    selectedLanguages.size > 0 ||
    selectedRoles.size > 0 ||
    hideTests ||
    hideConfigs;

  if (collapsed) {
    return (
      <aside className="z-20 flex w-11 shrink-0 flex-col items-center border-r border-slate-800/90 bg-[#0c1220] py-3">
        <button
          type="button"
          onClick={onToggleCollapse}
          className="rounded-lg p-2 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
          title="Expand filters sidebar"
          aria-label="Expand filters sidebar"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
        <div className="mt-4 flex flex-col items-center gap-3 text-slate-500">
          <Filter className="h-4 w-4" />
          <Layers className="h-4 w-4" />
        </div>
      </aside>
    );
  }

  return (
    <aside className="z-20 flex w-72 shrink-0 flex-col border-r border-slate-800/90 bg-[#0c1220]">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-slate-800/80 px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <Filter className="h-3.5 w-3.5 text-indigo-400" />
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Explorer &amp; Filters
          </span>
        </div>
        <div className="flex items-center gap-1">
          {hasActiveFilters && (
            <button
              type="button"
              onClick={onClearFilters}
              className="rounded px-1.5 py-0.5 text-[11px] font-medium text-indigo-400 transition hover:bg-indigo-500/10 hover:text-indigo-300"
            >
              Reset
            </button>
          )}
          <button
            type="button"
            onClick={onToggleCollapse}
            className="rounded-md p-1 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
            title="Collapse sidebar"
            aria-label="Collapse sidebar"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Scrollable body */}
      <div className="flex-1 space-y-5 overflow-y-auto p-3.5">
        {/* Search */}
        <div className="space-y-1.5">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchQueryChange(e.target.value)}
              placeholder="Search path or symbol…"
              className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] py-1.5 pl-8 pr-7 text-xs text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => onSearchQueryChange('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-200"
                aria-label="Clear search"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          <div className="flex items-center justify-between text-[11px] text-slate-500">
            <span>
              Showing <strong className="text-slate-300">{filteredNodes.length}</strong> of{' '}
              {repoData.nodes.length} modules
            </span>
          </div>
        </div>

        {/* Quick toggles */}
        <div className="flex flex-col gap-1.5">
          <label className="flex cursor-pointer items-center justify-between rounded-lg border border-slate-800/80 bg-slate-900/50 px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-slate-700">
            <span>Hide test files</span>
            <input
              type="checkbox"
              checked={hideTests}
              onChange={onToggleHideTests}
              className="h-3.5 w-3.5 rounded accent-indigo-500"
            />
          </label>
          <label className="flex cursor-pointer items-center justify-between rounded-lg border border-slate-800/80 bg-slate-900/50 px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-slate-700">
            <span>Hide config &amp; docs</span>
            <input
              type="checkbox"
              checked={hideConfigs}
              onChange={onToggleHideConfigs}
              className="h-3.5 w-3.5 rounded accent-indigo-500"
            />
          </label>
        </div>

        {/* Languages */}
        {languageCounts.length > 0 && (
          <div className="space-y-2">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Languages
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {languageCounts.map(([lang, count]) => {
                const active = selectedLanguages.has(lang);
                return (
                  <button
                    key={lang}
                    type="button"
                    onClick={() => onToggleLanguage(lang)}
                    className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                      active
                        ? 'border-indigo-500/60 bg-indigo-500/20 text-indigo-100'
                        : 'border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-700'
                    }`}
                  >
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: getLanguageColor(lang) }}
                    />
                    <span>{lang}</span>
                    <span className="font-mono text-[10px] text-slate-500">
                      {count}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Roles */}
        {roleCounts.length > 0 && (
          <div className="space-y-2">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Roles
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {roleCounts.map(([role, count]) => {
                const active = selectedRoles.has(role);
                return (
                  <button
                    key={role}
                    type="button"
                    onClick={() => onToggleRole(role)}
                    className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                      active
                        ? 'border-indigo-500/60 bg-indigo-500/20 text-indigo-100'
                        : 'border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-700'
                    }`}
                  >
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: getRoleColor(role) }}
                    />
                    <span>{formatRoleLabel(role)}</span>
                    <span className="font-mono text-[10px] text-slate-500">
                      {count}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Top Hub Modules */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Top Hub Modules
            </h3>
            <span className="text-[10px] text-slate-500">by in-degree</span>
          </div>
          {topHubs.length === 0 ? (
            <p className="text-xs text-slate-500">No modules match filters.</p>
          ) : (
            <div className="space-y-1">
              {topHubs.map((node) => {
                const isSelected = node.id === selectedNodeId;
                return (
                  <button
                    key={node.id}
                    type="button"
                    onClick={() => onSelectHubNode(node.id)}
                    className={`group flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left transition ${
                      isSelected
                        ? 'border-indigo-500/60 bg-indigo-500/15 text-white'
                        : 'border-transparent bg-slate-900/40 text-slate-300 hover:border-slate-800 hover:bg-slate-900'
                    }`}
                    title={node.path}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-mono text-[11px] font-medium text-slate-200 group-hover:text-white">
                        {node.label}
                      </div>
                      <div className="truncate font-mono text-[10px] text-slate-500">
                        {node.directory || '(root)'}
                      </div>
                    </div>
                    <span
                      className="shrink-0 rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-emerald-300"
                      title={`Imported by ${node.in_degree} modules`}
                    >
                      ↓{node.in_degree}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Repository Stats */}
        <div className="space-y-2.5 rounded-xl border border-slate-800/80 bg-[#090d16]/80 p-3">
          <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Repository Stats
          </h3>
          <div className="grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg bg-slate-900/70 p-2">
              <FileCode2 className="mx-auto h-3.5 w-3.5 text-indigo-400" />
              <div className="mt-1 font-mono text-xs font-semibold text-slate-100">
                {repoData.stats.total_files.toLocaleString()}
              </div>
              <div className="text-[10px] text-slate-500">Files</div>
            </div>
            <div className="rounded-lg bg-slate-900/70 p-2">
              <GitFork className="mx-auto h-3.5 w-3.5 text-cyan-400" />
              <div className="mt-1 font-mono text-xs font-semibold text-slate-100">
                {repoData.stats.total_edges.toLocaleString()}
              </div>
              <div className="text-[10px] text-slate-500">Edges</div>
            </div>
            <div className="rounded-lg bg-slate-900/70 p-2">
              <Layers className="mx-auto h-3.5 w-3.5 text-emerald-400" />
              <div className="mt-1 font-mono text-xs font-semibold text-slate-100">
                {repoData.stats.total_lines >= 1000
                  ? `${(repoData.stats.total_lines / 1000).toFixed(1)}k`
                  : repoData.stats.total_lines}
              </div>
              <div className="text-[10px] text-slate-500">Lines</div>
            </div>
          </div>

          {repoData.stats.external_dependencies.length > 0 && (
            <div className="space-y-1.5 pt-1">
              <div className="flex items-center gap-1.5 text-[10px] font-medium text-slate-400">
                <Package className="h-3 w-3 text-slate-500" />
                <span>
                  External deps ({repoData.stats.external_dependencies.length})
                </span>
              </div>
              <div className="flex max-h-24 flex-wrap gap-1 overflow-y-auto">
                {repoData.stats.external_dependencies.slice(0, 30).map((dep) => (
                  <span
                    key={dep}
                    className="rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-slate-400"
                  >
                    {dep}
                  </span>
                ))}
                {repoData.stats.external_dependencies.length > 30 && (
                  <span className="px-1 py-0.5 text-[10px] text-slate-500">
                    +{repoData.stats.external_dependencies.length - 30} more
                  </span>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
