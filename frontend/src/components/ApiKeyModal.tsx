import { useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import {
  ApiError,
  fetchAvailableModels,
  sanitizeApiKeyInput,
} from '../api/client';
import type { ModelInfo } from '../types/graph';

const FALLBACK_DEFAULT_MODEL = 'gemini-3.8-flash';

const DEFAULT_FREE_TIER_MODELS: Array<{ id: string; badge?: string }> = [
  { id: 'gemini-3.8-flash', badge: 'Free Tier · Default' },
  { id: 'gemini-4-hydrogen', badge: 'Free Tier' },
  { id: 'gemini-3.5-flash', badge: 'Free Tier' },
  { id: 'gemini-3.5-flash-lite', badge: 'Free Tier' },
];

interface ApiKeyModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentKey: string | null;
  currentModel: string | null;
  serverConfigured: boolean;
  defaultModel: string | null;
  onSaveKey: (key: string | null) => void;
  onSaveModel: (model: string | null) => void;
}

export function ApiKeyModal({
  isOpen,
  onClose,
  currentKey,
  currentModel,
  serverConfigured,
  defaultModel,
  onSaveKey,
  onSaveModel,
}: ApiKeyModalProps) {
  const [draft, setDraft] = useState(currentKey ?? '');
  const [modelDraft, setModelDraft] = useState(currentModel ?? '');
  const [showKey, setShowKey] = useState(false);

  // Live key verification & dynamic models state
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState<{
    status: number;
    message: string;
  } | null>(null);
  const [verifiedModels, setVerifiedModels] = useState<ModelInfo[] | null>(null);
  const [recommendedModel, setRecommendedModel] = useState<string | null>(null);
  const [autoSelectedRecommended, setAutoSelectedRecommended] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setDraft(currentKey ?? '');
      setModelDraft(currentModel ?? '');
      setShowKey(false);
      setVerifying(false);
      setVerifyError(null);
      setVerifiedModels(null);
      setRecommendedModel(null);
      setAutoSelectedRecommended(false);
    }
  }, [isOpen, currentKey, currentModel]);

  if (!isOpen) return null;

  const effectiveDefaultModel = defaultModel || FALLBACK_DEFAULT_MODEL;
  const activeModelPreview = modelDraft.trim() || effectiveDefaultModel;

  const modelPills: Array<{ id: string; badge?: string; title?: string }> =
    verifiedModels && verifiedModels.length > 0
      ? verifiedModels.map((m) => ({
          id: m.id,
          badge: m.id === recommendedModel ? 'Recommended' : undefined,
          title: m.description
            ? `${m.display_name} — ${m.description}`
            : m.display_name,
        }))
      : DEFAULT_FREE_TIER_MODELS;

  const handleVerifyKey = async () => {
    setVerifying(true);
    setVerifyError(null);
    setAutoSelectedRecommended(false);
    try {
      const sanitizedDraft = sanitizeApiKeyInput(draft);
      const res =
        !sanitizedDraft && serverConfigured
          ? await fetchAvailableModels()
          : await fetchAvailableModels(draft);
      setVerifiedModels(res.models);
      setRecommendedModel(res.recommended_model || res.default_model || null);

      const trimmedCurrent = modelDraft.trim();
      const inAvailable = res.models.some((m) => m.id === trimmedCurrent);
      if (!inAvailable && res.recommended_model) {
        setModelDraft(res.recommended_model);
        setAutoSelectedRecommended(true);
      }
    } catch (err) {
      setVerifiedModels(null);
      setRecommendedModel(null);
      if (err instanceof ApiError) {
        setVerifyError({ status: err.status, message: err.detail });
      } else {
        setVerifyError({
          status: 500,
          message:
            err instanceof Error
              ? err.message
              : 'Unable to verify API key or load models.',
        });
      }
    } finally {
      setVerifying(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleanedKey = sanitizeApiKeyInput(draft);
    onSaveKey(cleanedKey ? cleanedKey : null);
    onSaveModel(modelDraft.trim() ? modelDraft.trim() : null);
    onClose();
  };

  const handleClearKey = () => {
    setDraft('');
    setVerifyError(null);
    setVerifiedModels(null);
    setRecommendedModel(null);
    setAutoSelectedRecommended(false);
    onSaveKey(null);
  };

  const handleResetModel = () => {
    setModelDraft('');
    setAutoSelectedRecommended(false);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-xl border border-slate-800 bg-[#0f1624] shadow-2xl shadow-black/60"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-800/80 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400 ring-1 ring-indigo-500/30">
              <KeyRound className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Gemini Settings
              </h2>
              <p className="text-xs text-slate-400">
                Optional API key &amp; model override for AI explanations
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-200"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
          <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 text-xs text-slate-300">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Backend LLM status</span>
              <span
                className={`inline-flex items-center gap-1.5 font-medium ${
                  serverConfigured ? 'text-emerald-400' : 'text-amber-400'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    serverConfigured ? 'bg-emerald-400' : 'bg-amber-400'
                  }`}
                />
                {serverConfigured ? 'Configured on server' : 'Not set on server'}
              </span>
            </div>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="text-slate-400">Default model</span>
              <span className="font-mono text-[11px] text-slate-200">
                {effectiveDefaultModel}
              </span>
            </div>
            {currentModel && (
              <div className="mt-1.5 flex items-center justify-between">
                <span className="text-slate-400">Active override</span>
                <span className="font-mono text-[11px] text-indigo-300">
                  {currentModel}
                </span>
              </div>
            )}
          </div>

          {/* API Key Input & Live Verification */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor="gemini-api-key-input"
                className="block text-xs font-medium text-slate-300"
              >
                Personal Gemini API Key
              </label>
              <button
                type="button"
                onClick={() => void handleVerifyKey()}
                disabled={verifying || (!draft.trim() && !serverConfigured)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1 text-[11px] font-medium text-indigo-200 transition hover:bg-indigo-500/25 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {verifying ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <ShieldCheck className="h-3 w-3" />
                )}
                <span>
                  {verifying ? 'Verifying…' : 'Verify Key & Load Models'}
                </span>
              </button>
            </div>
            <div className="relative">
              <input
                id="gemini-api-key-input"
                type={showKey ? 'text' : 'password'}
                value={draft}
                onChange={(e) => {
                  setDraft(e.target.value);
                  if (verifyError) setVerifyError(null);
                  if (verifiedModels) {
                    setVerifiedModels(null);
                    setRecommendedModel(null);
                    setAutoSelectedRecommended(false);
                  }
                }}
                placeholder="AIzaSy..."
                autoComplete="off"
                spellCheck={false}
                className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] py-2 pl-3 pr-10 font-mono text-xs text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
              />
              <button
                type="button"
                onClick={() => setShowKey((prev) => !prev)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 transition hover:text-slate-200"
                aria-label={showKey ? 'Hide API key' : 'Show API key'}
              >
                {showKey ? (
                  <EyeOff className="h-4 w-4" />
                ) : (
                  <Eye className="h-4 w-4" />
                )}
              </button>
            </div>

            {verifiedModels && (
              <div className="flex items-start gap-2 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                <div className="space-y-0.5">
                  <div className="font-medium text-emerald-100">
                    API key verified — {verifiedModels.length} models available for
                    your account
                  </div>
                  {autoSelectedRecommended && recommendedModel && (
                    <p className="text-[11px] text-emerald-200/85">
                      Selected recommended model{' '}
                      <code className="font-mono text-emerald-100">
                        {recommendedModel}
                      </code>
                      .
                    </p>
                  )}
                </div>
              </div>
            )}

            {verifyError && (
              <div className="flex items-start gap-2 rounded-lg border border-rose-500/35 bg-rose-500/10 px-3 py-2.5 text-xs text-rose-200">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                <div className="min-w-0 space-y-0.5">
                  <div className="font-semibold text-rose-100">
                    Verification failed
                    {verifyError.status ? ` (HTTP ${verifyError.status})` : ''}
                  </div>
                  <p className="break-words leading-relaxed text-rose-200/90">
                    {verifyError.message}
                  </p>
                </div>
              </div>
            )}

            <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-slate-400">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
              Stored exclusively in your browser&apos;s{' '}
              <code className="font-mono text-slate-300">sessionStorage</code>{' '}
              and forwarded via{' '}
              <code className="font-mono text-slate-300">X-Gemini-Api-Key</code>
              . Cleared automatically when you close this tab.
            </p>
          </div>

          {/* Model Override Section */}
          <div className="space-y-2 border-t border-slate-800/80 pt-3.5">
            <div className="flex items-center justify-between">
              <label
                htmlFor="gemini-model-input"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300"
              >
                <Cpu className="h-3.5 w-3.5 text-indigo-400" />
                <span>
                  Gemini Model Override
                  {verifiedModels ? ' (Live Account Models)' : ''}
                </span>
              </label>
              {modelDraft.trim() && (
                <button
                  type="button"
                  onClick={handleResetModel}
                  className="inline-flex items-center gap-1 text-[11px] text-slate-400 transition hover:text-slate-200"
                >
                  <RotateCcw className="h-3 w-3" />
                  <span>Use default</span>
                </button>
              )}
            </div>

            <div className="flex max-h-36 flex-wrap gap-1.5 overflow-y-auto pr-0.5">
              {modelPills.map((item) => {
                const isSelected = modelDraft.trim() === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    title={item.title}
                    onClick={() => {
                      setModelDraft(isSelected ? '' : item.id);
                      setAutoSelectedRecommended(false);
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 font-mono text-[11px] transition ${
                      isSelected
                        ? 'border-indigo-500/70 bg-indigo-500/20 text-indigo-200'
                        : 'border-slate-800 bg-slate-900/70 text-slate-300 hover:border-slate-700 hover:text-white'
                    }`}
                  >
                    <span>{item.id}</span>
                    {item.badge && (
                      <span className="rounded bg-indigo-500/25 px-1 py-0.5 font-sans text-[9px] font-semibold uppercase tracking-wide text-indigo-200">
                        {item.badge}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            <input
              id="gemini-model-input"
              type="text"
              value={modelDraft}
              onChange={(e) => {
                setModelDraft(e.target.value);
                setAutoSelectedRecommended(false);
              }}
              placeholder={`Leave blank for server default (${effectiveDefaultModel})`}
              autoComplete="off"
              spellCheck={false}
              className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
            />
            <p className="text-[11px] text-slate-400">
              Requests will use{' '}
              <code className="font-mono text-slate-200">
                {activeModelPreview}
              </code>
              {!modelDraft.trim() && ' (server default)'}.
            </p>
          </div>

          <div className="flex items-center justify-between pt-2">
            {currentKey ? (
              <button
                type="button"
                onClick={handleClearKey}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Clear key
              </button>
            ) : (
              <span />
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-slate-700 px-3.5 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white shadow-sm shadow-indigo-500/30 transition hover:bg-indigo-500"
              >
                Save Settings
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
