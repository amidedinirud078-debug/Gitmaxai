"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Shell from "@/components/Shell";
import { api, streamRequest } from "@/lib/auth";

type Conversation = { id: string; title: string; model: string; archived_at: string | null; updated_at: string };
type Message = { id: string; role: "user" | "assistant"; content: string; model: string; status: string; error_code?: string | null };
type ModelsResponse = { models: { id: string; label: string }[]; default_model: string; provider_configured: boolean };

function MarkdownText({ content }: { content: string }) {
  const parts = content.split(/```/);
  return (
    <div className="space-y-2">
      {parts.map((part, index) => {
        if (index % 2 === 1) {
          const lines = part.replace(/^\w+\n/, "").split("\n");
          const code = lines.join("\n");
          return (
            <div key={index} className="overflow-hidden rounded-lg border border-white/10 bg-black/40">
              <div className="flex items-center justify-between border-b border-white/10 px-3 py-1 text-xs text-slate-400">
                <span>code</span>
                <button className="rounded px-2 py-0.5 hover:bg-white/10" onClick={() => navigator.clipboard?.writeText(code)}>Copy</button>
              </div>
              <pre className="overflow-x-auto p-3 text-xs"><code>{code}</code></pre>
            </div>
          );
        }
        return <p key={index} className="whitespace-pre-wrap break-words text-sm leading-6">{part}</p>;
      })}
    </div>
  );
}

export default function ChatPage() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [models, setModels] = useState<ModelsResponse | null>(null);
  const [model, setModel] = useState("");
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [search, setSearch] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(async () => {
    const query = new URLSearchParams();
    if (showArchived) query.set("archived", "true");
    if (search.trim()) query.set("q", search.trim());
    const list = await api<Conversation[]>(`/conversations?${query.toString()}`);
    setConversations(list);
  }, [showArchived, search]);

  useEffect(() => {
    api<ModelsResponse>("/models").then((data) => {
      setModels(data);
      setModel(data.default_model || data.models[0]?.id || "");
    }).catch(() => undefined);
  }, []);

  useEffect(() => {
    loadConversations().catch(() => undefined);
  }, [loadConversations]);

  useEffect(() => {
    const initial = new URLSearchParams(window.location.search).get("c");
    if (initial) openConversation(initial);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function openConversation(id: string) {
    try {
      const detail = await api<Conversation & { messages: Message[] }>(`/conversations/${id}`);
      setActiveId(id);
      setMessages(detail.messages);
      if (detail.model) setModel(detail.model);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to open conversation");
    }
  }

  function newChat() {
    abortRef.current?.abort();
    setActiveId(null);
    setMessages([]);
    setError("");
    setStreaming(false);
  }

  async function readStream(response: Response, conversationId: string | null) {
    if (!response.body) throw new Error("Streaming is not supported by this browser");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let currentConversation = conversationId;
    const placeholderId = "streaming-assistant";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop() ?? "";
      for (const raw of events) {
        const line = raw.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        let event: Record<string, string | number | undefined>;
        try {
          event = JSON.parse(line.slice(5).trim());
        } catch {
          continue;
        }
        if (event.type === "meta") {
          const id = String(event.conversation_id);
          if (!currentConversation) {
            currentConversation = id;
            setActiveId(id);
            await loadConversations().catch(() => undefined);
          }
        } else if (event.type === "delta") {
          const piece = String(event.content ?? "");
          setMessages((prev) => {
            const exists = prev.some((m) => m.id === placeholderId);
            if (!exists) return [...prev, { id: placeholderId, role: "assistant", content: piece, model, status: "streaming" }];
            return prev.map((m) => (m.id === placeholderId ? { ...m, content: m.content + piece } : m));
          });
        } else if (event.type === "done") {
          const id = String(event.message_id ?? placeholderId);
          setMessages((prev) => prev.map((m) => (m.id === placeholderId ? { ...m, id, status: "completed" } : m)));
        } else if (event.type === "cancelled") {
          setMessages((prev) => prev.map((m) => (m.id === placeholderId ? { ...m, status: "cancelled" } : m)));
        } else if (event.type === "error") {
          setError(String(event.message ?? "The provider returned an error."));
          setMessages((prev) => prev.map((m) => (m.id === placeholderId ? { ...m, status: "failed", error_code: String(event.code ?? "") } : m)));
        }
      }
    }
    void currentConversation;
  }

  async function send(regenerate = false) {
    if (streaming) return;
    if (!regenerate && !input.trim()) return;
    if (regenerate && !activeId) return;
    setError("");
    const prompt = input.trim();
    if (!regenerate) {
      setMessages((prev) => [...prev, { id: `local-${Date.now()}`, role: "user", content: prompt, model, status: "completed" }]);
      setInput("");
    }
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await streamRequest("/chat", {
        message: regenerate ? "" : prompt,
        conversation_id: activeId,
        model,
        stream: true,
        regenerate,
      }, controller.signal);
      await readStream(response, activeId);
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError(err instanceof Error ? err.message : "Chat request failed");
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  async function stop() {
    abortRef.current?.abort();
    if (activeId) {
      await api(`/conversations/${activeId}/cancel`, { method: "POST" }).catch(() => undefined);
    }
    setStreaming(false);
  }

  async function renameConversation(conversation: Conversation) {
    const title = window.prompt("New title", conversation.title);
    if (!title?.trim()) return;
    await api(`/conversations/${conversation.id}`, { method: "PATCH", body: { title: title.trim() } });
    await loadConversations();
  }

  async function archiveConversation(conversation: Conversation) {
    await api(`/conversations/${conversation.id}`, { method: "PATCH", body: { archived: !conversation.archived_at } });
    if (conversation.id === activeId) newChat();
    await loadConversations();
  }

  async function deleteConversation(conversation: Conversation) {
    if (!window.confirm(`Delete "${conversation.title}"? This cannot be undone.`)) return;
    await api(`/conversations/${conversation.id}`, { method: "DELETE" });
    if (conversation.id === activeId) newChat();
    await loadConversations();
  }

  return (
    <Shell title="Chat">
      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <aside className="rounded-2xl border border-white/10 bg-[#111a2d] p-4">
          <button onClick={newChat} className="w-full rounded-lg bg-violet-500 px-3 py-2 text-sm font-semibold text-white">+ New chat</button>
          <div className="mt-3 flex gap-2">
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search chats" aria-label="Search chats"
              className="min-w-0 flex-1 rounded-lg border border-white/15 bg-black/30 px-2 py-1.5 text-sm" />
            <button onClick={() => setShowArchived(!showArchived)} className={`rounded-lg border px-2 py-1.5 text-xs ${showArchived ? "border-violet-400 text-violet-200" : "border-white/15 text-slate-400"}`} title="Toggle archived chats">
              {showArchived ? "Archived" : "Active"}
            </button>
          </div>
          <ul className="mt-3 max-h-[60vh] space-y-1 overflow-y-auto">
            {conversations.length === 0 && <li className="p-2 text-sm text-slate-400">No conversations.</li>}
            {conversations.map((c) => (
              <li key={c.id} className={`rounded-lg p-2 text-sm ${c.id === activeId ? "bg-violet-500/20" : "hover:bg-white/5"}`}>
                <button onClick={() => openConversation(c.id)} className="block w-full truncate text-left" title={c.title}>{c.title}</button>
                <div className="mt-1 flex gap-2 text-xs text-slate-400">
                  <button onClick={() => renameConversation(c)} className="hover:text-violet-200">Rename</button>
                  <button onClick={() => archiveConversation(c)} className="hover:text-violet-200">{c.archived_at ? "Restore" : "Archive"}</button>
                  <button onClick={() => deleteConversation(c)} className="hover:text-red-300">Delete</button>
                </div>
              </li>
            ))}
          </ul>
        </aside>
        <section className="flex min-h-[70vh] flex-col rounded-2xl border border-white/10 bg-[#111a2d]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-4 py-3 text-sm">
            <span className="text-slate-400">Model</span>
            <select value={model} onChange={(e) => setModel(e.target.value)} disabled={streaming}
              className="rounded-lg border border-white/15 bg-black/30 px-3 py-1.5 text-sm">
              {(models?.models ?? []).map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
              {models && models.models.length === 0 && <option value="">No models configured</option>}
            </select>
          </div>
          {models && !models.provider_configured && (
            <div className="border-b border-amber-400/20 bg-amber-400/10 px-4 py-2 text-xs text-amber-200">
              The server has no AI provider configured. Set AI_GATEWAY_BASE_URL, AI_GATEWAY_API_KEY and AI_GATEWAY_MODEL in the backend environment.
            </div>
          )}
          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {messages.length === 0 && <p className="text-sm text-slate-400">Start a new conversation. Answers stream from the server and are saved automatically.</p>}
            {messages.map((m) => (
              <div key={m.id} className={`rounded-xl p-3 ${m.role === "user" ? "ml-auto max-w-[85%] bg-violet-500/20" : "max-w-[95%] bg-white/[.04]"}`}>
                <div className="mb-1 flex items-center gap-2 text-xs text-slate-400">
                  <span>{m.role === "user" ? "You" : "Assistant"}</span>
                  {m.status !== "completed" && <span className="rounded bg-white/10 px-1.5 py-0.5">{m.status}</span>}
                </div>
                {m.role === "assistant" ? <MarkdownText content={m.content} /> : <p className="whitespace-pre-wrap break-words text-sm leading-6">{m.content}</p>}
                {m.error_code && <p className="mt-1 text-xs text-red-300">Error: {m.error_code}</p>}
              </div>
            ))}
            <div ref={bottomRef} />
          </div>
          {error && <p className="mx-4 mb-2 rounded-lg bg-red-500/10 p-2 text-sm text-red-200" role="alert">{error}</p>}
          <form onSubmit={(e) => { e.preventDefault(); send(false); }} className="border-t border-white/10 p-3">
            <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={3} maxLength={12000}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(false); } }}
              placeholder="Ask a question… (Enter to send, Shift+Enter for a new line)"
              className="w-full resize-none rounded-lg border border-white/15 bg-black/30 px-3 py-2 text-sm" />
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button type="submit" disabled={streaming || !input.trim()} className="rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Send</button>
              {streaming && <button type="button" onClick={stop} className="rounded-lg border border-red-400/40 px-4 py-2 text-sm text-red-200">Stop</button>}
              {!streaming && activeId && messages.length > 0 && (
                <button type="button" onClick={() => send(true)} className="rounded-lg border border-white/15 px-4 py-2 text-sm">Regenerate</button>
              )}
              <span className="ml-auto text-xs text-slate-500">{input.length}/12000</span>
            </div>
          </form>
        </section>
      </div>
    </Shell>
  );
}
