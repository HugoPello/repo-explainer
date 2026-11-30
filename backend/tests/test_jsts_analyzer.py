from app.services.analyzer import analyze_repository
from app.services.analyzer.jsts_analyzer import parse_jsonc

from .conftest import write_tree

TSCONFIG = """{
  // comments and trailing commas are allowed
  "compilerOptions": {
    "baseUrl": ".",
    "paths": { "@/*": ["src/*"], "~lib": ["src/lib/index.ts"], },
  },
}"""


def _edges(result):
    return {(e.source, e.target): e.symbols for e in result.edges}


def test_tsconfig_alias_index_tsx_and_reexports(tmp_path):
    write_tree(tmp_path, {
        "tsconfig.json": TSCONFIG,
        "package.json": '{"name": "web", "description": "Web app", "dependencies": {"react": "^19", "@tanstack/react-query": "^5"}}',
        "src/main.tsx": (
            "/**\n * Application bootstrap.\n */\nimport React from 'react';\n"
            "import { createRoot } from 'react-dom/client';\nimport { App } from '@/components/App';\n"
            "import '@/styles.css';\ncreateRoot(document.body).render(<App />);\n"
        ),
        "src/components/App.tsx": (
            "import { Button, type ButtonProps } from './ui';\nimport * as api from '@/lib';\n"
            "import cfg from '~lib';\nexport function App() { return <Button />; }\nexport const Title = 'x';\n"
        ),
        "src/components/ui/index.ts": "export { Button } from './Button';\nexport * from './types';\n",
        "src/components/ui/Button.tsx": "// A reusable button.\nexport default function Button() { return <button/>; }\n",
        "src/components/ui/types.ts": "export interface ButtonProps { label: string }\nexport type Size = 'sm' | 'lg';\nexport enum Color { Red }\n",
        "src/lib/index.ts": (
            "import { z } from 'zod';\nimport fs from 'node:fs';\nimport path from 'path';\n"
            "export const client = () => fetch('/api');\nexport class Api {}\n"
        ),
        "src/lib/legacy.js": "const util = require('./util');\nconst lazy = () => import('./lazy.mjs');\nmodule.exports = { util };\n",
        "src/lib/util.js": "function helper() {}\nmodule.exports = { helper };\n",
        "src/lib/lazy.mjs": "export const x = 1;\n",
        "src/lib/esm.ts": "import { client } from './index.js';\n",
        "src/types.d.ts": "declare const x: number;\n",
    })
    result = analyze_repository(tmp_path)
    edges = _edges(result)

    assert edges[("src/main.tsx", "src/components/App.tsx")] == ["App"]
    assert edges[("src/components/App.tsx", "src/components/ui/index.ts")] == ["Button", "ButtonProps"]
    assert edges[("src/components/App.tsx", "src/lib/index.ts")] == ["*", "cfg"]
    assert edges[("src/components/ui/index.ts", "src/components/ui/Button.tsx")] == ["Button"]
    assert edges[("src/components/ui/index.ts", "src/components/ui/types.ts")] == ["*"]
    assert ("src/lib/legacy.js", "src/lib/util.js") in edges
    assert ("src/lib/legacy.js", "src/lib/lazy.mjs") in edges
    assert edges[("src/lib/esm.ts", "src/lib/index.ts")] == ["client"]

    nodes = {n.path: n for n in result.nodes}
    assert "src/types.d.ts" not in nodes
    assert nodes["src/main.tsx"].summary_hint == "Application bootstrap."
    assert nodes["src/main.tsx"].language == "typescript"
    assert nodes["src/main.tsx"].role == "entrypoint"
    assert nodes["src/main.tsx"].external_imports == ["react", "react-dom"]
    assert nodes["src/lib/index.ts"].external_imports == ["zod"]
    assert nodes["src/components/ui/Button.tsx"].summary_hint == "A reusable button."
    assert nodes["src/components/ui/Button.tsx"].role == "ui"
    kinds = {s.name: s.kind for s in nodes["src/components/ui/types.ts"].symbols}
    assert kinds == {"ButtonProps": "interface", "Size": "interface", "Color": "class"}
    lib_syms = {s.name: (s.kind, s.line) for s in nodes["src/lib/index.ts"].symbols}
    assert lib_syms == {"client": ("function", 4), "Api": ("class", 5)}
    assert nodes["src/components/ui/index.ts"].in_degree == 1
    assert result.stats.languages == {"typescript": 7, "javascript": 3}
    assert result.stats.external_dependencies == ["@tanstack/react-query", "react"]
    assert result.manifest_description == "Web app"


def test_nested_tsconfig_with_extends(tmp_path):
    write_tree(tmp_path, {
        "tsconfig.base.json": '{"compilerOptions": {"paths": {"@shared/*": ["packages/shared/src/*"]}}}',
        "apps/web/tsconfig.json": '{"extends": "../../tsconfig.base.json", "compilerOptions": {}}',
        "apps/web/src/page.ts": "import { fmt } from '@shared/format';\n",
        "packages/shared/src/format.ts": "export function fmt() {}\n",
    })
    result = analyze_repository(tmp_path)
    assert ("apps/web/src/page.ts", "packages/shared/src/format.ts") in _edges(result)


def test_parse_jsonc_keeps_urls_in_strings():
    assert parse_jsonc('{"a": "http://x//y", /* c */ "b": [1,],}') == {"a": "http://x//y", "b": [1]}
