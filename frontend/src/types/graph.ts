export type NodeRole =
  | 'entrypoint'
  | 'core'
  | 'api'
  | 'ui'
  | 'model'
  | 'util'
  | 'test'
  | 'config'
  | 'docs'
  | 'module';

export type SymbolKind = 'class' | 'function' | 'interface' | 'variable';

export interface NodeSymbol {
  name: string;
  kind: SymbolKind;
  line: number;
}

export interface GraphNode {
  id: string;
  label: string;
  path: string;
  directory: string;
  language: string;
  role: NodeRole;
  lines: number;
  size_bytes: number;
  in_degree: number;
  out_degree: number;
  symbols: NodeSymbol[];
  external_imports: string[];
  summary_hint: string | null;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  kind: string;
  symbols: string[];
}

export interface RepoStats {
  total_files: number;
  total_edges: number;
  total_lines: number;
  languages: Record<string, number>;
  external_dependencies: string[];
}

export interface AnalyzeRequest {
  repo_url: string;
  branch?: string | null;
  include_tests?: boolean;
}

export interface AnalyzeResponse {
  repo_id: string;
  owner: string;
  name: string;
  repo_url: string;
  branch: string;
  commit_sha: string;
  description: string | null;
  stats: RepoStats;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface HealthResponse {
  status: 'ok';
  llm_configured: boolean;
  default_model: string;
}

export interface ModelInfo {
  id: string;
  display_name: string;
  description: string | null;
}

export interface ModelsResponse {
  default_model: string;
  recommended_model: string;
  models: ModelInfo[];
}

export interface ExampleRepo {
  name: string;
  url: string;
  description: string;
}

export interface ExamplesResponse {
  examples: ExampleRepo[];
}

export interface FileContentResponse {
  repo_id: string;
  path: string;
  language: string;
  lines: number;
  truncated: boolean;
  content: string;
}

export interface ExplainNodeRequest {
  repo_id: string;
  path: string;
  model?: string | null;
  refresh?: boolean;
}

export interface NodeConnectionExplanation {
  related_path: string;
  direction: 'imports' | 'imported_by';
  relationship: string;
}

export interface ExplainNodeResponse {
  repo_id: string;
  path: string;
  purpose: string;
  responsibilities: string[];
  connections: NodeConnectionExplanation[];
  architectural_notes: string;
  cached: boolean;
  model: string;
}

export interface ExplainRepoRequest {
  repo_id: string;
  model?: string | null;
  refresh?: boolean;
}

export interface RepoHighlightedModule {
  path: string;
  why: string;
}

export interface ReadingOrderStep {
  step: number;
  path: string;
  reason: string;
}

export interface ExplainRepoResponse {
  repo_id: string;
  overview: string;
  architecture_pattern: string;
  key_entrypoints: RepoHighlightedModule[];
  core_modules: RepoHighlightedModule[];
  reading_order: ReadingOrderStep[];
  cached: boolean;
  model: string;
}

export type LayoutMode = 'dagre' | 'fcose' | 'concentric';
export type ColorMode = 'directory' | 'language' | 'role';
