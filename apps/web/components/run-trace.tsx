"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  Brain,
  Braces,
  Check,
  Copy,
  Download,
  List,
  Terminal,
  User,
  Wrench,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  getRunTrace,
  type AgentRun,
  type RunEvent,
  type ToolInvocation,
} from "@/lib/api";
import { Markdown } from "./markdown";

type ToolCallView = {
  id: string;
  name: string;
  arguments: string;
};

function asText(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  return JSON.stringify(value, null, 2);
}

function formatArguments(value: unknown): string {
  if (typeof value === "string") {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }
  return JSON.stringify(value ?? {}, null, 2);
}

function messageToolCalls(message: Record<string, unknown>): ToolCallView[] {
  const raw = message.tool_calls;
  if (!Array.isArray(raw)) return [];
  return raw.map((item, index) => {
    const call = (item && typeof item === "object" ? item : {}) as Record<string, unknown>;
    const fn = (
      call.function && typeof call.function === "object" ? call.function : {}
    ) as Record<string, unknown>;
    return {
      id: String(call.id ?? `call-${index}`),
      name: String(fn.name ?? call.name ?? "tool"),
      arguments: formatArguments(fn.arguments ?? call.arguments ?? {}),
    };
  });
}

function roleLabel(role: string): string {
  if (role === "assistant") return "Assistant";
  if (role === "user") return "User";
  if (role === "tool") return "Tool result";
  if (role === "system") return "System";
  return role || "Message";
}

function RoleIcon({ role }: { role: string }) {
  if (role === "assistant") return <Bot size={14} />;
  if (role === "user") return <User size={14} />;
  if (role === "tool") return <Terminal size={14} />;
  return <Brain size={14} />;
}

export function RunTrace({
  run,
  events,
  tools,
  isTerminal,
}: {
  run: AgentRun;
  events: RunEvent[];
  tools: ToolInvocation[];
  isTerminal: boolean;
}) {
  const [view, setView] = useState<"rendered" | "json">("rendered");
  const [copied, setCopied] = useState(false);
  const trace = useQuery({
    queryKey: ["run-trace", run.id],
    queryFn: () => getRunTrace(run.id),
    refetchInterval: isTerminal ? false : 2000,
  });
  const messages = useMemo(
    () => (Array.isArray(trace.data?.messages) ? trace.data.messages : []),
    [trace.data],
  );
  const thinking = trace.data?.thinking ?? "";

  const traceDocument = useMemo(
    () => ({
      run: {
        id: run.id,
        agent: run.agent_slug,
        mode: run.mode,
        status: run.status,
        prompt: run.prompt,
        response: run.response,
        error: run.error,
        created_at: run.created_at,
        started_at: run.started_at,
        completed_at: run.completed_at,
      },
      messages,
      thinking,
      events: events.map((event) => ({
        sequence: event.sequence,
        type: event.type,
        payload: event.payload,
        created_at: event.created_at,
      })),
      tool_invocations: tools,
    }),
    [run, messages, thinking, events, tools],
  );
  const json = useMemo(() => JSON.stringify(traceDocument, null, 2), [traceDocument]);

  async function copyJson() {
    try {
      await navigator.clipboard.writeText(json);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard access can be blocked; the JSON view remains selectable.
    }
  }

  function downloadJson() {
    const blob = new Blob([json], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `run-${run.id}-trace.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="run-output-card run-trace-card">
      <div className="section-heading trace-heading">
        <div>
          <p className="eyebrow">Model trace</p>
          <h2>Messages &amp; actions</h2>
        </div>
        <div className="trace-actions">
          <div className="trace-view-toggle" role="tablist" aria-label="Trace view">
            <button
              role="tab"
              aria-selected={view === "rendered"}
              className={view === "rendered" ? "active" : ""}
              onClick={() => setView("rendered")}
            >
              <List size={13} /> Rendered
            </button>
            <button
              role="tab"
              aria-selected={view === "json"}
              className={view === "json" ? "active" : ""}
              onClick={() => setView("json")}
            >
              <Braces size={13} /> JSON
            </button>
          </div>
          <button className="text-button" onClick={copyJson}>
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? "Copied" : "Copy"}
          </button>
          <button className="text-button" onClick={downloadJson}>
            <Download size={13} /> Download
          </button>
        </div>
      </div>

      {trace.isLoading ? <p className="muted-copy">Loading trace…</p> : null}
      {trace.error ? (
        <p className="error-text">Unable to load trace: {trace.error.message}</p>
      ) : null}

      {!trace.isLoading && !trace.error && view === "json" ? (
        <pre className="trace-json">{json}</pre>
      ) : null}

      {!trace.isLoading && !trace.error && view === "rendered" ? (
        <div className="trace-messages">
          {thinking ? (
            <details className="trace-thinking">
              <summary>
                <Brain size={14} />
                <strong>Model reasoning</strong>
                <small>{thinking.length.toLocaleString()} characters</small>
              </summary>
              <pre>{thinking}</pre>
            </details>
          ) : null}
          {!messages.length ? (
            <p className="muted-copy">
              {isTerminal
                ? "No messages were recorded for this run."
                : "Messages will appear here when the run completes."}
            </p>
          ) : null}
          {messages.map((message, index) => {
            const role = typeof message.role === "string" ? message.role : "unknown";
            const content = asText(message.content);
            const calls = messageToolCalls(message);
            const name = typeof message.name === "string" ? message.name : "";
            const callId =
              typeof message.tool_call_id === "string" ? message.tool_call_id : "";
            return (
              <article className={`trace-message ${role}`} key={`${role}-${index}`}>
                <header className="trace-message-header">
                  <span className="trace-role-icon">
                    <RoleIcon role={role} />
                  </span>
                  <strong>{roleLabel(role)}</strong>
                  {name ? <span className="trace-tool-name">{name}</span> : null}
                  {callId ? <small>call {callId}</small> : null}
                </header>
                <div className="trace-message-body">
                  {content ? (
                    role === "tool" ? (
                      <pre className="trace-tool-output">{content}</pre>
                    ) : (
                      <Markdown content={content} />
                    )
                  ) : null}
                  {calls.length ? (
                    <div className="trace-tool-calls">
                      {calls.map((call) => (
                        <div className="trace-tool-call" key={call.id}>
                          <strong>
                            <Wrench size={12} /> {call.name}
                          </strong>
                          <pre>{call.arguments}</pre>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  {!content && !calls.length ? (
                    <p className="muted-copy">No content in this message.</p>
                  ) : null}
                </div>
                <details className="trace-message-json">
                  <summary>Raw JSON</summary>
                  <pre>{JSON.stringify(message, null, 2)}</pre>
                </details>
              </article>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}