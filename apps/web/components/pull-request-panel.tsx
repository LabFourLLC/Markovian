"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ExternalLink,
  GitPullRequest,
  Loader2,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  createPullRequestContinuation,
  decideArtifact,
  getIssuePullRequests,
  getPullRequestChecks,
  getPullRequestFeedback,
  syncPullRequest,
  type Artifact,
  type PullRequestContinuation,
} from "@/lib/api";
import { Markdown } from "./markdown";

function statusClass(status: string) {
  if (["passing", "approved", "success"].includes(status)) return "good";
  if (["failing", "changes_requested", "failure"].includes(status)) return "bad";
  if (["pending", "queued", "in_progress"].includes(status)) return "pending";
  return "neutral";
}

export function PullRequestPanel({
  issueId,
  legacyPullRequest,
  onRunSelected,
}: {
  issueId: string;
  legacyPullRequest: Artifact | null;
  onRunSelected: (runId: string) => void;
}) {
  const queryClient = useQueryClient();
  const [selectedPrId, setSelectedPrId] = useState<string | null>(null);
  const [selectedFeedback, setSelectedFeedback] = useState<string[]>([]);
  const [prompt, setPrompt] = useState(
    "Address the selected review feedback and failing checks, then run the relevant tests.",
  );
  const [continuation, setContinuation] = useState<PullRequestContinuation | null>(null);

  const pullRequests = useQuery({
    queryKey: ["pull-requests", issueId],
    queryFn: () => getIssuePullRequests(issueId),
    refetchInterval: 15000,
  });
  const pullRequest =
    pullRequests.data?.find((item) => item.id === selectedPrId) ?? pullRequests.data?.[0] ?? null;
  const checks = useQuery({
    queryKey: ["pull-request-checks", pullRequest?.id],
    queryFn: () => getPullRequestChecks(pullRequest!.id),
    enabled: Boolean(pullRequest),
    refetchInterval: 15000,
  });
  const feedback = useQuery({
    queryKey: ["pull-request-feedback", pullRequest?.id],
    queryFn: () => getPullRequestFeedback(pullRequest!.id),
    enabled: Boolean(pullRequest),
    refetchInterval: 15000,
  });

  const sync = useMutation({
    mutationFn: () => syncPullRequest(pullRequest!.id),
    onSuccess: async (updated) => {
      queryClient.setQueryData(["pull-requests", issueId], (current: typeof pullRequests.data) =>
        current?.map((item) => (item.id === updated.id ? updated : item)) ?? [updated],
      );
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["pull-request-checks", updated.id] }),
        queryClient.invalidateQueries({ queryKey: ["pull-request-feedback", updated.id] }),
        queryClient.invalidateQueries({ queryKey: ["board"] }),
      ]);
    },
  });

  const createContinuation = useMutation({
    mutationFn: () => createPullRequestContinuation(pullRequest!.id, selectedFeedback, prompt),
    onSuccess: (created) => {
      setContinuation(created);
      onRunSelected(created.run.id);
      queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });

  const decideContinuation = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      decideArtifact(continuation!.approval_artifact.id, decision),
    onSuccess: async () => {
      setContinuation(null);
      setSelectedFeedback([]);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] }),
        queryClient.invalidateQueries({ queryKey: ["agent-runs"] }),
        queryClient.invalidateQueries({ queryKey: ["inbox"] }),
      ]);
    },
  });

  const failingChecks = useMemo(
    () =>
      checks.data?.filter(
        (check) =>
          check.status === "completed" &&
          !["success", "neutral", "skipped"].includes(check.conclusion ?? ""),
      ) ?? [],
    [checks.data],
  );

  if (pullRequests.isLoading) {
    return <div className="pr-card"><span>Loading pull request…</span></div>;
  }
  if (!pullRequest) {
    if (!legacyPullRequest) return null;
    return (
      <div className="pr-card">
        <div>
          <p className="eyebrow">Draft pull request</p>
          <strong>{legacyPullRequest.name}</strong>
          <small>
            Branch: {String(legacyPullRequest.artifact_metadata.branch ?? "")} → {String(legacyPullRequest.artifact_metadata.base ?? "")}
          </small>
        </div>
        <a
          className="button primary"
          href={legacyPullRequest.uri}
          target="_blank"
          rel="noreferrer"
        >
          View PR
        </a>
      </div>
    );
  }

  return (
    <section className="pr-panel">
      <div className="pr-panel-header">
        <div className="pr-identity">
          <span className="pr-icon"><GitPullRequest size={18} /></span>
          <div>
            <p className="eyebrow">Pull request #{pullRequest.number}</p>
            <h3>{pullRequest.title}</h3>
            <small>
              {pullRequest.head_branch} → {pullRequest.base_branch}
              {pullRequest.last_synced_at
                ? ` · synced ${new Date(pullRequest.last_synced_at).toLocaleTimeString()}`
                : ""}
            </small>
          </div>
        </div>
        <div className="pr-header-actions">
          <button
            className="icon-button"
            onClick={() => sync.mutate()}
            disabled={sync.isPending}
            aria-label="Refresh pull request"
            title="Refresh pull request"
          >
            <RefreshCw className={sync.isPending ? "spin" : ""} size={15} />
          </button>
          <a
            className="button secondary"
            href={pullRequest.url}
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink size={14} /> View PR
          </a>
        </div>
      </div>

      {pullRequests.data && pullRequests.data.length > 1 ? (
        <div className="plan-history">
          {pullRequests.data.map((item) => (
            <button
              key={item.id}
              className={item.id === pullRequest.id ? "active" : ""}
              onClick={() => {
                setSelectedPrId(item.id);
                setContinuation(null);
                setSelectedFeedback([]);
              }}
            >
              #{item.number} · {item.state}
            </button>
          ))}
        </div>
      ) : null}

      <div className="pr-status-grid">
        <span className={`pr-status ${statusClass(pullRequest.state)}`}>
          {pullRequest.merged ? "merged" : pullRequest.is_draft ? "draft" : pullRequest.state}
        </span>
        <span className={`pr-status ${statusClass(pullRequest.checks_status)}`}>
          Checks: {pullRequest.checks_status}
        </span>
        <span className={`pr-status ${statusClass(pullRequest.review_status)}`}>
          Review: {pullRequest.review_status.replaceAll("_", " ")}
        </span>
        <span className="pr-check-count">
          {Number(pullRequest.checks_summary.passing ?? 0)} passing · {Number(pullRequest.checks_summary.pending ?? 0)} pending · {Number(pullRequest.checks_summary.failing ?? 0)} failing
        </span>
      </div>

      {sync.error ? <p className="error-text">{sync.error.message}</p> : null}

      {checks.data?.length ? (
        <details className="pr-checks">
          <summary>Checks ({checks.data.length})</summary>
          <div>
            {checks.data.map((check) => (
              <a
                key={check.id}
                href={check.url || pullRequest.url}
                target="_blank"
                rel="noreferrer"
              >
                <span className={`run-status-dot ${check.conclusion === "success" ? "succeeded" : check.status !== "completed" ? "running" : "failed"}`} />
                <strong>{check.name}</strong>
                <small>{check.conclusion ?? check.status}</small>
              </a>
            ))}
          </div>
        </details>
      ) : null}

      {feedback.data?.length ? (
        <div className="feedback-section">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Review loop</p>
              <h3>Feedback</h3>
            </div>
            <small>{selectedFeedback.length} selected</small>
          </div>
          <div className="feedback-list">
            {feedback.data.map((item) => (
              <label className="feedback-item" key={item.id}>
                <input
                  type="checkbox"
                  checked={selectedFeedback.includes(item.id)}
                  onChange={(event) =>
                    setSelectedFeedback((current) =>
                      event.target.checked
                        ? [...current, item.id]
                        : current.filter((id) => id !== item.id),
                    )
                  }
                />
                <span>
                  <strong>{item.author || "Reviewer"}</strong>
                  <small>
                    {item.kind.replaceAll("_", " ")}
                    {item.path ? ` · ${item.path}${item.line ? `:${item.line}` : ""}` : ""}
                  </small>
                  <p>{item.body || `Review state: ${item.state}`}</p>
                </span>
              </label>
            ))}
          </div>
        </div>
      ) : null}

      {pullRequest.state === "open" && !pullRequest.merged ? (
        <div className="continuation-box">
          <strong>Address feedback on this branch</strong>
          <span>
            Creates an approval-bound continuation. No webhook can start a run automatically.
          </span>
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            rows={3}
          />
          <button
            className="button primary"
            onClick={() => createContinuation.mutate()}
            disabled={
              createContinuation.isPending ||
              !prompt.trim() ||
              (selectedFeedback.length === 0 && failingChecks.length === 0)
            }
          >
            {createContinuation.isPending ? <Loader2 className="spin" size={14} /> : null}
            Prepare continuation
          </button>
          {selectedFeedback.length === 0 && failingChecks.length === 0 ? (
            <small>Select feedback or synchronize a failing check to continue.</small>
          ) : null}
          {createContinuation.error ? (
            <p className="error-text">{createContinuation.error.message}</p>
          ) : null}
        </div>
      ) : null}

      {continuation ? (
        <div className="continuation-approval">
          <div>
            <p className="eyebrow">Approval required</p>
            <h3>Review continuation scope</h3>
          </div>
          <Markdown content={continuation.approval_artifact.content} />
          <div className="approval-actions">
            <button
              className="button secondary"
              onClick={() => decideContinuation.mutate("reject")}
              disabled={decideContinuation.isPending}
            >
              <XCircle size={14} /> Reject
            </button>
            <button
              className="button primary"
              onClick={() => decideContinuation.mutate("approve")}
              disabled={decideContinuation.isPending}
            >
              <CheckCircle2 size={14} /> Approve & start
            </button>
          </div>
          {decideContinuation.error ? (
            <p className="error-text">{decideContinuation.error.message}</p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
