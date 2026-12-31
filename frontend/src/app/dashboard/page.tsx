"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Instagram,
  MessageSquareText,
  PauseCircle,
  PlayCircle,
  PlusCircle,
  Workflow,
  XCircle,
} from "lucide-react";
import { Button, Card, EmptyState, Skeleton, StatusBadge } from "@/components/ui";
import { apiFetch, formatDate } from "@/lib/api";
import type {
  Automation,
  DashboardStats,
  IntegrationStatus,
  LogsPageResponse,
} from "@/lib/types";

export default function DashboardOverviewPage() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [automations, setAutomations] = useState<Automation[]>([]);
  const [recentLogs, setRecentLogs] = useState<LogsPageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const [s, st, autos, logs] = await Promise.all([
          apiFetch<DashboardStats>("/api/dashboard/stats"),
          apiFetch<IntegrationStatus>("/api/system/status"),
          apiFetch<Automation[]>("/api/automations"),
          apiFetch<LogsPageResponse>("/api/logs?page=1&page_size=6"),
        ]);
        if (!active) return;
        setStats(s);
        setStatus(st);
        setAutomations(autos.slice(0, 5));
        setRecentLogs(logs);
      } catch (err) {
        if (!active) return;
        setErrorMsg(err instanceof Error ? err.message : "Failed to load dashboard overview.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, []);

  const kpis = stats
    ? [
        { label: "Connected Accounts", value: stats.connected_accounts, icon: Instagram, color: "text-pink-500 bg-pink-500/10" },
        { label: "Total Automations", value: stats.total_automations, icon: Workflow, color: "text-violet-500 bg-violet-500/10" },
        { label: "Active Automations", value: stats.active_automations, icon: PlayCircle, color: "text-emerald-500 bg-emerald-500/10" },
        { label: "Paused Automations", value: stats.paused_automations, icon: PauseCircle, color: "text-amber-500 bg-amber-500/10" },
        { label: "Comments Detected", value: stats.comments_detected, icon: MessageSquareText, color: "text-sky-500 bg-sky-500/10" },
        { label: "Successful DM Replies", value: stats.dm_replies_sent, icon: CheckCircle2, color: "text-emerald-500 bg-emerald-500/10" },
        { label: "Failed DM Replies", value: stats.dm_replies_failed, icon: XCircle, color: "text-rose-500 bg-rose-500/10" },
      ]
    : [];

  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
            Dashboard
          </h1>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Real-time overview of your Instagram Comment-to-DM automations and delivery metrics.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Link href="/dashboard/accounts">
            <Button variant="secondary">
              <Instagram className="h-4 w-4" />
              Connect Instagram
            </Button>
          </Link>
          <Link href="/dashboard/automations/new">
            <Button variant="gradient">
              <PlusCircle className="h-4 w-4" />
              Create Automation
            </Button>
          </Link>
        </div>
      </div>

      {status && !status.meta_configured && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-800 dark:text-amber-200">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <p className="font-semibold">Meta Developer credentials not configured yet</p>
            <p className="mt-0.5 text-xs opacity-90">
              To connect real Instagram Creator/Business accounts via OAuth, set{" "}
              <code className="rounded bg-black/10 px-1 py-0.5 dark:bg-white/10">META_APP_ID</code>,{" "}
              <code className="rounded bg-black/10 px-1 py-0.5 dark:bg-white/10">META_APP_SECRET</code>,{" "}
              <code className="rounded bg-black/10 px-1 py-0.5 dark:bg-white/10">META_REDIRECT_URI</code>, and{" "}
              <code className="rounded bg-black/10 px-1 py-0.5 dark:bg-white/10">META_WEBHOOK_VERIFY_TOKEN</code>{" "}
              in your backend environment. Check{" "}
              <Link href="/dashboard/settings" className="underline">
                Settings
              </Link>{" "}
              for exact setup details.
            </p>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {loading
          ? Array.from({ length: 7 }).map((_, i) => <Skeleton key={i} className="h-28" />)
          : kpis.map((item) => {
              const Icon = item.icon;
              return (
                <Card key={item.label} className="p-5">
                  <div className="flex items-start justify-between">
                    <p className="text-xs font-medium text-zinc-500 dark:text-zinc-400">
                      {item.label}
                    </p>
                    <div className={`rounded-xl p-2 ${item.color}`}>
                      <Icon className="h-4 w-4" />
                    </div>
                  </div>
                  <p className="mt-3 text-3xl font-bold tracking-tight text-zinc-900 dark:text-white">
                    {item.value.toLocaleString()}
                  </p>
                </Card>
              );
            })}
      </div>

      {/* Recent Automations + Activity */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="flex flex-col p-5 sm:p-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-semibold text-zinc-900 dark:text-white">
              Recent Automations
            </h2>
            <Link
              href="/dashboard/automations"
              className="inline-flex items-center gap-1 text-xs font-medium text-violet-600 hover:text-violet-500 dark:text-violet-400"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {loading ? (
            <div className="space-y-2.5">
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          ) : automations.length === 0 ? (
            <div className="flex flex-1 flex-col justify-center">
              <EmptyState
                icon={Workflow}
                title="No automations yet"
                description="Connect your Instagram account and build your first Reel Comment-to-DM automation."
                action={
                  <Link href="/dashboard/automations/new">
                    <Button size="sm" variant="primary">
                      Create Automation
                    </Button>
                  </Link>
                }
              />
            </div>
          ) : (
            <div className="divide-y divide-zinc-200/70 dark:divide-zinc-800/70">
              {automations.map((auto) => (
                <Link
                  key={auto.id}
                  href={`/dashboard/automations/${auto.id}`}
                  className="flex items-center justify-between gap-3 py-3 transition hover:opacity-85"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-zinc-900 dark:text-zinc-100">
                      {auto.automation_name}
                    </p>
                    <p className="truncate text-xs text-zinc-500 dark:text-zinc-400">
                      @{auto.instagram_username} · Keywords: {auto.keywords.join(", ")}
                    </p>
                  </div>
                  <StatusBadge status={auto.status} />
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card className="flex flex-col p-5 sm:p-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-semibold text-zinc-900 dark:text-white">
              Recent Delivery Logs
            </h2>
            <Link
              href="/dashboard/logs"
              className="inline-flex items-center gap-1 text-xs font-medium text-violet-600 hover:text-violet-500 dark:text-violet-400"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {loading ? (
            <div className="space-y-2.5">
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          ) : !recentLogs || recentLogs.items.length === 0 ? (
            <div className="flex flex-1 flex-col justify-center">
              <EmptyState
                icon={MessageSquareText}
                title="No comments processed yet"
                description="Once an active automation detects a matching comment via Meta Webhooks or polling, delivery status appears here."
              />
            </div>
          ) : (
            <div className="divide-y divide-zinc-200/70 dark:divide-zinc-800/70">
              {recentLogs.items.map((log) => (
                <div key={log.id} className="flex items-start justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-zinc-900 dark:text-zinc-100">
                      {log.comment_text || "(empty comment)"}
                    </p>
                    <p className="truncate text-xs text-zinc-500 dark:text-zinc-400">
                      {log.matched_keyword ? `Matched "${log.matched_keyword}" · ` : ""}
                      {formatDate(log.processed_at, true)}
                    </p>
                  </div>
                  <StatusBadge status={log.reply_status} />
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
