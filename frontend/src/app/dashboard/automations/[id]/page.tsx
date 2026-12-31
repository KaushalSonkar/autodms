"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ExternalLink,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  X,
} from "lucide-react";
import { useToast } from "@/components/providers";
import { Button, Card, Input, Skeleton, StatusBadge, Textarea } from "@/components/ui";
import { ApiError, apiFetch, formatDate } from "@/lib/api";
import type {
  Automation,
  LogsPageResponse,
  MatchMode,
  PollSyncResult,
} from "@/lib/types";

export default function AutomationDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();

  const [auto, setAuto] = useState<Automation | null>(null);
  const [logs, setLogs] = useState<LogsPageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [keywordInput, setKeywordInput] = useState("");
  const [keywords, setKeywords] = useState<string[]>([]);
  const [matchMode, setMatchMode] = useState<MatchMode>("contains");
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [dmMessage, setDmMessage] = useState("");

  const loadData = useCallback(async () => {
    try {
      const [a, l] = await Promise.all([
        apiFetch<Automation>(`/api/automations/${id}`),
        apiFetch<LogsPageResponse>(`/api/logs?automation_id=${id}&page_size=20`),
      ]);
      setAuto(a);
      setLogs(l);
      setName(a.automation_name);
      setKeywords(a.keywords);
      setMatchMode(a.match_mode);
      setCaseSensitive(a.case_sensitive);
      setDmMessage(a.dm_message);
    } catch (err) {
      toast.error("Failed to load automation", err instanceof ApiError ? err.message : undefined);
    } finally {
      setLoading(false);
    }
  }, [id, toast]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const addKeyword = (raw: string) => {
    const parts = raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (!parts.length) return;
    setKeywords((prev) => {
      const seen = new Set(prev.map((k) => k.toLowerCase()));
      const next = [...prev];
      for (const p of parts) {
        if (!seen.has(p.toLowerCase()) && next.length < 30) {
          seen.add(p.toLowerCase());
          next.push(p);
        }
      }
      return next;
    });
    setKeywordInput("");
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!keywords.length) {
      toast.error("Add at least one trigger keyword");
      return;
    }
    setSaving(true);
    try {
      await apiFetch(`/api/automations/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          automation_name: name.trim(),
          keywords,
          match_mode: matchMode,
          case_sensitive: caseSensitive,
          dm_message: dmMessage.trim(),
        }),
      });
      toast.success("Changes saved");
      await loadData();
    } catch (err) {
      toast.error("Save failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setSaving(false);
    }
  };

  const handleLifecycle = async (action: "start" | "pause" | "resume") => {
    setBusyAction(action);
    try {
      await apiFetch(`/api/automations/${id}/${action}`, { method: "POST" });
      toast.success(action === "pause" ? "Automation paused" : "Automation active");
      await loadData();
    } catch (err) {
      toast.error("Action failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  const handlePoll = async () => {
    setBusyAction("poll");
    try {
      const res = await apiFetch<PollSyncResult>(`/api/automations/${id}/poll`, { method: "POST" });
      if (res.error) {
        toast.error("Sync finished with warning", res.error);
      } else {
        toast.success(
          "Sync complete",
          `Fetched ${res.comments_fetched} · Sent ${res.replies_sent} · Skipped ${res.replies_skipped} · Failed ${res.replies_failed}`
        );
      }
      await loadData();
    } catch (err) {
      toast.error("Sync failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm("Delete this automation and all of its activity logs?")) return;
    setBusyAction("delete");
    try {
      await apiFetch(`/api/automations/${id}`, { method: "DELETE" });
      toast.success("Automation deleted");
      router.push("/dashboard/automations");
    } catch (err) {
      toast.error("Delete failed", err instanceof ApiError ? err.message : undefined);
      setBusyAction(null);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-56" />
        <Skeleton className="h-80 w-full" />
      </div>
    );
  }

  if (!auto) {
    return (
      <Card className="p-8 text-center">
        <p className="text-sm text-zinc-600 dark:text-zinc-400">Automation not found.</p>
        <Link href="/dashboard/automations" className="mt-4 inline-block text-sm text-violet-600">
          Back to Automations
        </Link>
      </Card>
    );
  }

  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            href="/dashboard/automations"
            className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Automations
          </Link>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
              {auto.automation_name}
            </h1>
            <StatusBadge status={auto.status} />
          </div>
          <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
            @{auto.instagram_username} · Reel ID: <code>{auto.reel_id}</code> · Last polled:{" "}
            {formatDate(auto.last_polled_at, true)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {auto.status === "draft" && (
            <Button
              variant="gradient"
              loading={busyAction === "start"}
              onClick={() => handleLifecycle("start")}
            >
              <Play className="h-4 w-4" /> Start
            </Button>
          )}
          {auto.status === "active" && (
            <>
              <Button
                variant="secondary"
                loading={busyAction === "poll"}
                onClick={handlePoll}
              >
                <RefreshCw className="h-4 w-4" /> Sync Comments
              </Button>
              <Button
                variant="secondary"
                loading={busyAction === "pause"}
                onClick={() => handleLifecycle("pause")}
              >
                <Pause className="h-4 w-4" /> Pause
              </Button>
            </>
          )}
          {auto.status === "paused" && (
            <Button
              variant="gradient"
              loading={busyAction === "resume"}
              onClick={() => handleLifecycle("resume")}
            >
              <Play className="h-4 w-4" /> Resume
            </Button>
          )}
          <Button variant="danger" loading={busyAction === "delete"} onClick={handleDelete}>
            <Trash2 className="h-4 w-4" /> Delete
          </Button>
        </div>
      </div>

      {auto.last_poll_error && (
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-800 dark:text-amber-200">
          <strong>Latest polling error:</strong> {auto.last_poll_error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <form onSubmit={handleSave} className="space-y-5 lg:col-span-2">
          <Card className="space-y-4 p-5 sm:p-6">
            <h2 className="text-base font-semibold text-zinc-900 dark:text-white">
              Edit Configuration
            </h2>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                Automation Name
              </label>
              <Input value={name} onChange={(e) => setName(e.target.value)} required />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                Trigger Keywords
              </label>
              <div className="flex gap-2">
                <Input
                  value={keywordInput}
                  onChange={(e) => setKeywordInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === ",") {
                      e.preventDefault();
                      addKeyword(keywordInput);
                    }
                  }}
                  placeholder="Add keyword and press Enter"
                />
                <Button type="button" variant="secondary" onClick={() => addKeyword(keywordInput)}>
                  <Plus className="h-4 w-4" /> Add
                </Button>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {keywords.map((kw) => (
                  <span
                    key={kw}
                    className="inline-flex items-center gap-1 rounded-full bg-violet-500/12 px-3 py-1 text-xs font-medium text-violet-700 dark:text-violet-300"
                  >
                    {kw}
                    <button
                      type="button"
                      onClick={() => setKeywords((p) => p.filter((x) => x !== kw))}
                      className="cursor-pointer rounded-full hover:bg-violet-500/20"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </span>
                ))}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                  Match Mode
                </label>
                <select
                  value={matchMode}
                  onChange={(e) => setMatchMode(e.target.value as MatchMode)}
                  className="w-full rounded-xl border border-zinc-200 bg-white px-3.5 py-2.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <option value="contains">Contains word (recommended)</option>
                  <option value="exact">Exact match</option>
                </select>
              </div>
              <label className="flex cursor-pointer items-center justify-between self-end rounded-xl border border-zinc-200 px-3.5 py-2.5 text-xs dark:border-zinc-700">
                <span>Case-sensitive matching</span>
                <input
                  type="checkbox"
                  checked={caseSensitive}
                  onChange={(e) => setCaseSensitive(e.target.checked)}
                />
              </label>
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
                  DM Message
                </label>
                <span className="text-xs text-zinc-500">{dmMessage.length}/1000</span>
              </div>
              <Textarea
                rows={5}
                maxLength={1000}
                value={dmMessage}
                onChange={(e) => setDmMessage(e.target.value)}
                required
              />
            </div>

            <Button type="submit" variant="primary" loading={saving}>
              <Save className="h-4 w-4" /> Save Changes
            </Button>
          </Card>
        </form>

        <div className="space-y-5">
          <Card className="p-5">
            <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-zinc-500">
              Performance
            </h3>
            <dl className="grid grid-cols-3 gap-3 text-center">
              <div className="rounded-xl bg-zinc-50 p-3 dark:bg-zinc-950/60">
                <dt className="text-[11px] text-zinc-500">Detected</dt>
                <dd className="mt-1 text-xl font-bold">{auto.comments_detected}</dd>
              </div>
              <div className="rounded-xl bg-emerald-500/10 p-3">
                <dt className="text-[11px] text-emerald-700 dark:text-emerald-300">Sent</dt>
                <dd className="mt-1 text-xl font-bold text-emerald-700 dark:text-emerald-300">
                  {auto.replies_sent}
                </dd>
              </div>
              <div className="rounded-xl bg-rose-500/10 p-3">
                <dt className="text-[11px] text-rose-700 dark:text-rose-300">Failed</dt>
                <dd className="mt-1 text-xl font-bold text-rose-700 dark:text-rose-300">
                  {auto.replies_failed}
                </dd>
              </div>
            </dl>
            {auto.reel_permalink && (
              <a
                href={auto.reel_permalink}
                target="_blank"
                rel="noreferrer"
                className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium text-violet-600 hover:underline dark:text-violet-400"
              >
                Open Reel on Instagram <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
          </Card>

          <Card className="p-5">
            <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-zinc-500">
              Recent Activity ({logs?.total || 0})
            </h3>
            {!logs || logs.items.length === 0 ? (
              <p className="text-xs text-zinc-500">No comments processed for this automation yet.</p>
            ) : (
              <div className="space-y-3">
                {logs.items.slice(0, 8).map((log) => (
                  <div
                    key={log.id}
                    className="rounded-xl border border-zinc-200/70 p-3 text-xs dark:border-zinc-800/70"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium text-zinc-800 dark:text-zinc-200">
                        {log.comment_text}
                      </span>
                      <StatusBadge status={log.reply_status} />
                    </div>
                    <p className="mt-1 text-[11px] text-zinc-500">
                      {log.matched_keyword ? `"${log.matched_keyword}" · ` : ""}
                      {log.detection_source} · {formatDate(log.processed_at, true)}
                    </p>
                    {log.error_message && (
                      <p className="mt-1 text-[11px] text-rose-600 dark:text-rose-400">
                        {log.error_message}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
