import Link from "next/link";
import { BrandLogo } from "@/components/ui";

export default function PrivacyPage() {
  return (
    <div className="mx-auto max-w-3xl px-6 py-12 text-zinc-700 dark:text-zinc-300">
      <Link href="/">
        <BrandLogo />
      </Link>
      <h1 className="mt-8 text-3xl font-bold text-zinc-900 dark:text-white">Privacy Policy</h1>
      <p className="mt-2 text-sm text-zinc-500">Last updated: December 31, 2026</p>
      <div className="mt-6 space-y-5 text-sm leading-relaxed">
        <p>
          ReplyFlow connects to Instagram Business and Creator accounts exclusively via Meta&apos;s
          official Instagram API with Instagram Login. We request only the minimum required scopes:
          <code>instagram_business_basic</code>, <code>instagram_business_manage_comments</code>, and{" "}
          <code>instagram_business_manage_messages</code>.
        </p>
        <p>
          <strong>Data we store:</strong> Your account email, hashed password (Argon2id), connected
          Instagram professional account metadata (user ID, username, profile picture URL),
          Fernet-encrypted OAuth access token, configured automations, and comment-to-DM delivery logs
          necessary for deduplication and auditing.
        </p>
        <p>
          <strong>Token security &amp; deletion:</strong> OAuth access tokens are encrypted at rest
          and are never exposed in client-side code or browser responses. Disconnecting an Instagram
          account immediately deletes its stored access token, automations, and associated delivery
          logs from our database.
        </p>
      </div>
    </div>
  );
}
