import Link from "next/link";
import { BrandLogo } from "@/components/ui";

export default function TermsPage() {
  return (
    <div className="mx-auto max-w-3xl px-6 py-12 text-zinc-700 dark:text-zinc-300">
      <Link href="/">
        <BrandLogo />
      </Link>
      <h1 className="mt-8 text-3xl font-bold text-zinc-900 dark:text-white">Terms of Service</h1>
      <p className="mt-2 text-sm text-zinc-500">Last updated: December 31, 2026</p>
      <div className="mt-6 space-y-5 text-sm leading-relaxed">
        <p>
          By using ReplyFlow, you agree to comply with Meta&apos;s Platform Terms, Instagram Community
          Guidelines, and Messaging Policies.
        </p>
        <p>
          Automated replies are delivered exclusively through Meta&apos;s official Private Replies API
          in response to comments left on your own Instagram media, within Meta&apos;s 7-day reply
          window and limited to one private reply per comment. Bulk unsolicited messaging, spam, or
          attempts to circumvent Meta rate limits are strictly prohibited.
        </p>
      </div>
    </div>
  );
}
