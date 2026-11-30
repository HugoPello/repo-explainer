import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  Compass,
  Cpu,
  KeyRound,
  Layers,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import {
  ApiError,
  explainRepo,
  isApiKeyError,
  isModelError,
  isPermissionError,
} from '../api/client';
import type {
  AnalyzeResponse,
  ExplainRepoResponse,
} from '../types/graph';

interface RepoOverviewModalProps {
  isOpen: boolean;
  onClose: () => void;
  repoData: AnalyzeResponse;
  cachedOverview: ExplainRepoResponse | undefined;
  onCacheOverview: (repoId: string, data: ExplainRepoResponse) => void;
  onSelectNodeByPath: (path: string) => void;
  onOpenApiKeyModal: () => void;
}

export function RepoOverviewModal({
  isOpen,
  onClose,
  repoData,
  cachedOverview,
  onCacheOverview,
  onSelectNodeByPath,
  onOpenApiKeyModal,
}: RepoOverviewModalProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{ status: number; message: string } | null>(
    null,
  );

  const nodePathSet = useMemo(
    () => new Set(repoData.nodes.map((n) => n.path)),
    [repoData.nodes],
  );

  const loadOverview = useCallback(
    async (forceRefresh = false) => {
      setLoading(true);
      setError(null);
      try {
        const res = await explainRepo({
          repo_id: repoData.repo_id,
          refresh: forceRefresh,
        });
        onCacheOverview(repoData.repo_id, res);
      } catch (err) {
        if (err instanceof ApiError) {
          setError({ status: err.status, message: err.detail });
        } else {
          setError({
            status: 500,
            message:
              err instanceof Error
                ? err.message
                : 'Failed to generate architecture guide.',
          });
        }
      } finally {
        setLoading(false);
      }
    },
    [repoData.repo_id, onCacheOverview],
  );

  useEffect(() => {
    if (isOpen && !cachedOverview && !loading && !error) {
      void loadOverview();
    }
  }, [isOpen, cachedOverview, loading, error, loadOverview]);

  if (!isOpen) return null;

  const handleJump = (path: string) => {
    onSelectNodeByPath(path);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-800 bg-[#0f1624] shadow-2xl shadow-black/70"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-800/80 px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-400 ring-1 ring-indigo-500/30">
              <Sparkles className="h-4.5 w-4.5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">
                AI Architecture Guide
              </h2>
              <p className="font-mono text-xs text-slate-400">
                {repoData.owner}/{repoData.name} @ {repoData.branch}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {cachedOverview && (
              <button
                type="button"
                onClick={() => void loadOverview(true)}
                disabled={loading}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-800 hover:text-white disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`}
                />
                <span>Regenerate</span>
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
              aria-label="Close modal"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6">
          {loading && (
            <div className="space-y-4 py-6">
              <div className="flex items-center justify-center gap-2.5 text-sm text-indigo-300">
                <Loader2 className="h-5 w-5 animate-spin" />
                <span>Synthesizing repository architecture with Gemini…</span>
              </div>
              <div className="mx-auto max-w-xl space-y-3 animate-pulse pt-2">
                <div className="h-4 w-2/3 rounded bg-slate-800" />
                <div className="h-3 w-full rounded bg-slate-800" />
                <div className="h-3 w-5/6 rounded bg-slate-800" />
                <div className="grid grid-cols-2 gap-3 pt-2">
                  <div className="h-24 rounded-xl bg-slate-800/70" />
                  <div className="h-24 rounded-xl bg-slate-800/70" />
                </div>
              </div>
            </div>
          )}

          {error && !loading && (() => {
            const apiKeyErr = isApiKeyError(error.status, error.message);
            const permissionErr =
              !apiKeyErr && isPermissionError(error.status, error.message);
            const modelErr =
              !apiKeyErr &&
              !permissionErr &&
              isModelError(error.status, error.message);
            const errorTitle = apiKeyErr
              ? error.status === 400
                ? 'Gemini API Key Required'
                : 'Invalid Gemini API Key (401)'
              : permissionErr
                ? 'Gemini Permission / Tier Denied (403)'
                : modelErr
                  ? 'Gemini Model Unavailable'
                  : 'Failed to generate AI Architecture Guide';

            return (
              <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-5 text-xs text-rose-200">
                <div className="flex items-start gap-3">
                  <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
                  <div className="space-y-2.5">
                    <div className="text-sm font-semibold text-rose-100">
                      {errorTitle}
                    </div>
                    <p className="leading-relaxed text-rose-200/90">
                      {error.message}
                    </p>
                    <div className="flex flex-wrap gap-2 pt-1">
                      {apiKeyErr && (
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onOpenApiKeyModal();
                          }}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500"
                        >
                          <KeyRound className="h-3.5 w-3.5" />
                          <span>Set Gemini API Key</span>
                        </button>
                      )}
                      {permissionErr && (
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onOpenApiKeyModal();
                          }}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500"
                        >
                          <ShieldAlert className="h-3.5 w-3.5" />
                          <span>Verify Key / Switch Model</span>
                        </button>
                      )}
                      {modelErr && (
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onOpenApiKeyModal();
                          }}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500"
                        >
                          <Cpu className="h-3.5 w-3.5" />
                          <span>Change Model in Settings</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void loadOverview()}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-800"
                      >
                        Try Again
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            );
          })()}

          {cachedOverview && !loading && (
            <div className="space-y-6">
              {/* Pattern & Model Badges */}
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/35 bg-cyan-500/15 px-3 py-1 text-xs font-semibold text-cyan-200">
                  <Layers className="h-3.5 w-3.5" />
                  {cachedOverview.architecture_pattern}
                </span>
                <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 font-mono text-[11px] text-slate-300">
                  {cachedOverview.model}
                </span>
                {cachedOverview.cached && (
                  <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300">
                    Cached
                  </span>
                )}
              </div>

              {/* Overview */}
              <div className="rounded-xl border border-slate-800/80 bg-[#090d16]/80 p-4">
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Overview
                </h3>
                <p className="text-sm leading-relaxed text-slate-200">
                  {cachedOverview.overview}
                </p>
              </div>

              {/* Entrypoints & Core Modules */}
              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-2.5">
                  <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-rose-400">
                    <Compass className="h-3.5 w-3.5" />
                    <span>Key Entrypoints</span>
                  </h3>
                  <div className="space-y-2">
                    {cachedOverview.key_entrypoints.map((ep, idx) => {
                      const clickable = nodePathSet.has(ep.path);
                      return (
                        <button
                          key={`${ep.path}-${idx}`}
                          type="button"
                          disabled={!clickable}
                          onClick={() => handleJump(ep.path)}
                          className={`w-full rounded-xl border p-3 text-left transition ${
                            clickable
                              ? 'cursor-pointer border-slate-800 bg-slate-900/60 hover:border-indigo-500/50 hover:bg-slate-900'
                              : 'cursor-default border-slate-800/60 bg-slate-900/30'
                          }`}
                        >
                          <div className="truncate font-mono text-xs font-semibold text-indigo-300">
                            {ep.path}
                          </div>
                          <p className="mt-1 text-xs leading-relaxed text-slate-400">
                            {ep.why}
                          </p>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-2.5">
                  <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-indigo-400">
                    <Cpu className="h-3.5 w-3.5" />
                    <span>Core Modules</span>
                  </h3>
                  <div className="space-y-2">
                    {cachedOverview.core_modules.map((mod, idx) => {
                      const clickable = nodePathSet.has(mod.path);
                      return (
                        <button
                          key={`${mod.path}-${idx}`}
                          type="button"
                          disabled={!clickable}
                          onClick={() => handleJump(mod.path)}
                          className={`w-full rounded-xl border p-3 text-left transition ${
                            clickable
                              ? 'cursor-pointer border-slate-800 bg-slate-900/60 hover:border-indigo-500/50 hover:bg-slate-900'
                              : 'cursor-default border-slate-800/60 bg-slate-900/30'
                          }`}
                        >
                          <div className="truncate font-mono text-xs font-semibold text-cyan-300">
                            {mod.path}
                          </div>
                          <p className="mt-1 text-xs leading-relaxed text-slate-400">
                            {mod.why}
                          </p>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Interactive Step-by-Step Reading Order */}
              {cachedOverview.reading_order.length > 0 && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-400">
                      <BookOpen className="h-3.5 w-3.5" />
                      <span>Recommended Reading Order</span>
                    </h3>
                    <span className="text-[11px] text-slate-500">
                      Click any step to focus in graph
                    </span>
                  </div>
                  <div className="space-y-2">
                    {cachedOverview.reading_order.map((item) => {
                      const clickable = nodePathSet.has(item.path);
                      return (
                        <button
                          key={`${item.step}-${item.path}`}
                          type="button"
                          disabled={!clickable}
                          onClick={() => handleJump(item.path)}
                          className={`group flex w-full items-start gap-3 rounded-xl border p-3 text-left transition ${
                            clickable
                              ? 'cursor-pointer border-slate-800 bg-slate-900/60 hover:border-emerald-500/50 hover:bg-emerald-500/5'
                              : 'cursor-default border-slate-800/60 bg-slate-900/30'
                          }`}
                        >
                          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-indigo-500/20 font-mono text-xs font-bold text-indigo-300 ring-1 ring-indigo-500/30 group-hover:bg-emerald-500/20 group-hover:text-emerald-300 group-hover:ring-emerald-500/30">
                            {item.step}
                          </span>
                          <div className="min-w-0 flex-1">
                            <div className="truncate font-mono text-xs font-semibold text-slate-100 group-hover:text-white">
                              {item.path}
                            </div>
                            <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
                              {item.reason}
                            </p>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
