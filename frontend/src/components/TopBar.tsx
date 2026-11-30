import { type FormEvent } from 'react';
import {
  ExternalLink,
  GitBranch,
  KeyRound,
  Loader2,
  Network,
  Sparkles,
} from 'lucide-react';
import type { AnalyzeResponse, HealthResponse } from '../types/graph';

interface TopBarProps {
  repoUrl: string;
  onRepoUrlChange: (value: string) => void;
  branch: string;
  onBranchChange: (value: string) => void;
  includeTests: boolean;
  onIncludeTestsChange: (value: boolean) => void;
  onAnalyze: (e?: FormEvent) => void;
  isAnalyzing: boolean;
  repoData: AnalyzeResponse | null;
  health: HealthResponse | null;
  hasUserApiKey: boolean;
  userModel: string | null;
  onOpenOverview: () => void;
  onOpenApiKeyModal: () => void;
  onResetToHero: () => void;
}

export function TopBar({
  repoUrl,
  onRepoUrlChange,
  branch,
  onBranchChange,
  includeTests,
  onIncludeTestsChange,
  onAnalyze,
  isAnalyzing,
  repoData,
  health,
  hasUserApiKey,
  userModel,
  onOpenOverview,
  onOpenApiKeyModal,
  onResetToHero,
}: TopBarProps) {
  const llmReady = Boolean(health?.llm_configured || hasUserApiKey);
  const activeModel = userModel ?? health?.default_model ?? 'gemini-3.8-flash';

  return (
    <header className="z-30 flex h-14 shrink-0 items-center gap-3 border-b border-slate-800/90 bg-[#0c1220]/95 px-4 backdrop-blur-md">
      {/* Brand */}
      <button
        type="button"
        onClick={onResetToHero}
        className="group flex shrink-0 items-center gap-2 rounded-lg py-1 pr-2 text-left transition hover:opacity-90"
        title="Back to home"
      >
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-cyan-500 text-white shadow-md shadow-indigo-500/20">
          <Network className="h-4 w-4" />
        </div>
        <div className="hidden sm:block">
          <div className="text-sm font-semibold tracking-tight text-slate-100">
            repo-explainer
          </div>
        </div>
      </button>

      {/* Analyze Form */}
      <form
        onSubmit={onAnalyze}
        className="flex min-w-0 flex-1 items-center gap-2"
      >
        <div className="relative min-w-0 flex-1 max-w-md">
          <input
            type="text"
            value={repoUrl}
            onChange={(e) => onRepoUrlChange(e.target.value)}
            placeholder="owner/repo or https://github.com/owner/repo"
            disabled={isAnalyzing}
            className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] px-3 py-1.5 font-mono text-xs text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-60"
          />
        </div>

        <div className="relative hidden w-28 md:block">
          <GitBranch className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={branch}
            onChange={(e) => onBranchChange(e.target.value)}
            placeholder="branch"
            disabled={isAnalyzing}
            className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] py-1.5 pl-8 pr-2.5 font-mono text-xs text-slate-200 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-60"
          />
        </div>

        <label className="hidden cursor-pointer select-none items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/70 px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-slate-700 lg:inline-flex">
          <input
            type="checkbox"
            checked={includeTests}
            onChange={(e) => onIncludeTestsChange(e.target.checked)}
            disabled={isAnalyzing}
            className="h-3.5 w-3.5 rounded border-slate-600 bg-slate-950 accent-indigo-500"
          />
          <span>Tests</span>
        </label>

        <button
          type="submit"
          disabled={isAnalyzing || !repoUrl.trim()}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm shadow-indigo-500/25 transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isAnalyzing ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>Analyzing…</span>
            </>
          ) : (
            <span>Analyze</span>
          )}
        </button>
      </form>

      {/* Right actions */}
      <div className="flex shrink-0 items-center gap-2">
        {repoData && (
          <>
            <a
              href={repoData.repo_url}
              target="_blank"
              rel="noreferrer"
              className="hidden items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/80 px-2.5 py-1.5 font-mono text-[11px] text-slate-300 transition hover:border-slate-700 hover:text-white xl:inline-flex"
              title={`Open ${repoData.owner}/${repoData.name} on GitHub`}
            >
              <span className="font-semibold text-slate-100">
                {repoData.owner}/{repoData.name}
              </span>
              <span className="text-slate-500">@</span>
              <span className="text-cyan-400">{repoData.branch}</span>
              <ExternalLink className="h-3 w-3 text-slate-500" />
            </a>

            <button
              type="button"
              onClick={onOpenOverview}
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-200 transition hover:bg-indigo-500/25 hover:text-white"
            >
              <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
              <span className="hidden sm:inline">AI Architecture Guide</span>
              <span className="sm:hidden">AI Guide</span>
            </button>
          </>
        )}

        <button
          type="button"
          onClick={onOpenApiKeyModal}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
            llmReady
              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20'
              : 'border-amber-500/30 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20'
          }`}
          title={`Gemini settings (model: ${activeModel})`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              llmReady ? 'bg-emerald-400' : 'bg-amber-400'
            }`}
          />
          <KeyRound className="h-3.5 w-3.5" />
          <span className="hidden md:inline">
            {hasUserApiKey
              ? 'Custom Key'
              : userModel
                ? userModel
                : health?.llm_configured
                  ? 'Gemini Ready'
                  : 'Set API Key'}
          </span>
        </button>
      </div>
    </header>
  );
}
