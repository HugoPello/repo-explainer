import { useEffect, useRef, useState } from 'react';
import { Highlight, themes, type Language } from 'prism-react-renderer';
import { AlertTriangle, Check, Copy } from 'lucide-react';
import type { FileContentResponse } from '../types/graph';

interface CodeViewerProps {
  file: FileContentResponse;
  highlightLine: number | null;
}

function mapPrismLanguage(lang: string): Language {
  const normalized = lang.toLowerCase().trim();
  const map: Record<string, string> = {
    ts: 'typescript',
    typescript: 'typescript',
    tsx: 'tsx',
    js: 'javascript',
    javascript: 'javascript',
    jsx: 'jsx',
    py: 'python',
    python: 'python',
    go: 'go',
    rs: 'rust',
    rust: 'rust',
    json: 'json',
    yaml: 'yaml',
    yml: 'yaml',
    md: 'markdown',
    markdown: 'markdown',
    css: 'css',
    scss: 'scss',
    html: 'markup',
    xml: 'markup',
    sh: 'bash',
    bash: 'bash',
    shell: 'bash',
    sql: 'sql',
    cpp: 'cpp',
    c: 'c',
    java: 'java',
    kotlin: 'kotlin',
    ruby: 'ruby',
    php: 'php',
    swift: 'swift',
  };
  return (map[normalized] ?? 'typescript') as Language;
}

export default function CodeViewer({ file, highlightLine }: CodeViewerProps) {
  const [copied, setCopied] = useState(false);
  const lineRefs = useRef<Map<number, HTMLDivElement>>(new Map());

  useEffect(() => {
    if (!highlightLine) return;
    const el = lineRefs.current.get(highlightLine);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [highlightLine, file.path]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(file.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failures
    }
  };

  const prismLang = mapPrismLanguage(file.language);

  return (
    <div className="flex h-full flex-col">
      {file.truncated && (
        <div className="mb-2.5 flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-200">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
          <span>
            This file was truncated by the server ({file.lines.toLocaleString()}{' '}
            total lines).
          </span>
        </div>
      )}

      <div className="mb-2 flex items-center justify-between text-[11px] text-slate-400">
        <span className="font-mono">
          {file.language} · {file.lines.toLocaleString()} lines
        </span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 transition hover:border-slate-700 hover:text-white"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-emerald-400" />
              <span className="text-emerald-300">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>

      <div className="flex-1 overflow-auto rounded-xl border border-slate-800/90 bg-[#070b13]">
        <Highlight theme={themes.nightOwl} code={file.content} language={prismLang}>
          {({ style, tokens, getLineProps, getTokenProps }) => (
            <pre
              style={{ ...style, backgroundColor: 'transparent' }}
              className="m-0 py-3 font-mono text-[11.5px] leading-5"
            >
              {tokens.map((line, i) => {
                const lineNumber = i + 1;
                const isHighlighted = highlightLine === lineNumber;
                const lineProps = getLineProps({ line });
                return (
                  <div
                    key={lineNumber}
                    ref={(el) => {
                      if (el) {
                        lineRefs.current.set(lineNumber, el);
                      } else {
                        lineRefs.current.delete(lineNumber);
                      }
                    }}
                    {...lineProps}
                    className={`flex px-3 ${
                      isHighlighted
                        ? 'bg-indigo-500/20 ring-1 ring-inset ring-indigo-500/40'
                        : 'hover:bg-slate-800/35'
                    }`}
                  >
                    <span className="mr-4 w-9 shrink-0 select-none text-right text-[10.5px] text-slate-600">
                      {lineNumber}
                    </span>
                    <span className="whitespace-pre">
                      {line.map((token, key) => (
                        <span key={key} {...getTokenProps({ token })} />
                      ))}
                    </span>
                  </div>
                );
              })}
            </pre>
          )}
        </Highlight>
      </div>
    </div>
  );
}
