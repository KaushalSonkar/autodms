"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Edit3,
  Pause,
  Play,
  PlusCircle,
  RefreshCw,
  Search,
  Trash2,
  Workflow,
} from "lucide-react";
import { useToast } from "@/components/providers";
import { Button, Card, EmptyState, Input, Skeleton, StatusBadge } from "@/components/ui";
import { ApiError, apiFetch, formatDate } from "@/lib/api";
import type { Automation, InstagramAccount, PollSyncResult } from "@/lib/types";

export default function AutomationsPage() {
  const toast = useToast();
  const [automations, setAutomations] = useState<Automation[]>([]);
  const [accounts, setAccounts] = useState<InstagramAccount[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [accountFilter, setAccountFilter] = useState("all");
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (search.trim()) qs.set("search", search.trim());
      if (statusFilter !== "all") qs.set("status", statusFilter);
      if (accountFilter !== "all") qs.set("account_id", accountFilter);
      const [autos, accs] = await Promise.all([
        apiFetch<Automation[]>(`/api/automations?${qs.toString()}`),
        apiFetch<InstagramAccount[]>("/api/instagram/accounts"),
      ]);
      setAutomations(autos);
      setAccounts(accs);
    } catch (err) {
      toast.error("Failed to load automations", err instanceof ApiError ? err.message : undefined);
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, accountFilter, toast]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData();
    }, 180);
    return () => window.clearTimeout(timer);
  }, [loadData]);

  const handleLifecycle = async (auto: Automation, action: "start" | "pause" | "resume") => {
    setBusyId(auto.id);
    try {
      await apiFetch(`/api/automations/${auto.id}/${action}`, { method: "POST" });
      toast.success(
        action === "pause"
          ? `Paused "${auto.automation_name}"`
          : `Activated "${auto.automation_name}"`
      );
      await loadData();
    } catch (err) {
      toast.error("Action failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyId(null);
    }
  };

  const handlePoll = async (auto: Automation) => {
    setBusyId(auto.id);
    try {
      const res = await apiFetch<PollSyncResult>(`/api/automations/${auto.id}/poll`, {
        method: "POST",
      });
      if (res.error) {
        toast.error("Sync finished with warning", res.error);
      } else {
        toast.success(
          "Comment sync completed",
          `Fetched ${res.comments_fetched} · Sent ${res.replies_sent} · Skipped ${res.replies_skipped} · Failed ${res.replies_failed}`
        );
      }
      await loadData();
    } catch (err) {
      toast.error("Comment sync failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (auto: Automation) => {
    if (!window.confirm(`Delete automation "${auto.automation_name}" and its logs?`)) return;
    setBusyId(auto.id);
    try {
      await apiFetch(`/api/automations/${auto.id}`, { method: "DELETE" });
      toast.success("Automation deleted");
      await loadData();
    } catch (err) {
      toast.error("Delete failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
            Automations
          </h1>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Manage, start, pause, resume, sync, and audit all your Reel Comment-to-DM workflows.
          </p>
        </div>
        <Link href="/dashboard/automations/new">
          <Button variant="gradient">
            <PlusCircle className="h-4 w-4" />
            Create Automation
          </Button>
        </Link>
      </div>

      {/* Filters */}
      <Card className="p-4">
        <div className="grid gap-3 md:grid-cols-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
            <Input
              placeholder="Search name, Reel ID, caption, or account..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-9"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full rounded-xl border border-zinc-200 bg-white px-3.5 py-2.5 text-sm text-zinc-900 outline-none focus:border-violet-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
          >
            <option value="all">All statuses</option>
            <option value="active">Active</option>
            <option value="paused">Paused</option>
            <option value="draft">Draft</option>
          </select>
          <select
            value={accountFilter}
            onChange={(e) => setAccountFilter(e.target.value)}
            className="w-full rounded-xl border border-zinc-200 bg-white px-3.5 py-2.5 text-sm text-zinc-900 outline-none focus:border-violet-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
          >
            <option value="all">All Instagram accounts</option>
            {accounts.map((acc) => (
              <option key={acc.id} value={acc.id}>
                @{acc.username}
              </option>
            ))}
          </select>
        </div>
      </Card>

      {/* Table */}
      <Card className="overflow-hidden">
        {loading ? (
          <div className="space-y-3 p-6">
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        ) : automations.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={Workflow}
              title={
                search.trim() || statusFilter !== "all" || accountFilter !== "all"
                  ? "No matching automations"
                  : "No automations yet"
              }
              description={
                search.trim() || statusFilter !== "all" || accountFilter !== "all"
                  ? "Try clearing your search or status filters to see all automations."
                  : "Create your first Comment-to-DM workflow by selecting a connected Instagram account and Reel."
              }
              action={
                <Link href="/dashboard/automations/new">
                  <Button variant="primary">Create Automation</Button>
                </Link>
              }
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-zinc-200/80 bg-zinc-50/70 text-xs font-medium uppercase tracking-wide text-zinc-500 dark:border-zinc-800/80 dark:bg-zinc-950/60 dark:text-zinc-400">
                <tr>
                  <th className="px-5 py-3.5">Automation name</th>
                  <th className="px-5 py-3.5">Instagram account</th>
                  <th className="px-5 py-3.5">Selected Reel</th>
                  <th className="px-5 py-3.5">Keyword(s)</th>
                  <th className="px-5 py-3.5">Status</th>
                  <th className="px-5 py-3.5">Created date</th>
                  <th className="px-5 py-3.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200/70 dark:divide-zinc-800/70">
                {automations.map((auto) => (
                  <tr
                    key={auto.id}
                    className="transition hover:bg-zinc-50/70 dark:hover:bg-zinc-800/40"
                  >
                    <td className="px-5 py-4">
                      <Link
                        href={`/dashboard/automations/${auto.id}`}
                        className="font-semibold text-zinc-900 hover:text-violet-600 dark:text-white dark:hover:text-violet-400"
                      >
                        {auto.automation_name}
                      </Link>
                      <p className="mt-0.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                        {auto.replies_sent} sent · {auto.replies_failed} failed
                      </p>
                    </td>
                    <td className="px-5 py-4 text-zinc-700 dark:text-zinc-300">
                      @{auto.instagram_username}
                    </td>
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-2.5">
                        {auto.reel_thumbnail_url ? (
                          <img
                            src={auto.reel_thumbnail_url}
                            alt={auto.reel_id}
                            className="h-10 w-8 rounded-md object-cover"
                          />
                        ) : (
                          <div className="flex h-10 w-8 items-center justify-center rounded-md bg-zinc-200 text-[10px] font-medium text-zinc-500 dark:bg-zinc-800">
                            Reel
                          </div>
                        )}
                        <div className="min-w-0 max-w-[160px]">
                          <p className="truncate text-xs text-zinc-800 dark:text-zinc-200">
                            {auto.reel_caption || "No caption"}
                          </p>
                          <p className="truncate font-mono text-[10px] text-zinc-500">
                            {auto.reel_id}
                          </p>
                        </div>
                      </div>
                    </td>
                    <td className="px-5 py-4">
                      <div className="flex max-w-[190px] flex-wrap gap-1">
                        {auto.keywords.slice(0, 3).map((kw) => (
                          <span
                            key={kw}
                            className="rounded-md bg-violet-500/10 px-2 py-0.5 text-[11px] font-medium text-violet-700 dark:text-violet-300"
                          >
                            {kw}
                          </span>
                        ))}
                        {auto.keywords.length > 3 && (
                          <span className="text-[11px] text-zinc-500">
                            +{auto.keywords.length - 3}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-4">
                      <StatusBadge status={auto.status} />
                    </td>
                    <td className="whitespace-nowrap px-5 py-4 text-xs text-zinc-500 dark:text-zinc-400">
                      {formatDate(auto.created_at)}
                    </td>
                    <td className="px-5 py-4">
                      <div className="flex items-center justify-end gap-1.5">
                        {auto.status === "draft" && (
                          <Button
                            size="sm"
                            variant="primary"
                            loading={busyId === auto.id}
                            onClick={() => handleLifecycle(auto, "start")}
                            title="Start Automation"
                          >
                            <Play className="h-3.5 w-3.5" />
                          </Button>
                        )}
                        {auto.status === "active" && (
                          <>
                            <Button
                              size="sm"
                              variant="secondary"
                              loading={busyId === auto.id}
                              onClick={() => handlePoll(auto)}
                              title="Sync comments now via Meta API"
                            >
                              <RefreshCw className="h-3.5 w-3.5" />
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              loading={busyId === auto.id}
                              onClick={() => handleLifecycle(auto, "pause")}
                              title="Pause Automation"
                            >
                              <Pause className="h-3.5 w-3.5" />
                            </Button>
                          </>
                        )}
                        {auto.status === "paused" && (
                          <Button
                            size="sm"
                            variant="primary"
                            loading={busyId === auto.id}
                            onClick={() => handleLifecycle(auto, "resume")}
                            title="Resume Automation"
                          >
                            <Play className="h-3.5 w-3.5" />
                          </Button>
                        )}
                        <Link href={`/dashboard/automations/${auto.id}`}>
                          <Button size="sm" variant="ghost" title="Edit Automation">
                            <Edit3 className="h-3.5 w-3.5" />
                          </Button>
                        </Link>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={busyId === auto.id}
                          onClick={() => handleDelete(auto)}
                          className="hover:bg-rose-500/10 hover:text-rose-600 dark:hover:text-rose-400"
                          title="Delete Automation"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
