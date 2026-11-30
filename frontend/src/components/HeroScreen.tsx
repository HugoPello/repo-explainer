import { type FormEvent } from 'react';
import {
  AlertCircle,
  ArrowRight,
  Code2,
  GitBranch,
  Loader2,
  Network,
  Sparkles,
} from 'lucide-react';
import type { ExampleRepo } from '../types/graph';

interface HeroScreenProps {
  repoUrl: string;
  onRepoUrlChange: (value: string) => void;
  branch: string;
  onBranchChange: (value: string) => void;
  includeTests: boolean;
  onIncludeTestsChange: (value: boolean) => void;
  onAnalyze: (e?: FormEvent) => void;
  onSelectExample: (example: ExampleRepo) => void;
  examples: ExampleRepo[];
  isAnalyzing: boolean;
  error: string | null;
}

export function HeroScreen({
  repoUrl,
  onRepoUrlChange,
  branch,
  onBranchChange,
  includeTests,
  onIncludeTestsChange,
  onAnalyze,
  onSelectExample,
  examples,
  isAnalyzing,
  error,
}: HeroScreenProps) {
  return (
    <div className="bg-dot-grid relative flex flex-1 flex-col items-center justify-center overflow-y-auto px-6 py-12">
      {/* Subtle ambient glow */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute left-1/2 top-1/4 h-96 w-[38rem] -translate-x-1/2 rounded-full bg-indigo-600/12 blur-[120px]" />
        <div className="absolute right-1/4 bottom-1/4 h-72 w-72 rounded-full bg-cyan-500/8 blur-[100px]" />
      </div>

      <div className="relative z-10 w-full max-w-3xl space-y-8">
        {/* Hero Header */}
        <div className="space-y-4 text-center">
          <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs font-medium text-indigo-300">
            <Sparkles className="h-3.5 w-3.5" />
            <span>Interactive Dependency Graph &amp; Gemini AI Codebase Guide</span>
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-white sm:text-5xl">
            Understand any GitHub repository in minutes.
          </h1>
          <p className="mx-auto max-w-xl text-sm leading-relaxed text-slate-400 sm:text-base">
            Paste any public GitHub URL to map its module dependency graph,
            spot core architectural hubs, inspect symbols &amp; source code, and
            generate guided Gemini AI explanations.
          </p>
        </div>

        {/* Main Input Card */}
        <form
          onSubmit={onAnalyze}
          className="rounded-2xl border border-slate-800 bg-[#0f1624]/90 p-3 shadow-2xl shadow-black/50 backdrop-blur-md"
        >
          <div className="flex flex-col gap-2.5 sm:flex-row">
            <input
              type="text"
              value={repoUrl}
              onChange={(e) => onRepoUrlChange(e.target.value)}
              placeholder="e.g. pallets/flask or https://github.com/tiangolo/fastapi"
              disabled={isAnalyzing}
              className="flex-1 rounded-xl border border-slate-700/80 bg-[#090d16] px-4 py-3 font-mono text-sm text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-60"
            />
            <div className="relative sm:w-36">
              <GitBranch className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                value={branch}
                onChange={(e) => onBranchChange(e.target.value)}
                placeholder="Branch"
                disabled={isAnalyzing}
                className="w-full rounded-xl border border-slate-700/80 bg-[#090d16] py-3 pl-9 pr-3 font-mono text-sm text-slate-200 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-60"
              />
            </div>
            <button
              type="submit"
              disabled={isAnalyzing || !repoUrl.trim()}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isAnalyzing ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Analyzing…</span>
                </>
              ) : (
                <>
                  <span>Analyze</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 px-1 text-xs text-slate-400">
            <label className="inline-flex cursor-pointer select-none items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={includeTests}
                onChange={(e) => onIncludeTestsChange(e.target.checked)}
                disabled={isAnalyzing}
                className="h-3.5 w-3.5 rounded border-slate-600 bg-slate-950 accent-indigo-500"
              />
              <span>Include test files in graph</span>
            </label>
            <span className="text-[11px] text-slate-500">
              Supports Python, TypeScript, JavaScript, Go, Rust &amp; more
            </span>
          </div>
        </form>

        {/* Error Alert */}
        {error && (
          <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <div>
              <div className="font-semibold text-rose-100">
                Analysis failed
              </div>
              <p className="mt-0.5 text-rose-200/90">{error}</p>
            </div>
          </div>
        )}

        {/* 1-Click Examples */}
        <div className="space-y-3">
          <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-slate-500">
            <span>Try an example repository</span>
            <span className="font-normal normal-case text-slate-500">
              1-click analysis
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {examples.map((ex) => (
              <button
                key={ex.url}
                type="button"
                disabled={isAnalyzing}
                onClick={() => onSelectExample(ex)}
                className="group flex flex-col items-start rounded-xl border border-slate-800/90 bg-[#0f1624]/80 p-4 text-left transition hover:border-indigo-500/50 hover:bg-[#131c2e] disabled:opacity-50"
              >
                <div className="flex w-full items-center justify-between">
                  <span className="font-mono text-xs font-semibold text-indigo-300 group-hover:text-indigo-200">
                    {ex.name}
                  </span>
                  <ArrowRight className="h-3.5 w-3.5 text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-indigo-400" />
                </div>
                <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-slate-400">
                  {ex.description}
                </p>
              </button>
            ))}
          </div>
        </div>

        {/* Feature highlights */}
        <div className="grid gap-3 pt-2 sm:grid-cols-3">
          <div className="rounded-xl border border-slate-800/70 bg-slate-900/40 p-4">
            <Network className="h-4 w-4 text-cyan-400" />
            <h3 className="mt-2 text-xs font-semibold text-slate-200">
              Multi-Layout Graph
            </h3>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
              Switch between Dagre, Force-Directed, and Concentric views with
              hub scaling and PNG export.
            </p>
          </div>
          <div className="rounded-xl border border-slate-800/70 bg-slate-900/40 p-4">
            <Sparkles className="h-4 w-4 text-indigo-400" />
            <h3 className="mt-2 text-xs font-semibold text-slate-200">
              Gemini AI Guide
            </h3>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
              Generate architecture overviews, reading orders, and module-level
              explanations on demand.
            </p>
          </div>
          <div className="rounded-xl border border-slate-800/70 bg-slate-900/40 p-4">
            <Code2 className="h-4 w-4 text-emerald-400" />
            <h3 className="mt-2 text-xs font-semibold text-slate-200">
              Symbols &amp; Code
            </h3>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
              Jump directly from dependency connections or extracted symbols to
              highlighted source lines.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
