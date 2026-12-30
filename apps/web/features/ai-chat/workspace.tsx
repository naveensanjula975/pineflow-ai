"use client";

import type { ChatMessage, Conversation, GenerationResult, Page, Specification, Strategy, StrategyVersion } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Copy, Download, PanelRightClose, PanelRightOpen, Send } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type PointerEvent } from "react";
import { toast } from "sonner";
import { EmptyState } from "@/components/shared/states";
import { Button, buttonStyles } from "@/components/ui/button";
import { Select, Textarea } from "@/components/ui/form";
import { Status } from "@/components/ui/surface";
import { Findings, PineEditor } from "@/features/strategies/code-view";
import { api } from "@/lib/api";
import { cn, copyText, downloadText } from "@/lib/utils";
import { useUi } from "@/stores/ui";
import { SpecificationCard } from "./specification-card";

type Intent = "strategy" | "ask" | "fix";
const INTENTS: Record<Intent, { name: string; placeholder: string }> = {
  strategy: { name: "Describe or change", placeholder: "Describe the entry, exit, stop, target, symbol and timeframe" },
  ask: { name: "Ask a question", placeholder: "Ask about the strategy or its code" },
  fix: { name: "Fix compiler errors", placeholder: "Paste the exact errors from TradingView's Pine Editor" },
};
const EXAMPLE = "Create a momentum strategy using CPR pivots, EMA 9 and EMA 21 crossover, and RSI above 50, on a 15-minute chart. Stop loss 2%, take profit 5%.";

export function ChatWorkspace() {
  const router = useRouter();
  const client = useQueryClient();
  const conversationId = useSearchParams().get("c");
  const { codePanelOpen, codePanelWidth, set } = useUi();
  const [intent, setIntent] = useState<Intent>("strategy");
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [stream, setStream] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);

  const conversations = useQuery({ queryKey: ["conversations"], queryFn: () => api.get<Page<Conversation>>("/conversations", { limit: 100 }) });
  const conversation = useQuery({
    queryKey: ["conversations", conversationId], enabled: !!conversationId,
    queryFn: () => api.get<Conversation>(`/conversations/${conversationId}`),
  });
  const messages = useQuery({
    queryKey: ["messages", conversationId], enabled: !!conversationId,
    queryFn: () => api.get<Page<ChatMessage>>(`/conversations/${conversationId}/messages`, { limit: 200 }),
  });
  const strategyId = conversationId ? conversation.data?.strategy_id : null;
  const versions = useQuery({
    queryKey: ["strategies", strategyId, "versions"], enabled: !!strategyId,
    queryFn: () => api.get<StrategyVersion[]>(`/strategies/${strategyId}/versions`),
  });
  const version = strategyId ? (versions.data?.find((item) => item.id === selected) ?? versions.data?.[0]) : undefined;
  const items = (conversationId && messages.data?.items) || [];
  const lastSpecification = items.findLast((message) => message.kind === "SPECIFICATION")?.id;

  useEffect(() => {
    // Newer browsers return a promise from scrollIntoView, and React would try to call it as a cleanup function.
    void end.current?.scrollIntoView({ block: "end" });
  }, [items.length, stream, pending]);

  const refresh = () => Promise.all(["conversations", "messages", "strategies"].map((key) => client.invalidateQueries({ queryKey: [key] })));

  async function ensureConversation(text: string): Promise<string> {
    if (conversationId) return conversationId;
    const created = await api.post<Conversation>("/conversations", { title: text.slice(0, 80) });
    router.replace(`/chat?c=${created.id}`);
    return created.id;
  }

  const send = useMutation({
    mutationFn: async (text: string) => {
      const id = await ensureConversation(text);
      if (intent === "ask") return void (await api.chat(id, text, (delta) => setStream((value) => value + delta)));
      if (intent === "fix") {
        if (!version) throw new Error("Generate a script before asking for a fix");
        const result = await api.post<GenerationResult>("/ai/fix-pine", { conversation_id: id, version_id: version.id, compiler_errors: text });
        return setSelected(result.version.id);
      }
      await api.post<ChatMessage>("/ai/extract-specification", { conversation_id: id, message: text });
    },
    onMutate: (text) => { setPending(text); setDraft(""); setStream(""); },
    onError: (_error, text) => setDraft(text),
    onSettled: async () => { await refresh(); setPending(null); setStream(""); },
  });
  const regenerate = useMutation({
    mutationFn: () => api.post<ChatMessage>("/ai/extract-specification", { conversation_id: conversationId }),
    onSettled: refresh,
  });
  const generate = useMutation({
    mutationFn: ({ messageId, acknowledged }: { messageId: string; acknowledged: boolean }) =>
      api.post<GenerationResult>("/ai/generate-pine", { conversation_id: conversationId, specification_message_id: messageId, acknowledge_open_questions: acknowledged }),
    onSuccess: (result) => { setSelected(result.version.id); set({ codePanelOpen: true }); toast.success(`Version ${result.version.version_number} saved`); },
    onSettled: refresh,
  });
  const saveDraft = useMutation({
    mutationFn: (spec: Specification) => api.post<Strategy>("/strategies", { name: spec.name, description: spec.description, conversation_id: conversationId }),
    onSuccess: () => toast.success("Draft saved to Strategies"),
    onSettled: refresh,
  });
  const busy = send.isPending || regenerate.isPending || generate.isPending || saveDraft.isPending;

  function submit() {
    const text = draft.trim();
    if (text && !busy) send.mutate(text);
  }

  function resize(event: PointerEvent<HTMLDivElement>) {
    if (event.buttons === 1) set({ codePanelWidth: Math.round(Math.min(Math.max(window.innerWidth - event.clientX, 320), window.innerWidth * 0.6)) });
  }

  return (
    <div className="-m-4 flex h-[calc(100vh-3.5rem)] sm:-m-6">
      <section aria-label="Conversation" className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b px-4 py-2">
          <Select aria-label="Conversation" className="max-w-72" value={conversationId ?? ""} onChange={(event) => { setSelected(null); router.push(event.target.value ? `/chat?c=${event.target.value}` : "/chat"); }}>
            <option value="">New conversation</option>
            {conversations.data?.items.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </Select>
          {version && <Link href={`/strategies/${version.strategy_id}`} className={cn(buttonStyles({ size: "sm" }), "ml-auto md:hidden")}>View code</Link>}
          <Button variant="ghost" size="icon" className="ml-auto hidden md:inline-flex" aria-label={codePanelOpen ? "Hide code panel" : "Show code panel"} onClick={() => set({ codePanelOpen: !codePanelOpen })}>
            {codePanelOpen ? <PanelRightClose /> : <PanelRightOpen />}
          </Button>
        </div>
        <div className="flex-1 overflow-y-auto px-4 py-6">
          <div className="mx-auto max-w-3xl space-y-5">
            {items.length === 0 && !pending && (
              <EmptyState icon={Bot} title="Describe a strategy to begin" action={<Button onClick={() => { setIntent("strategy"); setDraft(EXAMPLE); composer.current?.focus(); }}>Use an example</Button>}>
                You&apos;ll get a specification to check before any code is written.
              </EmptyState>
            )}
            {items.map((message) => (
              <div key={message.id} className={cn("space-y-3", message.role === "USER" && "flex justify-end")}>
                <p className={cn("whitespace-pre-wrap", message.role === "USER" && "max-w-[85%] rounded-xl bg-primary/20 px-4 py-2.5")}>{message.content}</p>
                {message.kind === "SPECIFICATION" && (
                  <SpecificationCard
                    specification={message.payload as Specification} current={message.id === lastSpecification} busy={busy}
                    onConfirm={(acknowledged) => generate.mutate({ messageId: message.id, acknowledged })}
                    onRequestChanges={() => { setIntent("strategy"); composer.current?.focus(); }}
                    onRegenerate={() => regenerate.mutate()}
                    onSaveDraft={strategyId ? undefined : () => saveDraft.mutate(message.payload as Specification)}
                  />
                )}
              </div>
            ))}
            {pending && <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-primary/20 px-4 py-2.5 whitespace-pre-wrap">{pending}</p>}
            {stream && <p className="whitespace-pre-wrap">{stream}</p>}
            {busy && !stream && <p role="status" className="animate-pulse text-muted">{generate.isPending ? "Writing Pine Script…" : "Working on it…"}</p>}
            <div ref={end} />
          </div>
        </div>
        <form className="border-t p-4" onSubmit={(event) => { event.preventDefault(); submit(); }}>
          <div className="mx-auto max-w-3xl">
            <div role="radiogroup" aria-label="What do you want to do?" className="mb-2 flex flex-wrap gap-1">
              {(Object.keys(INTENTS) as Intent[]).map((key) => (
                <label key={key} className={cn("cursor-pointer rounded-lg px-3 py-1 text-xs text-muted has-focus-visible:outline-2 has-focus-visible:outline-accent", intent === key && "bg-raised font-medium text-text", key === "fix" && !version && "cursor-not-allowed opacity-50")}>
                  <input type="radio" name="intent" className="sr-only" checked={intent === key} disabled={key === "fix" && !version} onChange={() => setIntent(key)} />{INTENTS[key].name}
                </label>
              ))}
            </div>
            <div className="flex items-end gap-2">
              <Textarea
                ref={composer} aria-label="Message" rows={3} maxLength={8000} value={draft} placeholder={INTENTS[intent].placeholder} className="resize-none"
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }}
              />
              <Button type="submit" variant="primary" size="icon" aria-label="Send" disabled={!draft.trim() || busy}><Send /></Button>
            </div>
            <p className="mt-2 text-xs text-muted">AI can make mistakes. Don&apos;t paste passwords or API keys.</p>
          </div>
        </form>
      </section>
      {codePanelOpen && (
        <aside aria-label="Pine Script" style={{ width: codePanelWidth }} className="relative hidden shrink-0 flex-col border-l bg-surface md:flex">
          <div
            role="separator" aria-orientation="vertical" aria-label="Resize code panel" aria-valuenow={codePanelWidth} aria-valuemin={320} aria-valuemax={1200} tabIndex={0}
            className="absolute inset-y-0 -left-1 z-10 w-2 cursor-col-resize touch-none hover:bg-accent/30"
            onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)} onPointerMove={resize}
            onKeyDown={(event) => { const step = event.key === "ArrowLeft" ? 32 : event.key === "ArrowRight" ? -32 : 0; if (step) set({ codePanelWidth: Math.min(1200, Math.max(320, codePanelWidth + step)) }); }}
          />
          {version ? (
            <>
              <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
                <Select aria-label="Version" className="w-32" value={version.id} onChange={(event) => setSelected(event.target.value)}>
                  {versions.data?.map((item) => <option key={item.id} value={item.id}>Version {item.version_number}</option>)}
                </Select>
                <Status value={version.validation_status} />
                <div className="ml-auto flex gap-1">
                  <Button size="icon" variant="ghost" aria-label="Copy code" onClick={async () => ((await copyText(version.pine_script)) ? toast.success("Code copied") : toast.error("Copying was blocked by the browser"))}><Copy /></Button>
                  <Button size="icon" variant="ghost" aria-label="Download .pine file" onClick={() => downloadText(`${version.specification.name.replace(/[^\w-]+/g, "-").toLowerCase()}-v${version.version_number}.pine`, version.pine_script)}><Download /></Button>
                </div>
              </div>
              <div className="min-h-0 flex-1"><PineEditor value={version.pine_script} /></div>
              <div className="space-y-3 border-t p-3">
                <Findings findings={version.validation_report} />
                <Link href={`/strategies/${version.strategy_id}`} className={cn(buttonStyles({ variant: "primary" }), "w-full")}>Open strategy to deploy</Link>
              </div>
            </>
          ) : (
            <p className="m-auto max-w-64 text-center text-muted">Your Pine Script will appear here after you confirm a specification.</p>
          )}
        </aside>
      )}
    </div>
  );
}
