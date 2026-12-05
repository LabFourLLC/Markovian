"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Check, Cpu, KeyRound, Plus, Star, Trash2, Zap } from "lucide-react";
import { useState, type FormEvent } from "react";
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
    mutationFn: ({ slug, profile }: { slug: string; profile: string | null }) =>
      assignAgentModel(slug, profile),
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
              {agents.data?.map((agent) => (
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
                      })
                    }
                  >
                    <option value="">Use runtime default</option>
                    {profiles.data?.map((profile) => (
                      <option value={profile.name} key={profile.id}>{profile.name}</option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          </section>
        </div>
      </main>
      {showCreate || editing ? (
        <ModelProfileDialog
          profile={editing}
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

function ModelProfileDialog({
  profile,
  onClose,
  onCreated,
}: {
  profile: ModelProfile | null;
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
  const [name, setName] = useState(profile?.name ?? "hf-inference");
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

  const mutation = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = {
        name,
        provider:
          profile?.provider ?? selectedPreset?.provider ?? "openai_compatible",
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
    if (preset.id === "huggingface") setName("hf-inference");
    else if (preset.id === "openai") setName("openai");
    else if (preset.id === "ollama") setName("ollama");
    else setName("custom-model");
  }

  function submit(event: FormEvent) {
    event.preventDefault();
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
            onChange={(event) => setName(event.target.value)}
            disabled={Boolean(profile)}
            required
          />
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
          <button className="button primary" disabled={mutation.isPending || !model.trim()}>
            {mutation.isPending ? "Saving…" : "Save profile"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
