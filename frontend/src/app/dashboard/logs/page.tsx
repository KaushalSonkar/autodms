"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity, ChevronLeft, ChevronRight, RefreshCw, Search } from "lucide-react";
import { useToast } from "@/components/providers";
import { Button, Card, EmptyState, Input, Skeleton, StatusBadge } from "@/components/ui";
import { ApiError, apiFetch, formatDate } from "@/lib/api";
import type { Automation, LogsPageResponse } from "@/lib/types";

export default function ActivityLogsPage() {
  const toast = useToast();
  const [data, setData] = useState<LogsPageResponse | null>(null);
  const [automations, setAutomations] = useState<Automation[]>([]);
  const [loading, setLoading] = useState(true);

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [autoFilter, setAutoFilter] = useState("all");

  const loadLogs = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "20" });
      if (search.trim()) qs.set("search", search.trim());
      if (statusFilter !== "all") qs.set("status", statusFilter);
      if (sourceFilter !== "all") qs.set("source", sourceFilter);
      if (autoFilter !== "all") qs.set("automation_id", autoFilter);

      const [res, autos] = await Promise.all([
        apiFetch<LogsPageResponse>(`/api/logs?${qs.toString()}`),
        apiFetch<Automation[]>("/api/automations"),
      ]);
      setData(res);
      setAutomations(autos);
    } catch (err) {
      toast.error("Failed to load logs", err instanceof ApiError ? err.message : undefined);
    } finally {
      setLoading(false);
    }
  }, [page, search, statusFilter, sourceFilter, autoFilter, toast]);

  useEffect(() => {
    const t = window.setTimeout(() => void loadLogs(), 180);
    return () => window.clearTimeout(t);
  }, [loadLogs]);

  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
            Activity Logs
          </h1>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Audit trail of every detected comment, matched keyword, Meta message ID, and API error.
          </p>
        </div>
        <Button variant="secondary" onClick={() => void loadLogs()} loading={loading}>
          <RefreshCw className="h-4 w-4" /> Refresh
        </Button>
      </div>

      {/* Filters */}
      <Card className="p-4">
        <div className="grid gap-3 md:grid-cols-4">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
            <Input
              placeholder="Search comment, ID, Reel ID..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              className="pl-9"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
          >
            <option value="all">All delivery statuses</option>
            <option value="success">Success</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
            <option value="skipped">Skipped</option>
          </select>
          <select
            value={sourceFilter}
            onChange={(e) => {
              setSourceFilter(e.target.value);
              setPage(1);
            }}
            className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
          >
            <option value="all">All sources</option>
            <option value="webhook">Webhook</option>
            <option value="polling">Polling fallback</option>
          </select>
          <select
            value={autoFilter}
            onChange={(e) => {
              setAutoFilter(e.target.value);
              setPage(1);
            }}
            className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
          >
            <option value="all">All automations</option>
            {automations.map((a) => (
              <option key={a.id} value={a.id}>
                {a.automation_name}
              </option>
            ))}
          </select>
        </div>
      </Card>

      <Card className="overflow-hidden">
        {loading ? (
          <div className="space-y-3 p-6">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : !data || data.items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={Activity}
              title="No activity logs yet"
              description="Processed comments detected via Meta Webhooks or compliant Reel polling will appear here with real delivery statuses."
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-zinc-200/80 bg-zinc-50/70 font-medium uppercase tracking-wide text-zinc-500 dark:border-zinc-800/80 dark:bg-zinc-950/60 dark:text-zinc-400">
                  <tr>
                    <th className="px-4 py-3.5">Comment ID / Reel ID</th>
                    <th className="px-4 py-3.5">Comment Text</th>
                    <th className="px-4 py-3.5">Matched Keyword</th>
                    <th className="px-4 py-3.5">DM Status</th>
                    <th className="px-4 py-3.5">Timestamp</th>
                    <th className="px-4 py-3.5">Meta ID / Error Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-200/70 dark:divide-zinc-800/70">
                  {data.items.map((log) => (
                    <tr
                      key={log.id}
                      className="align-top transition hover:bg-zinc-50/70 dark:hover:bg-zinc-800/40"
                    >
                      <td className="px-4 py-3.5 font-mono">
                        <p className="text-zinc-900 dark:text-zinc-100">{log.comment_id}</p>
                        <p className="mt-0.5 text-[10px] text-zinc-500">Reel: {log.reel_id}</p>
                        <p className="mt-0.5 font-sans text-[10px] text-zinc-500">
                          {log.automation_name} · {log.detection_source}
                        </p>
                      </td>
                      <td className="max-w-[240px] px-4 py-3.5">
                        <p className="break-words text-zinc-800 dark:text-zinc-200">
                          {log.comment_text}
                        </p>
                        {log.commenter_username && (
                          <p className="mt-0.5 text-[10px] text-zinc-500">
                            @{log.commenter_username}
                          </p>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        {log.matched_keyword ? (
                          <span className="rounded-md bg-violet-500/10 px-2 py-0.5 font-medium text-violet-700 dark:text-violet-300">
                            {log.matched_keyword}
                          </span>
                        ) : (
                          <span className="text-zinc-400">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={log.reply_status} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3.5 text-zinc-500 dark:text-zinc-400">
                        {formatDate(log.processed_at, true)}
                      </td>
                      <td className="max-w-[260px] px-4 py-3.5">
                        {log.meta_message_id && (
                          <p className="truncate font-mono text-[10px] text-emerald-600 dark:text-emerald-400">
                            msg_id: {log.meta_message_id}
                          </p>
                        )}
                        {log.error_message && (
                          <p className="break-words text-[11px] text-rose-600 dark:text-rose-400">
                            {log.error_code ? `[${log.error_code}] ` : ""}
                            {log.error_message}
                          </p>
                        )}
                        {!log.meta_message_id && !log.error_message && (
                          <span className="text-zinc-400">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between border-t border-zinc-200/70 px-4 py-3 text-xs text-zinc-500 dark:border-zinc-800/70">
              <span>
                Showing {data.items.length} of {data.total} events
              </span>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  <ChevronLeft className="h-3.5 w-3.5" /> Prev
                </Button>
                <span>
                  Page {data.page} / {data.total_pages}
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={page >= data.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
