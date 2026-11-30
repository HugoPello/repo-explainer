import type { ColorMode, GraphNode, NodeRole } from '../types/graph';

export const ROLE_COLORS: Record<NodeRole, string> = {
  entrypoint: '#f43f5e', // rose-500
  core: '#6366f1',       // indigo-500
  api: '#06b6d4',        // cyan-500
  ui: '#a855f7',         // purple-500
  model: '#10b981',      // emerald-500
  util: '#f59e0b',       // amber-500
  test: '#64748b',       // slate-500
  config: '#eab308',     // yellow-500
  docs: '#94a3b8',       // slate-400
  module: '#3b82f6',     // blue-500
};

export const LANGUAGE_COLORS: Record<string, string> = {
  typescript: '#3178c6',
  tsx: '#38bdf8',
  javascript: '#f7df1e',
  jsx: '#fbbf24',
  python: '#3776ab',
  go: '#00add8',
  rust: '#f97316',
  java: '#ef4444',
  kotlin: '#a855f7',
  csharp: '#22c55e',
  cpp: '#ec4899',
  c: '#64748b',
  ruby: '#e11d48',
  php: '#818cf8',
  swift: '#fb923c',
  shell: '#10b981',
  yaml: '#eab308',
  json: '#94a3b8',
  markdown: '#cbd5e1',
  css: '#06b6d4',
  html: '#f43f5e',
};

const DIRECTORY_PALETTE = [
  '#6366f1', // indigo
  '#06b6d4', // cyan
  '#10b981', // emerald
  '#f59e0b', // amber
  '#a855f7', // purple
  '#ec4899', // pink
  '#3b82f6', // blue
  '#14b8a6', // teal
  '#f97316', // orange
  '#84cc16', // lime
  '#e11d48', // rose
  '#8b5cf6', // violet
];

function hashString(input: string): number {
  let hash = 5381;
  for (let i = 0; i < input.length; i += 1) {
    hash = (hash * 33) ^ input.charCodeAt(i);
  }
  return Math.abs(hash);
}

export function getDirectoryGroup(directory: string): string {
  const clean = directory.replace(/^\/+|\/+$/g, '');
  if (!clean || clean === '.') return '(root)';
  const parts = clean.split('/');
  if (parts.length >= 2 && (parts[0] === 'src' || parts[0] === 'lib' || parts[0] === 'packages')) {
    return `${parts[0]}/${parts[1]}`;
  }
  return parts[0];
}

export function getDirectoryColor(directory: string): string {
  const group = getDirectoryGroup(directory);
  if (group === '(root)') return '#64748b';
  const idx = hashString(group) % DIRECTORY_PALETTE.length;
  return DIRECTORY_PALETTE[idx];
}

export function getLanguageColor(language: string): string {
  const key = language.toLowerCase().trim();
  if (LANGUAGE_COLORS[key]) return LANGUAGE_COLORS[key];
  const idx = hashString(key || 'unknown') % DIRECTORY_PALETTE.length;
  return DIRECTORY_PALETTE[idx];
}

export function getRoleColor(role: NodeRole): string {
  return ROLE_COLORS[role] ?? '#3b82f6';
}

export function getNodeColor(node: GraphNode, colorMode: ColorMode): string {
  switch (colorMode) {
    case 'role':
      return getRoleColor(node.role);
    case 'language':
      return getLanguageColor(node.language);
    case 'directory':
    default:
      return getDirectoryColor(node.directory);
  }
}

export interface LegendItem {
  label: string;
  color: string;
  count: number;
}

export function buildLegendItems(
  nodes: GraphNode[],
  colorMode: ColorMode,
  maxItems = 8,
): LegendItem[] {
  const counts = new Map<string, { color: string; count: number }>();

  for (const node of nodes) {
    const label =
      colorMode === 'role'
        ? node.role
        : colorMode === 'language'
          ? node.language || 'unknown'
          : getDirectoryGroup(node.directory);
    const color = getNodeColor(node, colorMode);
    const prev = counts.get(label);
    if (prev) {
      prev.count += 1;
    } else {
      counts.set(label, { color, count: 1 });
    }
  }

  return Array.from(counts.entries())
    .map(([label, meta]) => ({ label, color: meta.color, count: meta.count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, maxItems);
}

export function formatRoleLabel(role: NodeRole): string {
  switch (role) {
    case 'api':
      return 'API';
    case 'ui':
      return 'UI';
    default:
      return role.charAt(0).toUpperCase() + role.slice(1);
  }
}
