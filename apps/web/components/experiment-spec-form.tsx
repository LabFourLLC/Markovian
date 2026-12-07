"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { getHfHardware, type ExperimentSpec, type ExperimentVolume } from "@/lib/api";

type RepositoryOption = { resource: { id: string; name: string } };

export function normalizeExperimentSpec(spec: ExperimentSpec): ExperimentSpec {
  const source = (spec.source ?? {}) as Partial<ExperimentSpec["source"]>;
  const runtime = (spec.runtime ?? {}) as Partial<ExperimentSpec["runtime"]>;
  const tracking = (spec.tracking ?? {}) as Partial<ExperimentSpec["tracking"]>;
  const budget = (spec.budget ?? {}) as Partial<ExperimentSpec["budget"]>;
  return {
    name: spec.name ?? "Experiment",
    description: spec.description ?? "",
    source: {
      type: "github",
      repository_id: null,
      ref: "main",
      script_path: "train.py",
      working_directory: "",
      command: ["python", "train.py"],
      script: null,
      commit: false,
      branch: null,
      base_branch: "main",
      open_pull_request: false,
      resolved_commit_sha: null,
      ...source,
    },
    runtime: {
      image: "python:3.12",
      flavor: "cpu-basic",
      timeout_seconds: 3600,
      env: {},
      needs_hf_token: false,
      ...runtime,
    },
    volumes: spec.volumes ?? [],
    tracking: {
      enabled: true,
      entity: "",
      project: "experiments",
      run_name: "",
      group: "",
      tags: [],
      ...tracking,
    },
    budget: { max_cost_usd: 0, ...budget },
  };
}

function emptyVolume(): ExperimentVolume {
  return {
    type: "dataset",
    source: "",
    mode: "input",
    revision: "main",
    resolved_revision: "",
    mount_path: "/data/dataset",
    path: "",
    read_only: true,
  };
}

function EnvEditor({
  value,
  onChange,
}: {
  value: Record<string, string>;
  onChange: (value: Record<string, string>) => void;
}) {
  const entries = Object.entries(value);
  function update(index: number, key: string, nextValue: string) {
    const next = [...entries];
    next[index] = [key, nextValue];
    onChange(Object.fromEntries(next.filter(([entryKey]) => entryKey.trim())));
  }
  function remove(index: number) {
    onChange(Object.fromEntries(entries.filter((_, entryIndex) => entryIndex !== index)));
  }
  return (
    <div className="env-editor">
      {entries.map(([key, entryValue], index) => (
        <div className="env-row" key={index}>
          <input
            value={key}
            onChange={(event) => update(index, event.target.value, entryValue)}
            placeholder="NAME"
            aria-label="Environment variable name"
          />
          <input
            value={entryValue}
            onChange={(event) => update(index, key, event.target.value)}
            placeholder="value"
            aria-label="Environment variable value"
          />
          <button
            type="button"
            className="icon-button"
            onClick={() => remove(index)}
            aria-label={`Remove ${key || "variable"}`}
          >
            <Trash2 size={14} />
          </button>
        </div>
      ))}
      <button
        type="button"
        className="button secondary"
        onClick={() => onChange({ ...value, "": "" })}
      >
        <Plus size={14} /> Add variable
      </button>
    </div>
  );
}

export function ExperimentSpecForm({
  value,
  onChange,
  repositories,
  hfConnectionId,
}: {
  value: ExperimentSpec;
  onChange: (value: ExperimentSpec) => void;
  repositories: RepositoryOption[];
  hfConnectionId?: string;
}) {
  const hardware = useQuery({
    queryKey: ["hf-hardware", hfConnectionId],
    queryFn: () => getHfHardware(hfConnectionId!),
    enabled: Boolean(hfConnectionId),
  });
  const hardwareOptions = hardware.data ?? [];

  function patch(patchValue: Partial<ExperimentSpec>) {
    onChange({ ...value, ...patchValue });
  }
  function patchSource(patchValue: Partial<ExperimentSpec["source"]>) {
    patch({ source: { ...value.source, ...patchValue } });
  }
  function patchRuntime(patchValue: Partial<ExperimentSpec["runtime"]>) {
    patch({ runtime: { ...value.runtime, ...patchValue } });
  }
  function patchTracking(patchValue: Partial<ExperimentSpec["tracking"]>) {
    patch({ tracking: { ...value.tracking, ...patchValue } });
  }
  function patchVolume(index: number, patchValue: Partial<ExperimentVolume>) {
    const volumes = value.volumes.map((volume, volumeIndex) =>
      volumeIndex === index ? { ...volume, ...patchValue } : volume,
    );
    patch({ volumes });
  }

  return (
    <div className="experiment-spec-form">
      <section className="form-section">
        <h3>Basics</h3>
        <div className="form-row two">
          <label>
            Name
            <input
              value={value.name}
              onChange={(event) => patch({ name: event.target.value })}
              required
            />
          </label>
          <label>
            Budget USD (0 = unlimited)
            <input
              type="number"
              min="0"
              step="0.01"
              value={value.budget.max_cost_usd}
              onChange={(event) =>
                patch({ budget: { max_cost_usd: Number(event.target.value) } })
              }
            />
          </label>
        </div>
        <label>
          Description
          <textarea
            rows={2}
            value={value.description}
            onChange={(event) => patch({ description: event.target.value })}
          />
        </label>
      </section>

      <section className="form-section">
        <h3>Script source</h3>
        <div className="form-row two">
          <label>
            Source type
            <select
              value={value.source.type}
              onChange={(event) =>
                patchSource({ type: event.target.value as "github" | "inline" })
              }
            >
              <option value="github">Existing GitHub script</option>
              <option value="inline">Inline script committed to GitHub</option>
            </select>
          </label>
          <label>
            Repository
            <select
              value={value.source.repository_id ?? ""}
              onChange={(event) =>
                patchSource({ repository_id: event.target.value || null })
              }
            >
              <option value="">Select linked repository…</option>
              {repositories.map((link) => (
                <option value={link.resource.id} key={link.resource.id}>
                  {link.resource.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {value.source.type === "github" ? (
          <label>
            Git ref
            <input
              value={value.source.ref}
              onChange={(event) => patchSource({ ref: event.target.value })}
            />
            <small>Approval resolves this ref to an immutable commit.</small>
          </label>
        ) : (
          <>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={value.source.commit}
                onChange={(event) => patchSource({ commit: event.target.checked })}
              />
              Commit script to an agent branch before submission
            </label>
            {value.source.commit ? (
              <div className="form-row two">
                <label>
                  Branch (optional)
                  <input
                    value={value.source.branch ?? ""}
                    onChange={(event) =>
                      patchSource({ branch: event.target.value || null })
                    }
                    placeholder="agent/experiments/my-job"
                  />
                </label>
                <label>
                  Base branch
                  <input
                    value={value.source.base_branch}
                    onChange={(event) => patchSource({ base_branch: event.target.value })}
                  />
                </label>
              </div>
            ) : null}
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={value.source.open_pull_request}
                onChange={(event) =>
                  patchSource({ open_pull_request: event.target.checked })
                }
              />
              Open a draft pull request for the script
            </label>
            <label>
              Script
              <textarea
                className="code-textarea"
                rows={10}
                value={value.source.script ?? ""}
                onChange={(event) => patchSource({ script: event.target.value })}
                spellCheck={false}
              />
            </label>
          </>
        )}
        <div className="form-row two">
          <label>
            Script path
            <input
              value={value.source.script_path}
              onChange={(event) => patchSource({ script_path: event.target.value })}
            />
          </label>
          <label>
            Working directory
            <input
              value={value.source.working_directory}
              onChange={(event) => patchSource({ working_directory: event.target.value })}
            />
          </label>
        </div>
        <label>
          Command
          <input
            value={value.source.command?.join(" ") ?? ""}
            onChange={(event) =>
              patchSource({
                command: event.target.value.trim()
                  ? event.target.value.trim().split(/\s+/)
                  : null,
              })
            }
            placeholder="python train.py"
          />
        </label>
        {value.source.resolved_commit_sha ? (
          <p className="field-note">
            Approved commit: <code>{value.source.resolved_commit_sha}</code>
          </p>
        ) : null}
      </section>

      <section className="form-section">
        <h3>Runtime</h3>
        <div className="form-row two">
          <label>
            Image
            <input
              value={value.runtime.image}
              onChange={(event) => patchRuntime({ image: event.target.value })}
            />
          </label>
          <label>
            Hardware flavor
            {hardwareOptions.length ? (
              <select
                value={value.runtime.flavor}
                onChange={(event) => patchRuntime({ flavor: event.target.value })}
              >
                {hardwareOptions.map((option, index) => {
                  const name = String(option.name ?? "");
                  const cost = option.unit_cost_usd;
                  const label = option.unit_label;
                  return (
                    <option value={name} key={`${name}-${index}`}>
                      {name}
                      {cost !== undefined ? ` · $${String(cost)}/${String(label ?? "unit")}` : ""}
                    </option>
                  );
                })}
              </select>
            ) : (
              <input
                value={value.runtime.flavor}
                onChange={(event) => patchRuntime({ flavor: event.target.value })}
                placeholder="cpu-basic"
              />
            )}
            {hardware.isFetching ? <small>Loading hardware…</small> : null}
            {hardware.error ? <small className="error-text">{hardware.error.message}</small> : null}
          </label>
        </div>
        <div className="form-row two">
          <label>
            Timeout seconds
            <input
              type="number"
              min="60"
              value={value.runtime.timeout_seconds}
              onChange={(event) =>
                patchRuntime({ timeout_seconds: Number(event.target.value) })
              }
            />
          </label>
          <label className="checkbox-label align-end">
            <input
              type="checkbox"
              checked={value.runtime.needs_hf_token}
              onChange={(event) => patchRuntime({ needs_hf_token: event.target.checked })}
            />
            Inject the Hugging Face token into the job
          </label>
        </div>
        <div className="field-block">
          <span className="field-label">Environment variables</span>
          <EnvEditor
            value={value.runtime.env}
            onChange={(env) => patchRuntime({ env })}
          />
          <small>Secrets are connector-managed; reserved secret names are rejected.</small>
        </div>
      </section>

      <section className="form-section">
        <div className="form-section-heading">
          <div>
            <h3>Volumes</h3>
            <p>Mount read-only model/dataset/Space inputs or writable bucket outputs.</p>
          </div>
          <button
            type="button"
            className="button secondary"
            onClick={() => patch({ volumes: [...value.volumes, emptyVolume()] })}
          >
            <Plus size={14} /> Add volume
          </button>
        </div>
        {value.volumes.length === 0 ? (
          <p className="field-note">No volumes mounted.</p>
        ) : null}
        <div className="volume-list">
          {value.volumes.map((volume, index) => (
            <article className="volume-card" key={index}>
              <div className="volume-card-header">
                <strong>Volume {index + 1}</strong>
                <button
                  type="button"
                  className="icon-button"
                  onClick={() =>
                    patch({ volumes: value.volumes.filter((_, i) => i !== index) })
                  }
                  aria-label={`Remove volume ${index + 1}`}
                >
                  <Trash2 size={14} />
                </button>
              </div>
              <div className="form-row two">
                <label>
                  Type
                  <select
                    value={volume.type}
                    onChange={(event) => {
                      const type = event.target.value as ExperimentVolume["type"];
                      patchVolume(index, {
                        type,
                        mode: type === "bucket" ? volume.mode : "input",
                        read_only: type === "bucket" ? volume.read_only : true,
                      });
                    }}
                  >
                    <option value="model">Model</option>
                    <option value="dataset">Dataset</option>
                    <option value="space">Space</option>
                    <option value="bucket">Bucket</option>
                  </select>
                </label>
                <label>
                  Mode
                  <select
                    value={volume.mode}
                    onChange={(event) => {
                      const mode = event.target.value as "input" | "output";
                      patchVolume(index, {
                        mode,
                        read_only: mode === "output" ? false : volume.read_only,
                      });
                    }}
                    disabled={volume.type !== "bucket"}
                  >
                    <option value="input">Read-only input</option>
                    <option value="output">Writable output</option>
                  </select>
                </label>
              </div>
              <div className="form-row two">
                <label>
                  Source
                  <input
                    value={volume.source}
                    onChange={(event) => patchVolume(index, { source: event.target.value })}
                    placeholder={volume.type === "bucket" ? "namespace/bucket" : "namespace/repo"}
                  />
                </label>
                <label>
                  Revision
                  <input
                    value={volume.revision}
                    onChange={(event) => patchVolume(index, { revision: event.target.value })}
                    disabled={volume.type === "bucket"}
                    placeholder="main"
                  />
                </label>
              </div>
              <div className="form-row two">
                <label>
                  Mount path
                  <input
                    value={volume.mount_path}
                    onChange={(event) => patchVolume(index, { mount_path: event.target.value })}
                    placeholder="/data/dataset"
                  />
                </label>
                <label>
                  Bucket prefix / subpath
                  <input
                    value={volume.path}
                    onChange={(event) => patchVolume(index, { path: event.target.value })}
                    placeholder="optional/path"
                  />
                </label>
              </div>
              {volume.resolved_revision ? (
                <p className="field-note">
                  Resolved revision: <code>{volume.resolved_revision}</code>
                </p>
              ) : null}
            </article>
          ))}
        </div>
      </section>

      <section className="form-section">
        <h3>Tracking</h3>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={value.tracking.enabled}
            onChange={(event) => patchTracking({ enabled: event.target.checked })}
          />
          Enable Weights &amp; Biases tracking
        </label>
        {value.tracking.enabled ? (
          <>
            <div className="form-row two">
              <label>
                W&amp;B entity
                <input
                  value={value.tracking.entity}
                  onChange={(event) => patchTracking({ entity: event.target.value })}
                />
              </label>
              <label>
                W&amp;B project
                <input
                  value={value.tracking.project}
                  onChange={(event) => patchTracking({ project: event.target.value })}
                />
              </label>
            </div>
            <div className="form-row two">
              <label>
                Run name
                <input
                  value={value.tracking.run_name}
                  onChange={(event) => patchTracking({ run_name: event.target.value })}
                />
              </label>
              <label>
                Group
                <input
                  value={value.tracking.group}
                  onChange={(event) => patchTracking({ group: event.target.value })}
                />
              </label>
            </div>
            <label>
              Tags
              <input
                value={value.tracking.tags.join(", ")}
                onChange={(event) =>
                  patchTracking({
                    tags: event.target.value
                      .split(",")
                      .map((tag) => tag.trim())
                      .filter(Boolean),
                  })
                }
                placeholder="baseline, mnist"
              />
            </label>
          </>
        ) : null}
      </section>
    </div>
  );
}