"use client";

import Editor, { loader, type BeforeMount } from "@monaco-editor/react";
import type { Finding } from "@pineflow/api-client";
import { CircleAlert, CircleCheck, TriangleAlert } from "lucide-react";
import { Skeleton } from "@/components/ui/surface";
import { diffLines } from "@/lib/format";
import { cn } from "@/lib/utils";

loader.config({ paths: { vs: "/monaco/vs" } }); // Copied by scripts/copy-monaco.mjs.

const beforeMount: BeforeMount = (monaco) => {
  if (monaco.languages.getLanguages().some(({ id }: { id: string }) => id === "pine")) return;
  monaco.languages.register({ id: "pine" });
  monaco.languages.setLanguageConfiguration("pine", { comments: { lineComment: "//" }, brackets: [["(", ")"], ["[", "]"]] });
  monaco.languages.setMonarchTokensProvider("pine", {
    keywords: ["if", "else", "for", "to", "by", "while", "switch", "var", "varip", "and", "or", "not", "import", "export", "method", "type", "enum", "true", "false", "na", "int", "float", "bool", "string", "color"],
    tokenizer: {
      root: [
        [/\/\/.*$/, "comment"],
        [/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/, "string"],
        [/\d+(\.\d+)?/, "number"],
        [/\b(ta|strategy|input|request|math|str|color|syminfo|timeframe|barstate|barmerge|plot)\b/, "type"],
        [/[a-zA-Z_]\w*/, { cases: { "@keywords": "keyword", "@default": "identifier" } }],
      ],
    },
  });
  // Monaco needs a literal color, so it is read from the theme.
  const background = getComputedStyle(document.documentElement).getPropertyValue("--color-surface").trim();
  monaco.editor.defineTheme("pineflow", { base: "vs-dark", inherit: true, rules: [], colors: { "editor.background": background } });
};

export function PineEditor({ value, onChange, height = "100%" }: { value: string; onChange?: (value: string) => void; height?: string }) {
  return (
    <Editor
      height={height} language="pine" theme="pineflow" value={value} beforeMount={beforeMount} loading={<Skeleton className="h-full w-full" />}
      onChange={(text) => onChange?.(text ?? "")}
      options={{ readOnly: !onChange, minimap: { enabled: false }, fontSize: 12, fontFamily: "var(--font-jetbrains), monospace", scrollBeyondLastLine: false, automaticLayout: true, ariaLabel: "Pine Script code" }}
    />
  );
}

export function Findings({ findings }: { findings: Finding[] }) {
  return (
    <div className="space-y-2 text-xs">
      {findings.length === 0 && <p className="flex gap-2 text-positive"><CircleCheck className="size-4 shrink-0" aria-hidden />Static checks passed</p>}
      {findings.map((finding, index) => {
        const error = finding.severity === "ERROR";
        const Icon = error ? CircleAlert : TriangleAlert;
        return (
          <p key={index} className={cn("flex gap-2", error ? "text-negative-text" : "text-warning")}>
            <Icon className="size-4 shrink-0" aria-hidden /><span>{error ? "Error" : "Warning"}{finding.line ? `, line ${finding.line}` : ""}: {finding.message}</span>
          </p>
        );
      })}
      <p className="text-muted">Static checks don&apos;t prove the script compiles. Only TradingView can confirm that.</p>
    </div>
  );
}

export function CodeDiff({ before, after }: { before: string; after: string }) {
  const lines = diffLines(before, after);
  if (lines.every((line) => line.kind === "same")) return <p className="p-4 text-muted">The code is identical.</p>;
  return (
    <div className="max-h-[32rem] overflow-auto rounded-lg border bg-surface font-mono text-xs leading-5" tabIndex={0} role="region" aria-label="Code differences">
      {lines.map((line, index) => (
        <div key={index} className={cn("flex px-3 whitespace-pre", line.kind === "added" && "bg-positive/15", line.kind === "removed" && "bg-negative/15")}>
          <span className="w-5 shrink-0 select-none">{line.kind === "added" ? "+" : line.kind === "removed" ? "\u2212" : " "}</span>{line.text}
        </div>
      ))}
    </div>
  );
}
