"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Instagram,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Webhook,
  Workflow,
} from "lucide-react";
import { useToast } from "@/components/providers";
import { Button, Card, EmptyState, Skeleton, StatusBadge } from "@/components/ui";
import { ApiError, apiFetch, formatDate } from "@/lib/api";
import type { InstagramAccount, IntegrationStatus } from "@/lib/types";

function AccountsContent() {
  const searchParams = useSearchParams();
  const toast = useToast();
  const [accounts, setAccounts] = useState<InstagramAccount[]>([]);
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [connecting, setConnecting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [accs, st] = await Promise.all([
        apiFetch<InstagramAccount[]>("/api/instagram/accounts"),
        apiFetch<IntegrationStatus>("/api/system/status"),
      ]);
      setAccounts(accs);
      setStatus(st);
    } catch (err) {
      toast.error("Failed to load accounts", err instanceof ApiError ? err.message : undefined);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    const connected = searchParams.get("connected");
    const username = searchParams.get("username");
    const error = searchParams.get("error");
    const webhookWarning = searchParams.get("webhook_warning");

    if (connected === "1") {
      toast.success(
        username ? `Connected @${username}` : "Instagram account connected!",
        webhookWarning || "Your token is encrypted securely server-side."
      );
      window.history.replaceState({}, "", "/dashboard/accounts");
    } else if (error) {
      toast.error("Instagram connection failed", error);
      window.history.replaceState({}, "", "/dashboard/accounts");
    }
  }, [searchParams, toast]);

  const handleConnect = async () => {
    setConnecting(true);
    try {
      const res = await apiFetch<{ authorization_url: string }>(
        "/api/instagram/connect-url?redirect_after=/dashboard/accounts"
      );
      window.location.href = res.authorization_url;
    } catch (err) {
      toast.error(
        "Cannot start Instagram OAuth",
        err instanceof ApiError ? err.message : "Unexpected error."
      );
      setConnecting(false);
    }
  };

  const handleRefreshToken = async (acc: InstagramAccount) => {
    setBusyId(acc.id);
    try {
      await apiFetch(`/api/instagram/accounts/${acc.id}/refresh-token`, { method: "POST" });
      toast.success(`Token refreshed for @${acc.username}`);
      await loadData();
    } catch (err) {
      toast.error("Token refresh failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyId(null);
    }
  };

  const handleSubscribeWebhook = async (acc: InstagramAccount) => {
    setBusyId(acc.id);
    try {
      await apiFetch(`/api/instagram/accounts/${acc.id}/subscribe-webhooks`, { method: "POST" });
      toast.success(`Webhooks subscribed for @${acc.username}`);
      await loadData();
    } catch (err) {
      toast.error("Webhook subscription failed", err instanceof ApiError ? err.message : undefined);
      await loadData();
    } finally {
      setBusyId(null);
    }
  };

  const handleDisconnect = async (acc: InstagramAccount) => {
    const confirmed = window.confirm(
      `Disconnect @${acc.username}? This removes its encrypted access token, ${acc.automation_count} automation(s), and associated logs immediately.`
    );
    if (!confirmed) return;
    setBusyId(acc.id);
    try {
      const res = await apiFetch<{ message: string }>(`/api/instagram/accounts/${acc.id}`, {
        method: "DELETE",
      });
      toast.success("Account disconnected", res.message);
      await loadData();
    } catch (err) {
      toast.error("Disconnect failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
            Instagram Accounts
          </h1>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Connect Creator or Business accounts using official Meta Instagram Login OAuth.
          </p>
        </div>
        <Button
          variant="gradient"
          size="lg"
          loading={connecting}
          onClick={handleConnect}
          disabled={status ? !status.meta_configured : false}
        >
          <Instagram className="h-4 w-4" />
          Connect Instagram
        </Button>
      </div>

      {status && !status.meta_configured && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-800 dark:text-amber-200">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          <div className="space-y-1">
            <p className="font-semibold">Meta OAuth App Not Configured</p>
            <p className="text-xs opacity-90">
              Configure <code>META_APP_ID</code>, <code>META_APP_SECRET</code>, and{" "}
              <code>META_REDIRECT_URI</code> (currently <code>{status.meta_redirect_uri}</code>) in
              your backend <code>.env</code> file and restart FastAPI to enable the official{" "}
              <strong>Connect Instagram</strong> button. No manual token pasting is ever required.
            </p>
          </div>
        </div>
      )}

      {/* Security & scopes callout */}
      <Card className="p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="rounded-xl bg-violet-500/10 p-2 text-violet-600 dark:text-violet-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-semibold text-zinc-900 dark:text-white">
                Official Meta OAuth — Minimum Required Permissions
              </p>
              <p className="mt-0.5 text-xs text-zinc-600 dark:text-zinc-400">
                Uses{" "}
                {status?.meta_auth_mode === "unified_login"
                  ? "Instagram API with Unified Login (graph.facebook.com)"
                  : "Instagram API with Instagram Login (graph.instagram.com)"}{" "}
                ({status?.meta_graph_api_version || "v25.0"}). Access tokens are Fernet-encrypted on
                the server and never exposed in browser code.
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {(
                  status?.meta_oauth_scopes || [
                    "instagram_business_basic",
                    "instagram_business_manage_comments",
                    "instagram_business_manage_messages",
                  ]
                ).map((scope) => (
                  <code
                    key={scope}
                    className="rounded-md bg-zinc-100 px-2 py-0.5 text-[11px] font-medium text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                  >
                    {scope}
                  </code>
                ))}
              </div>
            </div>
          </div>
        </div>
      </Card>

      {loading ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Skeleton className="h-48" />
          <Skeleton className="h-48" />
        </div>
      ) : accounts.length === 0 ? (
        <EmptyState
          icon={Instagram}
          title="No Instagram accounts connected"
          description={
            status && !status.meta_configured
              ? "Configure your Meta Developer App credentials in .env first, then return here to authorize your Business or Creator account via official OAuth."
              : "Click Connect Instagram to authorize your Business or Creator account via Meta's official OAuth screen."
          }
          action={
            <Button
              variant="gradient"
              onClick={handleConnect}
              loading={connecting}
              disabled={status ? !status.meta_configured : false}
            >
              <Instagram className="h-4 w-4" />
              Connect Instagram
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {accounts.map((acc) => (
            <Card key={acc.id} className="flex flex-col justify-between p-5">
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3.5">
                    {acc.profile_picture_url ? (
                      <img
                        src={acc.profile_picture_url}
                        alt={`@${acc.username}`}
                        className="h-14 w-14 rounded-full border border-zinc-200 object-cover dark:border-zinc-700"
                      />
                    ) : (
                      <div className="brand-gradient flex h-14 w-14 items-center justify-center rounded-full text-lg font-bold text-white">
                        {acc.username.slice(0, 1).toUpperCase()}
                      </div>
                    )}
                    <div className="min-w-0">
                      <h3 className="truncate text-base font-semibold text-zinc-900 dark:text-white">
                        @{acc.username}
                      </h3>
                      <p className="truncate text-xs text-zinc-500 dark:text-zinc-400">
                        {acc.account_type || "Professional"} · ID: {acc.instagram_user_id}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2">
                        <StatusBadge status={acc.token_status} />
                        {acc.webhook_subscribed ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/12 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                            <CheckCircle2 className="h-3 w-3" /> Webhooks active
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/12 px-2 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">
                            <AlertTriangle className="h-3 w-3" /> Webhooks unsubscribed
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                  <a
                    href={`https://www.instagram.com/${encodeURIComponent(acc.username)}/`}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
                    title="Open Instagram profile"
                  >
                    <ExternalLink className="h-4 w-4" />
                  </a>
                </div>

                <dl className="mt-4 grid grid-cols-2 gap-3 rounded-xl bg-zinc-50 p-3 text-xs dark:bg-zinc-950/60">
                  <div>
                    <dt className="text-zinc-500 dark:text-zinc-400">Connected</dt>
                    <dd className="mt-0.5 font-medium text-zinc-800 dark:text-zinc-200">
                      {formatDate(acc.connected_at)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-zinc-500 dark:text-zinc-400">Token Expires</dt>
                    <dd className="mt-0.5 font-medium text-zinc-800 dark:text-zinc-200">
                      {formatDate(acc.token_expires_at)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-zinc-500 dark:text-zinc-400">Automations</dt>
                    <dd className="mt-0.5 font-medium text-zinc-800 dark:text-zinc-200">
                      {acc.automation_count}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-zinc-500 dark:text-zinc-400">Last Refresh</dt>
                    <dd className="mt-0.5 font-medium text-zinc-800 dark:text-zinc-200">
                      {formatDate(acc.token_refreshed_at || acc.connected_at)}
                    </dd>
                  </div>
                </dl>

                {acc.webhook_last_error && (
                  <p className="mt-3 rounded-lg border border-amber-500/25 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-200">
                    Webhook warning: {acc.webhook_last_error}
                  </p>
                )}
              </div>

              <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-zinc-200/70 pt-4 dark:border-zinc-800/70">
                <Link href={`/dashboard/automations/new?accountId=${encodeURIComponent(acc.id)}`}>
                  <Button size="sm" variant="primary">
                    <Workflow className="h-3.5 w-3.5" />
                    Browse Reels &amp; Automate
                  </Button>
                </Link>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={busyId === acc.id}
                  onClick={() => handleRefreshToken(acc)}
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Refresh Token
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={busyId === acc.id}
                  onClick={() => handleSubscribeWebhook(acc)}
                >
                  <Webhook className="h-3.5 w-3.5" />
                  Subscribe Webhooks
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={busyId === acc.id}
                  onClick={() => handleDisconnect(acc)}
                  className="ml-auto"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Disconnect
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export default function AccountsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <AccountsContent />
    </Suspense>
  );
}
