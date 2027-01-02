"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, Moon, Shield, Sun, XCircle } from "lucide-react";
import { useAuth, useTheme, useToast } from "@/components/providers";
import { Button, Card, Input } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import type { IntegrationStatus, User } from "@/lib/types";

export default function SettingsPage() {
  const { user, setUser } = useAuth();
  const { theme, setTheme } = useTheme();
  const toast = useToast();

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [savingProfile, setSavingProfile] = useState(false);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [savingPassword, setSavingPassword] = useState(false);

  const [status, setStatus] = useState<IntegrationStatus | null>(null);

  useEffect(() => {
    setFullName(user?.full_name || "");
  }, [user]);

  useEffect(() => {
    void apiFetch<IntegrationStatus>("/api/system/status")
      .then(setStatus)
      .catch(() => {});
  }, []);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const updated = await apiFetch<User>("/api/auth/me", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName.trim() }),
      });
      setUser(updated);
      toast.success("Profile updated");
    } catch (err) {
      toast.error("Update failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingPassword(true);
    try {
      await apiFetch("/api/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      setCurrentPassword("");
      setNewPassword("");
      toast.success("Password updated", "Other active sessions were signed out.");
    } catch (err) {
      toast.error("Password update failed", err instanceof ApiError ? err.message : undefined);
    } finally {
      setSavingPassword(false);
    }
  };

  const statusPill = (ok: boolean, label: string) => (
    <div className="flex items-center justify-between rounded-xl border border-zinc-200/80 px-3.5 py-2.5 text-xs dark:border-zinc-800">
      <span className="font-medium text-zinc-700 dark:text-zinc-300">{label}</span>
      {ok ? (
        <span className="inline-flex items-center gap-1 font-medium text-emerald-600 dark:text-emerald-400">
          <CheckCircle2 className="h-3.5 w-3.5" /> Configured
        </span>
      ) : (
        <span className="inline-flex items-center gap-1 font-medium text-amber-600 dark:text-amber-400">
          <XCircle className="h-3.5 w-3.5" /> Not set
        </span>
      )}
    </div>
  );

  return (
    <div className="max-w-4xl space-y-6 animate-fade-in-up">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
          Settings
        </h1>
        <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
          Manage your profile, security credentials, appearance, and Meta integration status.
        </p>
      </div>

      {/* Profile */}
      <Card className="p-5 sm:p-6">
        <h2 className="text-base font-semibold text-zinc-900 dark:text-white">Profile</h2>
        <form onSubmit={handleSaveProfile} className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="settings-full-name"
              className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300"
            >
              Full name
            </label>
            <Input
              id="settings-full-name"
              name="full_name"
              autoComplete="name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
            />
          </div>
          <div>
            <label
              htmlFor="settings-email"
              className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300"
            >
              Email address
            </label>
            <Input
              id="settings-email"
              name="email"
              value={user?.email || ""}
              disabled
              className="cursor-not-allowed bg-zinc-100 opacity-75 dark:bg-zinc-800/60"
            />
          </div>
          <div className="sm:col-span-2">
            <Button type="submit" variant="primary" loading={savingProfile}>
              Save Profile
            </Button>
          </div>
        </form>
      </Card>

      {/* Password */}
      <Card className="p-5 sm:p-6">
        <h2 className="text-base font-semibold text-zinc-900 dark:text-white">Security &amp; Password</h2>
        <form onSubmit={handleChangePassword} className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="settings-current-password"
              className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300"
            >
              Current password
            </label>
            <Input
              id="settings-current-password"
              name="current_password"
              type="password"
              autoComplete="current-password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
            />
          </div>
          <div>
            <label
              htmlFor="settings-new-password"
              className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300"
            >
              New password (min 8 characters)
            </label>
            <Input
              id="settings-new-password"
              name="new_password"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </div>
          <div className="sm:col-span-2">
            <Button type="submit" variant="secondary" loading={savingPassword}>
              Update Password
            </Button>
          </div>
        </form>
      </Card>

      {/* Appearance */}
      <Card className="p-5 sm:p-6">
        <h2 className="text-base font-semibold text-zinc-900 dark:text-white">Appearance</h2>
        <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
          Choose between dark and light dashboard themes.
        </p>
        <div className="mt-4 flex gap-3">
          <Button
            variant={theme === "dark" ? "primary" : "secondary"}
            onClick={() => setTheme("dark")}
          >
            <Moon className="h-4 w-4" /> Dark Mode
          </Button>
          <Button
            variant={theme === "light" ? "primary" : "secondary"}
            onClick={() => setTheme("light")}
          >
            <Sun className="h-4 w-4" /> Light Mode
          </Button>
        </div>
      </Card>

      {/* Meta Integration Status (non-secret flags only) */}
      <Card className="p-5 sm:p-6">
        <div className="flex items-center gap-2">
          <Shield className="h-5 w-5 text-violet-500" />
          <h2 className="text-base font-semibold text-zinc-900 dark:text-white">
            Meta Instagram Integration Status
          </h2>
        </div>
        <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
          Non-secret runtime readiness indicators. Secrets are never exposed to the browser.
        </p>

        {status && (
          <div className="mt-4 space-y-2.5">
            {statusPill(status.meta_configured, "Meta OAuth (META_APP_ID / SECRET / REDIRECT_URI)")}
            {statusPill(status.meta_webhook_configured, "Instagram Webhook Signature & Verify Token")}
            {statusPill(status.polling_enabled, `Compliant Polling Fallback (${status.polling_interval_seconds}s interval)`)}
            {statusPill(status.smtp_configured, "SMTP Password Reset Email")}

            <div className="mt-4 rounded-xl bg-zinc-50 p-4 text-xs dark:bg-zinc-950/60">
              <p className="font-semibold text-zinc-800 dark:text-zinc-200">
                Meta App Dashboard Endpoints
              </p>
              <dl className="mt-2 space-y-1.5 font-mono text-[11px] text-zinc-600 dark:text-zinc-400">
                <div>
                  <span className="font-sans font-medium text-zinc-500">Auth Product:</span>{" "}
                  {status.meta_auth_mode === "unified_login"
                    ? "Instagram API with Unified Login (graph.facebook.com)"
                    : "Instagram API with Instagram Login (graph.instagram.com)"}
                </div>
                <div>
                  <span className="font-sans font-medium text-zinc-500">Graph API Version:</span>{" "}
                  {status.meta_graph_api_version}
                </div>
                <div>
                  <span className="font-sans font-medium text-zinc-500">OAuth Redirect URI:</span>{" "}
                  {status.meta_redirect_uri}
                </div>
                <div>
                  <span className="font-sans font-medium text-zinc-500">Webhook Callback Path:</span>{" "}
                  /api/webhooks/instagram
                </div>
              </dl>
              <p className="mt-3 text-[11px] text-zinc-500 dark:text-zinc-400">
                <strong>Platform constraint note:</strong> Meta requires HTTPS URLs for OAuth and
                Webhooks, and Advanced Access via App Review for live non-tester users. Meta&apos;s
                webhook docs also note Reel-related comment event caveats—background polling
                fallback mitigates missed events using{" "}
                <code>GET /{"{ig-media-id}"}/comments</code>.
              </p>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
