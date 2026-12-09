"use client";

import React, { useEffect, useState } from "react";
import { History, RotateCcw, Save } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { AlertBanner, Button, Skeleton } from "@/components/ui";

interface TemplateVersion {
  id: number;
  version_number: number;
  system_prompt: string;
  user_prompt_template: string;
  change_note: string;
  created_at: string | null;
}

interface PromptTemplateData {
  id: number;
  slug: string;
  name: string;
  brand_voice: string;
  title_format_rule: string;
  description_template: string;
  required_fields: string[];
  forbidden_words: string[];
  seo_title_max_len: number;
  seo_desc_max_len: number;
  category_mappings: Record<string, string>;
  tag_normalization_rules: Record<string, string>;
  current_version: number;
  versions: TemplateVersion[];
}

export default function PromptTemplatesPage() {
  const [tmpl, setTmpl] = useState<PromptTemplateData | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [brandVoice, setBrandVoice] = useState("");
  const [titleRule, setTitleRule] = useState("");
  const [descTemplate, setDescTemplate] = useState("");
  const [forbiddenText, setForbiddenText] = useState("");
  const [seoTitleMax, setSeoTitleMax] = useState(60);
  const [seoDescMax, setSeoDescMax] = useState(155);
  const [systemPrompt, setSystemPrompt] = useState("");
  const [userPrompt, setUserPrompt] = useState("");
  const [changeNote, setChangeNote] = useState("");

  const hydrate = (t: PromptTemplateData) => {
    setTmpl(t);
    setName(t.name);
    setBrandVoice(t.brand_voice);
    setTitleRule(t.title_format_rule);
    setDescTemplate(t.description_template);
    setForbiddenText((t.forbidden_words || []).join(", "));
    setSeoTitleMax(t.seo_title_max_len);
    setSeoDescMax(t.seo_desc_max_len);
    const latest = t.versions[0];
    setSystemPrompt(latest?.system_prompt || "");
    setUserPrompt(latest?.user_prompt_template || "");
    setChangeNote("");
  };

  useEffect(() => {
    apiFetch<{ items: PromptTemplateData[] }>("/api/templates")
      .then((res) => {
        if (res.items?.[0]) hydrate(res.items[0]);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  const handleSaveNewVersion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tmpl) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiFetch<PromptTemplateData>(
        `/api/templates/${tmpl.id}`,
        {
          method: "PUT",
          body: JSON.stringify({
            name,
            brand_voice: brandVoice,
            title_format_rule: titleRule,
            description_template: descTemplate,
            required_fields: tmpl.required_fields,
            forbidden_words: forbiddenText
              .split(",")
              .map((s) => s.trim())
              .filter(Boolean),
            seo_title_max_len: Number(seoTitleMax),
            seo_desc_max_len: Number(seoDescMax),
            category_mappings: tmpl.category_mappings,
            tag_normalization_rules: tmpl.tag_normalization_rules,
            system_prompt: systemPrompt,
            user_prompt_template: userPrompt,
            change_note: changeNote.trim() || "Updated retail formatting rules",
          }),
        }
      );
      hydrate(updated);
      setSuccess(`Published Prompt Template v${updated.current_version}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save template.");
    } finally {
      setSaving(false);
    }
  };

  const handleRollback = async (versionId: number) => {
    if (!tmpl) return;
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiFetch<PromptTemplateData>(
        `/api/templates/${tmpl.id}/rollback/${versionId}`,
        { method: "POST" }
      );
      hydrate(updated);
      setSuccess(`Rolled back and published as v${updated.current_version}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rollback failed.");
    }
  };

  if (loading) return <Skeleton className="h-96" />;

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">
          Retailer Prompt Templates &amp; Formatting Governance
        </h1>
        <p className="text-sm text-slate-600 mt-0.5">
          Control brand voice, title naming rules, forbidden hype phrases, SEO length limits, and version history
        </p>
      </div>

      {error && <AlertBanner tone="error" title="Template update error">{error}</AlertBanner>}
      {success && <AlertBanner tone="success" title={success} />}

      {tmpl && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <form
            onSubmit={handleSaveNewVersion}
            className="lg:col-span-8 rounded-xl border border-slate-200 bg-white p-5 space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Active Standard: {tmpl.name} (v{tmpl.current_version})
              </h2>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Title Formatting Pattern
              </label>
              <input
                type="text"
                value={titleRule}
                onChange={(e) => setTitleRule(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Brand Voice Guidelines
              </label>
              <textarea
                rows={3}
                value={brandVoice}
                onChange={(e) => setBrandVoice(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Forbidden Words / Phrases (comma-separated — automatically scrubbed)
              </label>
              <input
                type="text"
                value={forbiddenText}
                onChange={(e) => setForbiddenText(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Max SEO Title Length
                </label>
                <input
                  type="number"
                  min={30}
                  max={100}
                  value={seoTitleMax}
                  onChange={(e) => setSeoTitleMax(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Max SEO Description Length
                </label>
                <input
                  type="number"
                  min={70}
                  max={300}
                  value={seoDescMax}
                  onChange={(e) => setSeoDescMax(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                System Instruction Prompt
              </label>
              <textarea
                rows={4}
                value={systemPrompt}
                onChange={(e) => setSystemPrompt(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Version Change Note
              </label>
              <input
                type="text"
                placeholder="e.g. Added stricter edition naming rule for Funko Chase variants"
                value={changeNote}
                onChange={(e) => setChangeNote(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <Button type="submit" loading={saving}>
              <Save className="w-4 h-4" />
              <span>Publish New Prompt Version</span>
            </Button>
          </form>

          {/* Version History Rail */}
          <section className="lg:col-span-4 rounded-xl border border-slate-200 bg-white p-4 space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <History className="w-4 h-4 text-slate-600" />
              <span>Prompt Version History</span>
            </div>

            <div className="space-y-2.5">
              {tmpl.versions.map((v) => (
                <div
                  key={v.id}
                  className="rounded-lg border border-slate-200 p-3 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between font-semibold text-slate-900">
                    <span>Version v{v.version_number}</span>
                    {v.version_number === tmpl.current_version ? (
                      <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-900 text-[10px]">
                        Active
                      </span>
                    ) : (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => handleRollback(v.id)}
                      >
                        <RotateCcw className="w-3 h-3" />
                        <span>Restore</span>
                      </Button>
                    )}
                  </div>
                  <p className="text-slate-700">{v.change_note}</p>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
