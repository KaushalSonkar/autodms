"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  Check,
  ChevronRight,
  ExternalLink,
  Film,
  Instagram,
  Plus,
  RefreshCw,
  Save,
  Search,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { useToast } from "@/components/providers";
import { Button, Card, EmptyState, Input, Skeleton, Textarea } from "@/components/ui";
import { ApiError, apiFetch, formatDate } from "@/lib/api";
import type {
  Automation,
  InstagramAccount,
  MatchMode,
  ReelItem,
  ReelsPageResponse,
} from "@/lib/types";

const QUICK_KEYWORDS = ["NOTES", "PDF", "LINK", "COURSE", "JOIN"];
const QUICK_EMOJIS = ["❤️", "🙌", "🔥", "✨", "👇", "📩", "🚀", "😊"];

function NewAutomationContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const toast = useToast();

  const [accounts, setAccounts] = useState<InstagramAccount[]>([]);
  const [loadingAccounts, setLoadingAccounts] = useState(true);

  // Builder fields
  const [automationName, setAutomationName] = useState("");
  const [selectedAccountId, setSelectedAccountId] = useState("");
  const [selectedReel, setSelectedReel] = useState<ReelItem | null>(null);
  const [keywordInput, setKeywordInput] = useState("");
  const [keywords, setKeywords] = useState<string[]>([]);
  const [matchMode, setMatchMode] = useState<MatchMode>("contains");
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [dmMessage, setDmMessage] = useState(
    "Hey! ❤️\n\nThanks for commenting!\n\nHere is your requested resource:\n\nhttps://example.com"
  );

  // Reels fetcher state (strictly real Meta API data)
  const [reels, setReels] = useState<ReelItem[]>([]);
  const [loadingReels, setLoadingReels] = useState(false);
  const [reelsError, setReelsError] = useState<string | null>(null);
  const [reelSearch, setReelSearch] = useState("");
  const [includeAllMedia, setIncludeAllMedia] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasNext, setHasNext] = useState(false);
  const [cursorHistory, setCursorHistory] = useState<(string | null)[]>([null]);
  const [currentCursorIdx, setCurrentCursorIdx] = useState(0);

  const [submitting, setSubmitting] = useState<"draft" | "active" | null>(null);

  useEffect(() => {
    let active = true;
    async function loadAccounts() {
      try {
        const list = await apiFetch<InstagramAccount[]>("/api/instagram/accounts");
        if (!active) return;
        setAccounts(list);
        const paramId = searchParams.get("accountId");
        const initialId =
          paramId && list.some((a) => a.id === paramId) ? paramId : list[0]?.id || "";
        setSelectedAccountId(initialId);
      } catch (err) {
        if (!active) return;
        toast.error("Could not load accounts", err instanceof ApiError ? err.message : undefined);
      } finally {
        if (active) setLoadingAccounts(false);
      }
    }
    void loadAccounts();
    return () => {
      active = false;
    };
  }, [searchParams, toast]);

  const fetchReels = useCallback(
    async (accountId: string, cursor: string | null = null, searchQuery = "", allMedia = false) => {
      if (!accountId) return;
      setLoadingReels(true);
      setReelsError(null);
      try {
        const qs = new URLSearchParams({ limit: "12" });
        if (cursor) qs.set("after", cursor);
        if (searchQuery.trim()) qs.set("search", searchQuery.trim());
        if (allMedia) qs.set("include_all_media", "true");
        const res = await apiFetch<ReelsPageResponse>(
          `/api/instagram/accounts/${accountId}/reels?${qs.toString()}`
        );
        setReels(res.items);
        setNextCursor(res.next_cursor);
        setHasNext(res.has_next);
      } catch (err) {
        setReels([]);
        setNextCursor(null);
        setHasNext(false);
        setReelsError(
          err instanceof ApiError
            ? err.message
            : "Could not fetch Reels from Meta Instagram Graph API."
        );
      } finally {
        setLoadingReels(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!selectedAccountId) return;
    setCursorHistory([null]);
    setCurrentCursorIdx(0);
    setSelectedReel(null);
    void fetchReels(selectedAccountId, null, reelSearch, includeAllMedia);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedAccountId, includeAllMedia]);

  const handleSearchReels = (e: React.FormEvent) => {
    e.preventDefault();
    setCursorHistory([null]);
    setCurrentCursorIdx(0);
    void fetchReels(selectedAccountId, null, reelSearch, includeAllMedia);
  };

  const handleNextPage = () => {
    if (!nextCursor) return;
    const nextIdx = currentCursorIdx + 1;
    setCursorHistory((prev) => [...prev.slice(0, nextIdx), nextCursor]);
    setCurrentCursorIdx(nextIdx);
    void fetchReels(selectedAccountId, nextCursor, reelSearch, includeAllMedia);
  };

  const handlePrevPage = () => {
    if (currentCursorIdx === 0) return;
    const prevIdx = currentCursorIdx - 1;
    const cursor = cursorHistory[prevIdx] || null;
    setCurrentCursorIdx(prevIdx);
    void fetchReels(selectedAccountId, cursor, reelSearch, includeAllMedia);
  };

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

  const removeKeyword = (kw: string) => {
    setKeywords((prev) => prev.filter((item) => item !== kw));
  };

  const handleSubmit = async (targetStatus: "draft" | "active") => {
    if (!automationName.trim()) {
      toast.error("Automation name required", "Enter a descriptive name for this automation.");
      return;
    }
    if (!selectedAccountId) {
      toast.error("Select an Instagram account");
      return;
    }
    if (!selectedReel) {
      toast.error("Select a Reel", "Choose the specific Instagram Reel to monitor for comments.");
      return;
    }
    if (keywords.length === 0) {
      toast.error("Add trigger keywords", "Add at least one keyword such as NOTES, PDF, or LINK.");
      return;
    }
    if (!dmMessage.trim()) {
      toast.error("DM message required", "Write the private reply message to send.");
      return;
    }

    setSubmitting(targetStatus);
    try {
      const created = await apiFetch<Automation>("/api/automations", {
        method: "POST",
        body: JSON.stringify({
          instagram_account_id: selectedAccountId,
          reel_id: selectedReel.id,
          reel_caption: selectedReel.caption,
          reel_thumbnail_url: selectedReel.thumbnail_url,
          reel_permalink: selectedReel.permalink,
          reel_media_type: selectedReel.media_product_type || selectedReel.media_type,
          reel_published_at: selectedReel.timestamp,
          automation_name: automationName.trim(),
          keywords,
          match_mode: matchMode,
          case_sensitive: caseSensitive,
          dm_message: dmMessage.trim(),
          status: targetStatus,
        }),
      });
      toast.success(
        targetStatus === "active" ? "Automation started!" : "Saved as draft",
        `"${created.automation_name}" is ${targetStatus === "active" ? "now active" : "ready to launch"}.`
      );
      router.push("/dashboard/automations");
    } catch (err) {
      toast.error(
        "Could not save automation",
        err instanceof ApiError ? err.message : "Unexpected error."
      );
    } finally {
      setSubmitting(null);
    }
  };

  const selectedAccount = accounts.find((a) => a.id === selectedAccountId);

  if (loadingAccounts) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (accounts.length === 0) {
    return (
      <div className="space-y-6 animate-fade-in-up">
        <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
          Create Automation
        </h1>
        <EmptyState
          icon={Instagram}
          title="Connect an Instagram account first"
          description="You need at least one connected Instagram Creator or Business account to fetch real Reels and create Comment-to-DM automations."
          action={
            <Link href="/dashboard/accounts">
              <Button variant="gradient">
                <Instagram className="h-4 w-4" />
                Go to Instagram Accounts
              </Button>
            </Link>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link
            href="/dashboard/automations"
            className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Automations
          </Link>
          <h1 className="text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">
            Create Comment-to-DM Automation
          </h1>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Configure your trigger Reel, keywords, and private reply message.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <Button
            variant="secondary"
            loading={submitting === "draft"}
            disabled={submitting !== null}
            onClick={() => handleSubmit("draft")}
          >
            <Save className="h-4 w-4" />
            Save Draft
          </Button>
          <Button
            variant="gradient"
            loading={submitting === "active"}
            disabled={submitting !== null}
            onClick={() => handleSubmit("active")}
          >
            <Send className="h-4 w-4" />
            Start Automation
          </Button>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-12">
        {/* Main builder column */}
        <div className="space-y-6 xl:col-span-8">
          {/* A & B: Name & Account */}
          <Card className="p-5 sm:p-6">
            <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
              1. Basic Details
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                  Automation Name
                </label>
                <Input
                  value={automationName}
                  onChange={(e) => setAutomationName(e.target.value)}
                  placeholder="e.g. Free Python Notes Funnel"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                  Instagram Account
                </label>
                <select
                  value={selectedAccountId}
                  onChange={(e) => setSelectedAccountId(e.target.value)}
                  className="w-full rounded-xl border border-zinc-200 bg-white px-3.5 py-2.5 text-sm text-zinc-900 outline-none focus:border-violet-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
                >
                  {accounts.map((acc) => (
                    <option key={acc.id} value={acc.id}>
                      @{acc.username} ({acc.account_type || "Professional"})
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </Card>

          {/* C: Select Specific Reel */}
          <Card className="p-5 sm:p-6">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
                  2. Select Specific Reel
                </h2>
                <p className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">
                  Live media fetched directly from Meta Graph API for @{selectedAccount?.username}.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-zinc-600 dark:text-zinc-400">
                  <input
                    type="checkbox"
                    checked={includeAllMedia}
                    onChange={(e) => setIncludeAllMedia(e.target.checked)}
                    className="rounded border-zinc-300 text-violet-600 focus:ring-violet-500"
                  />
                  Include posts
                </label>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={loadingReels}
                  onClick={() =>
                    fetchReels(
                      selectedAccountId,
                      cursorHistory[currentCursorIdx] || null,
                      reelSearch,
                      includeAllMedia
                    )
                  }
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Refresh Reels
                </Button>
              </div>
            </div>

            <form onSubmit={handleSearchReels} className="mb-4 flex gap-2">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                <Input
                  placeholder="Search caption or Reel ID on current page..."
                  value={reelSearch}
                  onChange={(e) => setReelSearch(e.target.value)}
                  className="pl-9"
                />
              </div>
              <Button type="submit" variant="secondary">
                Search
              </Button>
            </form>

            {loadingReels ? (
              <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
                {Array.from({ length: 6 }).map((_, i) => (
                  <Skeleton key={i} className="h-52" />
                ))}
              </div>
            ) : reelsError ? (
              <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-700 dark:text-rose-300">
                <p className="font-semibold">Unable to fetch Reels from Meta API</p>
                <p className="mt-1 text-xs">{reelsError}</p>
              </div>
            ) : reels.length === 0 ? (
              <EmptyState
                icon={Film}
                title="No Reels found"
                description="No matching Reels were returned by Meta's API for this account. Publish a Reel or enable 'Include posts'."
              />
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
                  {reels.map((reel) => {
                    const isSelected = selectedReel?.id === reel.id;
                    return (
                      <div
                        key={reel.id}
                        role="checkbox"
                        aria-checked={isSelected}
                        tabIndex={0}
                        onClick={() => setSelectedReel(reel)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setSelectedReel(reel);
                          }
                        }}
                        className={`group relative cursor-pointer overflow-hidden rounded-xl border transition ${
                          isSelected
                            ? "border-violet-500 ring-2 ring-violet-500/30"
                            : "border-zinc-200 hover:border-violet-400/60 dark:border-zinc-800 dark:hover:border-violet-500/60"
                        }`}
                      >
                        <div className="relative aspect-[9/12] w-full bg-zinc-100 dark:bg-zinc-900">
                          {reel.thumbnail_url ? (
                            <img
                              src={reel.thumbnail_url}
                              alt={reel.caption || reel.id}
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <div className="flex h-full w-full items-center justify-center text-zinc-400">
                              <Film className="h-8 w-8" />
                            </div>
                          )}
                          <div className="absolute left-2 top-2 rounded-md bg-black/70 px-1.5 py-0.5 text-[10px] font-medium uppercase text-white">
                            {reel.media_product_type || reel.media_type || "MEDIA"}
                          </div>
                          <div
                            className={`absolute right-2 top-2 flex h-6 w-6 items-center justify-center rounded-full border transition ${
                              isSelected
                                ? "border-violet-500 bg-violet-600 text-white"
                                : "border-white/70 bg-black/40 text-transparent"
                            }`}
                          >
                            <Check className="h-3.5 w-3.5" />
                          </div>
                        </div>
                        <div className="p-2.5">
                          <p className="line-clamp-2 text-xs font-medium text-zinc-800 dark:text-zinc-200">
                            {reel.caption || "No caption"}
                          </p>
                          <p className="mt-1 truncate font-mono text-[10px] text-zinc-500">
                            ID: {reel.id}
                          </p>
                          <p className="text-[10px] text-zinc-500">{formatDate(reel.timestamp)}</p>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Cursor pagination */}
                <div className="mt-4 flex items-center justify-between border-t border-zinc-200/70 pt-3 text-xs dark:border-zinc-800/70">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={currentCursorIdx === 0}
                    onClick={handlePrevPage}
                  >
                    Previous
                  </Button>
                  <span className="text-zinc-500">Page {currentCursorIdx + 1}</span>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={!hasNext}
                    onClick={handleNextPage}
                  >
                    Next <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </>
            )}
          </Card>

          {/* D: Trigger Keywords */}
          <Card className="p-5 sm:p-6">
            <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
              3. Comment Trigger Keywords
            </h2>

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
                placeholder="Type keyword (e.g. NOTES, PDF, LINK) and press Enter"
              />
              <Button
                type="button"
                variant="secondary"
                onClick={() => addKeyword(keywordInput)}
              >
                <Plus className="h-4 w-4" />
                Add
              </Button>
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[11px] text-zinc-500">Quick add:</span>
              {QUICK_KEYWORDS.map((kw) => (
                <button
                  key={kw}
                  type="button"
                  onClick={() => addKeyword(kw)}
                  className="cursor-pointer rounded-md border border-zinc-200 px-2 py-0.5 text-[11px] font-medium text-zinc-600 transition hover:border-violet-400 hover:text-violet-600 dark:border-zinc-700 dark:text-zinc-400 dark:hover:text-violet-300"
                >
                  + {kw}
                </button>
              ))}
            </div>

            {keywords.length > 0 && (
              <div className="mt-4 flex flex-wrap gap-2">
                {keywords.map((kw) => (
                  <span
                    key={kw}
                    className="inline-flex items-center gap-1.5 rounded-full bg-violet-500/12 px-3 py-1 text-xs font-medium text-violet-700 dark:text-violet-300"
                  >
                    {kw}
                    <button
                      type="button"
                      onClick={() => removeKeyword(kw)}
                      aria-label={`Remove ${kw}`}
                      className="cursor-pointer rounded-full hover:bg-violet-500/20"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </span>
                ))}
              </div>
            )}

            <div className="mt-5 grid gap-4 border-t border-zinc-200/70 pt-4 sm:grid-cols-2 dark:border-zinc-800/70">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                  Match mode
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {(
                    [
                      { id: "contains", label: "Contains word" },
                      { id: "exact", label: "Exact match" },
                    ] as const
                  ).map((mode) => (
                    <button
                      key={mode.id}
                      type="button"
                      onClick={() => setMatchMode(mode.id)}
                      className={`cursor-pointer rounded-xl border px-3 py-2 text-xs font-medium transition ${
                        matchMode === mode.id
                          ? "border-violet-500 bg-violet-500/10 text-violet-700 dark:text-violet-300"
                          : "border-zinc-200 text-zinc-600 hover:bg-zinc-50 dark:border-zinc-700 dark:text-zinc-400 dark:hover:bg-zinc-800"
                      }`}
                    >
                      {mode.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex items-end">
                <label className="flex w-full cursor-pointer items-center justify-between rounded-xl border border-zinc-200 px-3.5 py-2.5 text-xs dark:border-zinc-700">
                  <span className="font-medium text-zinc-700 dark:text-zinc-300">
                    Case-sensitive matching
                  </span>
                  <input
                    type="checkbox"
                    checked={caseSensitive}
                    onChange={(e) => setCaseSensitive(e.target.checked)}
                    className="h-4 w-4 rounded border-zinc-300 text-violet-600 focus:ring-violet-500"
                  />
                </label>
              </div>
            </div>
          </Card>

          {/* E: DM Message Editor */}
          <Card className="p-5 sm:p-6">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
                4. Private DM Message
              </h2>
              <span
                className={`text-xs font-medium ${
                  dmMessage.length > 1000 ? "text-rose-500" : "text-zinc-500 dark:text-zinc-400"
                }`}
              >
                {dmMessage.length} / 1000
              </span>
            </div>
            <Textarea
              rows={6}
              maxLength={1000}
              value={dmMessage}
              onChange={(e) => setDmMessage(e.target.value)}
              placeholder="Write your private reply message with links and emojis..."
            />
            <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[11px] text-zinc-500">Insert emoji:</span>
              {QUICK_EMOJIS.map((emoji) => (
                <button
                  key={emoji}
                  type="button"
                  onClick={() => setDmMessage((prev) => `${prev}${emoji}`)}
                  className="cursor-pointer rounded-lg border border-zinc-200 px-2 py-1 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
                >
                  {emoji}
                </button>
              ))}
            </div>
            <p className="mt-3 text-[11px] text-zinc-500 dark:text-zinc-400">
              Sent via Meta&apos;s official Private Replies API (<code>POST /{"{ig-user-id}"}/messages</code> with{" "}
              <code>comment_id</code>). Strictly limited to 1 private reply per comment within 7 days.
            </p>
          </Card>
        </div>

        {/* Sticky Preview Column */}
        <div className="space-y-6 xl:col-span-4">
          <div className="sticky top-6 space-y-5">
            {/* Selected Reel preview */}
            <Card className="p-5">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
                Selected Reel Preview
              </h3>
              {selectedReel ? (
                <div className="flex gap-3">
                  {selectedReel.thumbnail_url ? (
                    <img
                      src={selectedReel.thumbnail_url}
                      alt={selectedReel.id}
                      className="h-24 w-20 shrink-0 rounded-xl object-cover"
                    />
                  ) : (
                    <div className="flex h-24 w-20 shrink-0 items-center justify-center rounded-xl bg-zinc-200 dark:bg-zinc-800">
                      <Film className="h-6 w-6 text-zinc-500" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-3 text-xs font-medium text-zinc-800 dark:text-zinc-200">
                      {selectedReel.caption || "No caption"}
                    </p>
                    <p className="mt-1.5 truncate font-mono text-[10px] text-zinc-500">
                      {selectedReel.id}
                    </p>
                    {selectedReel.permalink && (
                      <a
                        href={selectedReel.permalink}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-violet-600 hover:underline dark:text-violet-400"
                      >
                        View on Instagram <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                </div>
              ) : (
                <p className="text-xs text-zinc-500 dark:text-zinc-400">
                  No Reel selected yet. Click a Reel card from Step 2 to preview it here.
                </p>
              )}
            </Card>

            {/* DM Message Live Preview */}
            <Card className="overflow-hidden">
              <div className="flex items-center gap-2 border-b border-zinc-200/80 bg-zinc-50/70 px-4 py-3 dark:border-zinc-800/80 dark:bg-zinc-950/60">
                <Sparkles className="h-4 w-4 text-violet-500" />
                <span className="text-xs font-semibold text-zinc-800 dark:text-zinc-200">
                  Instagram DM Preview
                </span>
              </div>
              <div className="space-y-4 p-4">
                <div className="flex items-center gap-2.5">
                  {selectedAccount?.profile_picture_url ? (
                    <img
                      src={selectedAccount.profile_picture_url}
                      alt={selectedAccount.username}
                      className="h-8 w-8 rounded-full object-cover"
                    />
                  ) : (
                    <div className="brand-gradient flex h-8 w-8 items-center justify-center rounded-full text-xs font-bold text-white">
                      {(selectedAccount?.username || "IG").slice(0, 1).toUpperCase()}
                    </div>
                  )}
                  <div>
                    <p className="text-xs font-semibold text-zinc-900 dark:text-white">
                      @{selectedAccount?.username || "account"}
                    </p>
                    <p className="text-[10px] text-zinc-500">Private Reply</p>
                  </div>
                </div>

                {/* Comment trigger bubble */}
                <div className="rounded-xl border border-zinc-200/80 bg-zinc-50 px-3 py-2 text-[11px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-950/50 dark:text-zinc-400">
                  Commented: &ldquo;{keywords[0] || "NOTES"}&rdquo;
                </div>

                {/* Outgoing DM bubble */}
                <div className="ml-4 rounded-2xl rounded-br-sm bg-gradient-to-br from-violet-600 to-fuchsia-600 px-4 py-3 text-xs leading-relaxed text-white shadow-sm whitespace-pre-wrap break-words">
                  {dmMessage || "Your private DM message preview will appear here."}
                </div>
              </div>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function NewAutomationPage() {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <NewAutomationContent />
    </Suspense>
  );
}
