"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Check, Cpu, KeyRound, Plus, Star, Trash2, Zap } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import {
  assignAgentModel,
  createModelProfile,
  deleteModelProfile,
  getAgents,
  getModelPresets,
  getModelProfiles,
  setDefaultModelProfile,
  testModelProfile,
  updateModelProfile,
  type ModelProfile,
  type ModelProviderPreset,
} from "@/lib/api";
import { useAuth } from "./auth-provider";
import { Modal } from "./modal";
import { Sidebar } from "./sidebar";

export function ModelSettings() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<ModelProfile | null>(null);
  const [testResults, setTestResults] = useState<Record<string, string>>({});
  const canManage = user?.role === "owner" || user?.role === "admin";
  const profiles = useQuery({ queryKey: ["model-profiles"], queryFn: getModelProfiles });
  const agents = useQuery({ queryKey: ["agents"], queryFn: getAgents });

  const test = useMutation({
    mutationFn: testModelProfile,
    onSuccess: (result, profileId) => {
      setTestResults((current) => ({
        ...current,
        [profileId]: result.ok
          ? `Connected${result.models.length ? ` · ${result.models.length} models discovered` : ""}`
          : result.error ?? "Connection failed",
      }));
    },
  });
  const makeDefault = useMutation({
    mutationFn: setDefaultModelProfile,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["model-profiles"] }),
  });
  const remove = useMutation({
    mutationFn: deleteModelProfile,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["model-profiles"] }),
  });
  const assign = useMutation({
    mutationFn: ({
      slug,
      profile,
      modelOverride,
    }: {
      slug: string;
      profile: string | null;
      modelOverride: string | null;
    }) => assignAgentModel(slug, profile, modelOverride),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["agents"] }),
  });

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs">Settings / Models</div>
          {canManage ? (
            <button className="button primary" onClick={() => setShowCreate(true)}>
              <Plus size={16} /> Add model profile
            </button>
          ) : null}
        </header>
        <div className="page-container narrow">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Agent intelligence</p>
              <h2>Model providers</h2>
              <p className="section-copy">
                Configure Hugging Face Inference Providers, OpenAI, Ollama, or any
                OpenAI-compatible endpoint. Keys are encrypted at rest and never returned
                by the API.
              </p>
            </div>
          </div>

          {profiles.isLoading ? <div className="empty-card">Loading model profiles…</div> : null}
          {profiles.data?.length === 0 ? (
            <div className="empty-card">
              <Cpu size={28} />
              <h3>Connect your first model</h3>
              <p>Add a Hugging Face token and model to start running real agents.</p>
              {canManage ? (
                <button className="button primary" onClick={() => setShowCreate(true)}>
                  Add model profile
                </button>
              ) : null}
            </div>
          ) : null}

          <div className="profile-grid">
            {profiles.data?.map((profile) => (
              <article className="profile-card" key={profile.id}>
                <div className="profile-card-top">
                  <span className="profile-icon"><Cpu size={18} /></span>
                  <div>
                    <strong>{profile.name}</strong>
                    <small>{profile.provider} · {profile.api_mode}</small>
                  </div>
                  {profile.is_default ? <span className="default-badge">Default</span> : null}
                </div>
                <div className="profile-model">{profile.model}</div>
                <div className="profile-meta">
                  <span><KeyRound size={12} /> {profile.has_api_key ? "Key stored" : "No key"}</span>
                  {profile.base_url ? <span title={profile.base_url}>Custom endpoint</span> : null}
                  {profile.billing_organization ? (
                    <span>Billing: {profile.billing_organization}</span>
                  ) : null}
                </div>
                {testResults[profile.id] ? (
                  <p className={`profile-test ${testResults[profile.id].startsWith("Connected") ? "ok" : "error"}`}>
                    {testResults[profile.id]}
                  </p>
                ) : null}
                {canManage ? (
                  <footer>
                    <button
                      className="text-button"
                      onClick={() => test.mutate(profile.id)}
                      disabled={test.isPending}
                    >
                      <Zap size={13} /> Test
                    </button>
                    <button className="text-button" onClick={() => setEditing(profile)}>
                      <KeyRound size={13} /> Edit
                    </button>
                    {!profile.is_default ? (
                      <button className="text-button" onClick={() => makeDefault.mutate(profile.id)}>
                        <Star size={13} /> Make default
                      </button>
                    ) : null}
                    <button
                      className="text-button danger"
                      onClick={() => {
                        if (window.confirm(`Delete model profile ${profile.name}?`)) {
                          remove.mutate(profile.id);
                        }
                      }}
                    >
                      <Trash2 size={13} /> Delete
                    </button>
                  </footer>
                ) : null}
              </article>
            ))}
          </div>

          <section className="agent-model-section">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Assignments</p>
                <h2>Agent models</h2>
              </div>
            </div>
            <div className="agent-model-list">
              {agents.data?.map((agent) => {
                const assignedProfile = profiles.data?.find(
                  (profile) => profile.name === agent.model_profile,
                );
                return (
                  <div className="agent-model-row" key={agent.id}>
                    <span className="agent-avatar"><Bot size={16} /></span>
                    <div>
                      <strong>{agent.name}</strong>
                      <small>{agent.slug} · revision {agent.revision}</small>
                    </div>
                    <select
                      value={agent.model_profile ?? ""}
                      disabled={!canManage || assign.isPending}
                      onChange={(event) =>
                        assign.mutate({
                          slug: agent.slug,
                          profile: event.target.value || null,
                          modelOverride: null,
                        })
                      }
                    >
                      <option value="">Use runtime default</option>
                      {profiles.data?.map((profile) => (
                        <option value={profile.name} key={profile.id}>{profile.name}</option>
                      ))}
                    </select>
                    <input
                      key={`${agent.id}:${agent.model_override ?? ""}`}
                      defaultValue={agent.model_override ?? ""}
                      placeholder={
                        assignedProfile
                          ? `Default: ${assignedProfile.model}`
                          : "Assign a profile first"
                      }
                      disabled={
                        !canManage || !agent.model_profile || assign.isPending
                      }
                      onBlur={(event) => {
                        const value = event.target.value.trim() || null;
                        if (value !== agent.model_override) {
                          assign.mutate({
                            slug: agent.slug,
                            profile: agent.model_profile,
                            modelOverride: value,
                          });
                        }
                      }}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          event.preventDefault();
                          event.currentTarget.blur();
                        }
                      }}
                    />
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      </main>
      {showCreate || editing ? (
        <ModelProfileDialog
          profile={editing}
          existingNames={profiles.data?.map((profile) => profile.name) ?? []}
          onClose={() => {
            setShowCreate(false);
            setEditing(null);
          }}
          onCreated={() => {
            setShowCreate(false);
            setEditing(null);
            queryClient.invalidateQueries({ queryKey: ["model-profiles"] });
          }}
        />
      ) : null}
    </div>
  );
}

function uniqueProfileName(base: string, existingNames: string[]) {
  if (!existingNames.includes(base)) return base;
  let suffix = 2;
  while (existingNames.includes(`${base}-${suffix}`)) suffix += 1;
  return `${base}-${suffix}`;
}

function presetBaseName(presetId: string) {
  if (presetId === "huggingface") return "hf-inference";
  if (presetId === "openai") return "openai";
  if (presetId === "ollama") return "ollama";
  return "custom-model";
}

function ModelProfileDialog({
  profile,
  existingNames,
  onClose,
  onCreated,
}: {
  profile: ModelProfile | null;
  existingNames: string[];
  onClose: () => void;
  onCreated: () => void;
}) {
  const presets = useQuery({ queryKey: ["model-presets"], queryFn: getModelPresets });
  const initialPreset =
    profile?.provider === "huggingface"
      ? "huggingface"
      : profile?.provider === "openai"
        ? "openai"
        : profile?.provider === "ollama"
          ? "ollama"
          : "custom";
  const [presetId, setPresetId] = useState(profile ? initialPreset : "huggingface");
  const [nameEdited, setNameEdited] = useState(false);
  const [name, setName] = useState(
    profile?.name ?? uniqueProfileName("hf-inference", existingNames),
  );
  useEffect(() => {
    if (profile || nameEdited) return;
    setName(uniqueProfileName(presetBaseName(presetId), existingNames));
  }, [existingNames, nameEdited, presetId, profile]);
  const [model, setModel] = useState(profile?.model ?? "");
  const [baseUrl, setBaseUrl] = useState(
    profile?.base_url ?? "https://router.huggingface.co/v1",
  );
  const [billingOrganization, setBillingOrganization] = useState(
    profile?.billing_organization ?? "",
  );
  const [apiMode, setApiMode] = useState(profile?.api_mode ?? "chat_completions");
  const [apiKey, setApiKey] = useState("");
  const [isDefault, setIsDefault] = useState(profile?.is_default ?? true);
  const selectedPreset = presets.data?.find((preset) => preset.id === presetId);
  const fallbackProvider =
    presetId === "huggingface"
      ? "huggingface"
      : presetId === "openai"
        ? "openai"
        : presetId === "ollama"
          ? "ollama"
          : "openai_compatible";
  const nameError = profile
    ? null
    : name.length < 2
      ? "Use at least 2 characters."
      : !/^[a-z][a-z0-9-]+$/.test(name)
        ? "Use lowercase letters, numbers, and hyphens; start with a letter."
        : existingNames.includes(name)
          ? "A profile with this name already exists."
          : null;

  const mutation = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = {
        name,
        provider: profile?.provider ?? selectedPreset?.provider ?? fallbackProvider,
        model,
        base_url: baseUrl || null,
        billing_organization: billingOrganization || null,
        api_mode: apiMode,
        is_default: isDefault,
      };
      if (apiKey) payload.api_key = apiKey;
      return profile
        ? updateModelProfile(profile.id, payload)
        : createModelProfile({ ...payload, api_key: apiKey || null });
    },
    onSuccess: onCreated,
  });

  function selectPreset(preset: ModelProviderPreset) {
    setPresetId(preset.id);
    setBaseUrl(preset.base_url ?? "");
    setApiMode(preset.api_mode);
    setNameEdited(false);
    setName(uniqueProfileName(presetBaseName(preset.id), existingNames));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (nameError) return;
    mutation.mutate();
  }

  return (
    <Modal title={profile ? "Edit model profile" : "Add model profile"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <label>
          Provider
          <select
            value={presetId}
            onChange={(event) => {
              const preset = presets.data?.find((item) => item.id === event.target.value);
              if (preset) selectPreset(preset);
            }}
          >
            {presets.data?.map((preset) => (
              <option value={preset.id} key={preset.id}>{preset.name}</option>
            ))}
          </select>
          {selectedPreset ? <small>{selectedPreset.description}</small> : null}
        </label>
        <div className="form-row two">
          <label>
            Profile name
            <input
              value={name}
              onChange={(event) => {
                setNameEdited(true);
                setName(event.target.value);
              }}
              disabled={Boolean(profile)}
              aria-invalid={Boolean(nameError)}
              required
            />
            <small>
              Lowercase letters, numbers, and hyphens; start with a letter.
            </small>
            {nameError ? <small className="error-text">{nameError}</small> : null}
          </label>
          <label>
            API mode
            <select value={apiMode} onChange={(event) => setApiMode(event.target.value)}>
              <option value="chat_completions">Chat Completions</option>
              <option value="responses">Responses</option>
            </select>
          </label>
        </div>
        <label>
          Model
          <input
            value={model}
            onChange={(event) => setModel(event.target.value)}
            placeholder={selectedPreset?.model_placeholder ?? "model-name"}
            required
          />
        </label>
        <label>
          Base URL
          <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} />
        </label>
        <label>
          API key
          <input
            type="password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder={
              profile?.has_api_key
                ? "Leave blank to keep the existing key"
                : "Stored encrypted; never returned by the API"
            }
          />
        </label>
        {presetId === "huggingface" ? (
          <label>
            Billing organization (optional)
            <input
              value={billingOrganization}
              onChange={(event) => setBillingOrganization(event.target.value)}
              placeholder="your-org-name"
            />
            <small>
              Sent as <code>X-HF-Bill-To</code>. Use this when inference is billed to a
              Hugging Face Team/Enterprise organization or resource group.
            </small>
          </label>
        ) : null}
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={isDefault}
            onChange={(event) => setIsDefault(event.target.checked)}
          />
          Make this the default model profile
        </label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" disabled={mutation.isPending || !model.trim() || Boolean(nameError)}>
            {mutation.isPending ? "Saving…" : "Save profile"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
