import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Instagram,
  Lock,
  MessageSquareText,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Webhook,
  Zap,
} from "lucide-react";
import { BrandLogo } from "@/components/ui";

const features = [
  {
    icon: Instagram,
    title: "Official Meta Instagram OAuth",
    desc: "Connect Creator or Business accounts directly via Meta's Instagram Login. No manual API tokens or Facebook Page hacks.",
  },
  {
    icon: Webhook,
    title: "Webhooks + Polling Fallback",
    desc: "Verified X-Hub-Signature-256 webhook ingestion paired with compliant Graph API comment polling for maximum Reel coverage.",
  },
  {
    icon: MessageSquareText,
    title: "Private Replies API Engine",
    desc: "Sends replies strictly via POST /{ig-user-id}/messages with comment_id, honoring Meta's 7-day window and 1-reply-per-comment rules.",
  },
  {
    icon: Lock,
    title: "Encrypted Multi-Tenant Security",
    desc: "Fernet-encrypted tokens at rest, Argon2id passwords, HttpOnly cookie sessions, CSRF protection, and strict per-user data isolation.",
  },
  {
    icon: RefreshCw,
    title: "Real Reel Picker & Pagination",
    desc: "Browse your live authenticated Reels with thumbnails, captions, IDs, search, cursor pagination, and instant preview.",
  },
  {
    icon: ShieldCheck,
    title: "Full Delivery Audit Logs",
    desc: "Track every detected comment, matched keyword, Meta message ID, delivery status badge, and exact API error details.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      {/* Header */}
      <header className="glass-surface sticky top-0 z-30 border-b border-zinc-200/70 dark:border-zinc-800/70">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <Link href="/">
            <BrandLogo />
          </Link>
          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="rounded-xl px-4 py-2 text-sm font-medium text-zinc-700 transition hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="brand-gradient inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:opacity-95"
            >
              Get started
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden px-6 pb-20 pt-20 sm:pt-28">
        <div className="pointer-events-none absolute inset-x-0 -top-24 -z-10 flex justify-center">
          <div className="h-[420px] w-[820px] rounded-full bg-gradient-to-tr from-violet-600/20 via-pink-500/15 to-orange-400/15 blur-3xl" />
        </div>
        <div className="mx-auto max-w-4xl text-center">
          <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-violet-500/25 bg-violet-500/10 px-3.5 py-1.5 text-xs font-medium text-violet-700 dark:text-violet-300">
            <Sparkles className="h-3.5 w-3.5" />
            Built on the official Meta Instagram API &amp; Private Replies
          </div>
          <h1 className="text-4xl font-bold tracking-tight text-zinc-950 sm:text-6xl dark:text-white">
            Turn Instagram Reel comments into{" "}
            <span className="brand-gradient-text">automated private DMs</span>
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-base leading-relaxed text-zinc-600 sm:text-lg dark:text-zinc-400">
            Connect your Creator or Business account with official Meta OAuth, pick a specific
            Reel, set trigger keywords like <code className="rounded bg-zinc-200/70 px-1.5 py-0.5 text-xs dark:bg-zinc-800">NOTES</code> or{" "}
            <code className="rounded bg-zinc-200/70 px-1.5 py-0.5 text-xs dark:bg-zinc-800">LINK</code>, and deliver instant compliant private replies—with zero fake data or brittle scrapers.
          </p>
          <div className="mt-9 flex flex-col items-center justify-center gap-3 sm:flex-row">
            <Link
              href="/register"
              className="brand-gradient inline-flex w-full items-center justify-center gap-2 rounded-xl px-6 py-3 text-sm font-semibold text-white shadow-md transition hover:opacity-95 sm:w-auto"
            >
              <Zap className="h-4 w-4" />
              Create your workspace
            </Link>
            <Link
              href="/login"
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-zinc-300 bg-white px-6 py-3 text-sm font-semibold text-zinc-800 transition hover:bg-zinc-50 sm:w-auto dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800"
            >
              Open dashboard
            </Link>
          </div>

          <div className="mt-8 flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-xs text-zinc-500 dark:text-zinc-400">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
              No Facebook Page required (Instagram Login)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
              Encrypted OAuth token storage
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
              Meta 7-day &amp; 1-reply policy compliant
            </span>
          </div>
        </div>
      </section>

      {/* Feature Grid */}
      <section className="mx-auto max-w-6xl px-6 pb-24">
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {features.map((f) => {
            const Icon = f.icon;
            return (
              <div
                key={f.title}
                className="rounded-2xl border border-zinc-200/80 bg-white p-6 shadow-xs transition hover:border-violet-500/40 dark:border-zinc-800/80 dark:bg-zinc-900/60"
              >
                <div className="mb-4 inline-flex h-10 w-10 items-center justify-center rounded-xl bg-violet-500/10 text-violet-600 dark:text-violet-400">
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="text-base font-semibold text-zinc-900 dark:text-white">{f.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
                  {f.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-zinc-200/70 px-6 py-8 dark:border-zinc-800/70">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 text-xs text-zinc-500 sm:flex-row dark:text-zinc-400">
          <p>© {new Date().getFullYear()} ReplyFlow. Independent SaaS platform using Meta&apos;s official Instagram API.</p>
          <div className="flex items-center gap-5">
            <Link href="/privacy" className="hover:text-zinc-900 dark:hover:text-white">
              Privacy Policy
            </Link>
            <Link href="/terms" className="hover:text-zinc-900 dark:hover:text-white">
              Terms of Service
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
