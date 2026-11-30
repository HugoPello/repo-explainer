import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { AlertCircle, X } from 'lucide-react';
import {
  analyzeRepository,
  FALLBACK_EXAMPLES,
  fetchExamples,
  fetchHealth,
  getStoredGeminiApiKey,
  getStoredGeminiModel,
  setStoredGeminiApiKey,
  setStoredGeminiModel,
} from './api/client';
import { ApiKeyModal } from './components/ApiKeyModal';
import { GraphCanvas } from './components/GraphCanvas';
import { HeroScreen } from './components/HeroScreen';
import { NodeInspector } from './components/NodeInspector';
import { RepoOverviewModal } from './components/RepoOverviewModal';
import { SidebarFilters } from './components/SidebarFilters';
import { TopBar } from './components/TopBar';
import type {
  AnalyzeResponse,
  ColorMode,
  ExampleRepo,
  ExplainNodeResponse,
  ExplainRepoResponse,
  FileContentResponse,
  HealthResponse,
  LayoutMode,
  NodeRole,
} from './types/graph';

export default function App() {
  // Backend metadata
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [examples, setExamples] = useState<ExampleRepo[]>(FALLBACK_EXAMPLES);
  const [userApiKey, setUserApiKey] = useState<string | null>(() =>
    getStoredGeminiApiKey(),
  );
  const [userModel, setUserModel] = useState<string | null>(() =>
    getStoredGeminiModel(),
  );

  // Form & analysis state
  const [repoUrl, setRepoUrl] = useState('');
  const [branch, setBranch] = useState('');
  const [includeTests, setIncludeTests] = useState(true);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);
  const [repoData, setRepoData] = useState<AnalyzeResponse | null>(null);

  // Graph visualization state
  const [layoutMode, setLayoutMode] = useState<LayoutMode>('dagre');
  const [colorMode, setColorMode] = useState<ColorMode>('directory');
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [focusRequest, setFocusRequest] = useState<{
    nodeId: string;
    seq: number;
  } | null>(null);

  // Sidebar filters state
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedLanguages, setSelectedLanguages] = useState<Set<string>>(
    () => new Set(),
  );
  const [selectedRoles, setSelectedRoles] = useState<Set<NodeRole>>(
    () => new Set(),
  );
  const [hideTests, setHideTests] = useState(true);
  const [hideConfigs, setHideConfigs] = useState(false);

  // Modals & caches
  const [isOverviewOpen, setIsOverviewOpen] = useState(false);
  const [isApiKeyModalOpen, setIsApiKeyModalOpen] = useState(false);
  const [nodeExplanations, setNodeExplanations] = useState<
    Record<string, ExplainNodeResponse>
  >({});
  const [repoOverviews, setRepoOverviews] = useState<
    Record<string, ExplainRepoResponse>
  >({});
  const [fileCache, setFileCache] = useState<
    Record<string, FileContentResponse>
  >({});

  // Initial health + examples fetch
  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {
        // Backend may be offline initially; UI gracefully degrades
      });

    fetchExamples()
      .then((res) => {
        if (active && Array.isArray(res.examples) && res.examples.length > 0) {
          setExamples(res.examples);
        }
      })
      .catch(() => {
        // Keep FALLBACK_EXAMPLES
      });

    return () => {
      active = false;
    };
  }, []);

  const handleSaveApiKey = useCallback((key: string | null) => {
    setStoredGeminiApiKey(key);
    setUserApiKey(key);
  }, []);

  const handleSaveModel = useCallback((model: string | null) => {
    setStoredGeminiModel(model);
    setUserModel(model);
  }, []);

  const runAnalysis = useCallback(
    async (targetUrl: string, targetBranch?: string) => {
      const trimmedUrl = targetUrl.trim();
      if (!trimmedUrl) return;

      setIsAnalyzing(true);
      setAnalyzeError(null);

      try {
        const result = await analyzeRepository({
          repo_url: trimmedUrl,
          branch: targetBranch?.trim() ? targetBranch.trim() : null,
          include_tests: includeTests,
        });
        setRepoData(result);
        setSelectedNodeId(null);
        setFocusRequest(null);
        setSearchQuery('');
        setSelectedLanguages(new Set());
        setSelectedRoles(new Set());
        setHideTests(result.nodes.some((n) => n.role === 'test'));
        setHideConfigs(false);
        setIsOverviewOpen(false);
      } catch (err) {
        setAnalyzeError(
          err instanceof Error
            ? err.message
            : 'Unable to analyze repository. Check the URL and backend status.',
        );
      } finally {
        setIsAnalyzing(false);
      }
    },
    [includeTests],
  );

  const handleFormAnalyze = useCallback(
    (e?: FormEvent) => {
      if (e) e.preventDefault();
      void runAnalysis(repoUrl, branch);
    },
    [repoUrl, branch, runAnalysis],
  );

  const handleSelectExample = useCallback(
    (example: ExampleRepo) => {
      setRepoUrl(example.url);
      setBranch('');
      void runAnalysis(example.url, '');
    },
    [runAnalysis],
  );

  // Filtered nodes & edges
  const { filteredNodes, filteredEdges } = useMemo(() => {
    if (!repoData) {
      return { filteredNodes: [], filteredEdges: [] };
    }

    const q = searchQuery.trim().toLowerCase();
    const nodes = repoData.nodes.filter((node) => {
      if (hideTests && node.role === 'test') return false;
      if (hideConfigs && (node.role === 'config' || node.role === 'docs')) {
        return false;
      }
      if (selectedLanguages.size > 0 && !selectedLanguages.has(node.language)) {
        return false;
      }
      if (selectedRoles.size > 0 && !selectedRoles.has(node.role)) {
        return false;
      }
      if (q) {
        const pathMatch = node.path.toLowerCase().includes(q);
        const labelMatch = node.label.toLowerCase().includes(q);
        const symbolMatch = node.symbols.some((s) =>
          s.name.toLowerCase().includes(q),
        );
        if (!pathMatch && !labelMatch && !symbolMatch) return false;
      }
      return true;
    });

    const visibleIds = new Set(nodes.map((n) => n.id));
    const edges = repoData.edges.filter(
      (e) => visibleIds.has(e.source) && visibleIds.has(e.target),
    );

    return { filteredNodes: nodes, filteredEdges: edges };
  }, [
    repoData,
    searchQuery,
    selectedLanguages,
    selectedRoles,
    hideTests,
    hideConfigs,
  ]);

  const selectedNode = useMemo(() => {
    if (!repoData || !selectedNodeId) return null;
    return repoData.nodes.find((n) => n.id === selectedNodeId) ?? null;
  }, [repoData, selectedNodeId]);

  const handleToggleLanguage = useCallback((lang: string) => {
    setSelectedLanguages((prev) => {
      const next = new Set(prev);
      if (next.has(lang)) next.delete(lang);
      else next.add(lang);
      return next;
    });
  }, []);

  const handleToggleRole = useCallback((role: NodeRole) => {
    setSelectedRoles((prev) => {
      const next = new Set(prev);
      if (next.has(role)) next.delete(role);
      else next.add(role);
      return next;
    });
  }, []);

  const handleClearFilters = useCallback(() => {
    setSearchQuery('');
    setSelectedLanguages(new Set());
    setSelectedRoles(new Set());
    setHideTests(false);
    setHideConfigs(false);
  }, []);

  const navigateAndFocusNode = useCallback(
    (nodeId: string) => {
      // If node is currently filtered out, clear filters so it is visible
      const isVisible = filteredNodes.some((n) => n.id === nodeId);
      if (!isVisible) {
        handleClearFilters();
      }
      setSelectedNodeId(nodeId);
      setFocusRequest((prev) => ({ nodeId, seq: (prev?.seq ?? 0) + 1 }));
    },
    [filteredNodes, handleClearFilters],
  );

  const handleSelectNodeByPath = useCallback(
    (path: string) => {
      if (!repoData) return;
      const found = repoData.nodes.find((n) => n.path === path);
      if (found) {
        navigateAndFocusNode(found.id);
      }
    },
    [repoData, navigateAndFocusNode],
  );

  const handleCacheNodeExplanation = useCallback(
    (cacheKey: string, data: ExplainNodeResponse) => {
      setNodeExplanations((prev) => ({ ...prev, [cacheKey]: data }));
    },
    [],
  );

  const handleCacheRepoOverview = useCallback(
    (repoId: string, data: ExplainRepoResponse) => {
      setRepoOverviews((prev) => ({ ...prev, [repoId]: data }));
    },
    [],
  );

  const handleCacheFileContent = useCallback(
    (cacheKey: string, data: FileContentResponse) => {
      setFileCache((prev) => ({ ...prev, [cacheKey]: data }));
    },
    [],
  );

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[#090d16] text-slate-100">
      <TopBar
        repoUrl={repoUrl}
        onRepoUrlChange={setRepoUrl}
        branch={branch}
        onBranchChange={setBranch}
        includeTests={includeTests}
        onIncludeTestsChange={setIncludeTests}
        onAnalyze={handleFormAnalyze}
        isAnalyzing={isAnalyzing}
        repoData={repoData}
        health={health}
        hasUserApiKey={Boolean(userApiKey)}
        userModel={userModel}
        onOpenOverview={() => setIsOverviewOpen(true)}
        onOpenApiKeyModal={() => setIsApiKeyModalOpen(true)}
        onResetToHero={() => {
          setRepoData(null);
          setSelectedNodeId(null);
          setAnalyzeError(null);
        }}
      />

      {!repoData ? (
        <HeroScreen
          repoUrl={repoUrl}
          onRepoUrlChange={setRepoUrl}
          branch={branch}
          onBranchChange={setBranch}
          includeTests={includeTests}
          onIncludeTestsChange={setIncludeTests}
          onAnalyze={handleFormAnalyze}
          onSelectExample={handleSelectExample}
          examples={examples}
          isAnalyzing={isAnalyzing}
          error={analyzeError}
        />
      ) : (
        <main className="relative flex min-h-0 flex-1 overflow-hidden">
          {/* Error toast banner if re-analysis fails while viewing a repo */}
          {analyzeError && (
            <div className="absolute left-1/2 top-3 z-40 flex max-w-lg -translate-x-1/2 items-center gap-2.5 rounded-xl border border-rose-500/40 bg-[#1a0f18]/95 px-4 py-2.5 text-xs text-rose-200 shadow-2xl backdrop-blur">
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
              <span className="flex-1">{analyzeError}</span>
              <button
                type="button"
                onClick={() => setAnalyzeError(null)}
                className="rounded p-0.5 text-rose-300 hover:bg-rose-500/20"
                aria-label="Dismiss error"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <SidebarFilters
            repoData={repoData}
            filteredNodes={filteredNodes}
            collapsed={sidebarCollapsed}
            onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
            searchQuery={searchQuery}
            onSearchQueryChange={setSearchQuery}
            selectedLanguages={selectedLanguages}
            onToggleLanguage={handleToggleLanguage}
            selectedRoles={selectedRoles}
            onToggleRole={handleToggleRole}
            hideTests={hideTests}
            onToggleHideTests={() => setHideTests((v) => !v)}
            hideConfigs={hideConfigs}
            onToggleHideConfigs={() => setHideConfigs((v) => !v)}
            onClearFilters={handleClearFilters}
            selectedNodeId={selectedNodeId}
            onSelectHubNode={navigateAndFocusNode}
          />

          <GraphCanvas
            repoName={repoData.name}
            nodes={filteredNodes}
            edges={filteredEdges}
            selectedNodeId={selectedNodeId}
            onSelectNode={setSelectedNodeId}
            focusRequest={focusRequest}
            layoutMode={layoutMode}
            onLayoutModeChange={setLayoutMode}
            colorMode={colorMode}
            onColorModeChange={setColorMode}
          />

          {selectedNode && (
            <NodeInspector
              repoId={repoData.repo_id}
              node={selectedNode}
              allNodes={repoData.nodes}
              allEdges={repoData.edges}
              onClose={() => setSelectedNodeId(null)}
              onNavigateNode={navigateAndFocusNode}
              nodeExplanations={nodeExplanations}
              onCacheNodeExplanation={handleCacheNodeExplanation}
              fileCache={fileCache}
              onCacheFileContent={handleCacheFileContent}
              onOpenApiKeyModal={() => setIsApiKeyModalOpen(true)}
            />
          )}
        </main>
      )}

      {/* Modals */}
      {repoData && (
        <RepoOverviewModal
          isOpen={isOverviewOpen}
          onClose={() => setIsOverviewOpen(false)}
          repoData={repoData}
          cachedOverview={repoOverviews[repoData.repo_id]}
          onCacheOverview={handleCacheRepoOverview}
          onSelectNodeByPath={handleSelectNodeByPath}
          onOpenApiKeyModal={() => setIsApiKeyModalOpen(true)}
        />
      )}

      <ApiKeyModal
        isOpen={isApiKeyModalOpen}
        onClose={() => setIsApiKeyModalOpen(false)}
        currentKey={userApiKey}
        currentModel={userModel}
        serverConfigured={Boolean(health?.llm_configured)}
        defaultModel={health?.default_model ?? null}
        onSaveKey={handleSaveApiKey}
        onSaveModel={handleSaveModel}
      />
    </div>
  );
}
