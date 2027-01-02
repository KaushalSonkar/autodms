export interface User {
  id: string;
  email: string;
  full_name: string;
  created_at: string;
}

export interface AuthResponse {
  user: User;
  csrf_token: string;
}

export interface IntegrationStatus {
  meta_configured: boolean;
  meta_webhook_configured: boolean;
  meta_auth_mode: "unified_login" | "instagram_login";
  meta_graph_api_version: string;
  meta_redirect_uri: string;
  meta_oauth_scopes: string[];
  polling_enabled: boolean;
  polling_interval_seconds: number;
  smtp_configured: boolean;
  environment: string;
}

export interface InstagramAccount {
  id: string;
  instagram_user_id: string;
  username: string;
  name: string | null;
  account_type: string | null;
  profile_picture_url: string | null;
  token_expires_at: string | null;
  token_refreshed_at: string | null;
  granted_scopes: string | null;
  webhook_subscribed: boolean;
  webhook_subscribed_at: string | null;
  webhook_last_error: string | null;
  connected_at: string;
  token_status: "valid" | "expiring_soon" | "expired" | "unknown";
  automation_count: number;
}

export interface ReelItem {
  id: string;
  caption: string | null;
  media_type: string | null;
  media_product_type: string | null;
  thumbnail_url: string | null;
  media_url: string | null;
  permalink: string | null;
  timestamp: string | null;
  like_count: number | null;
  comments_count: number | null;
}

export interface ReelsPageResponse {
  items: ReelItem[];
  next_cursor: string | null;
  previous_cursor: string | null;
  has_next: boolean;
  account_id: string;
  instagram_user_id: string;
  total_fetched: number;
}

export type MatchMode = "contains" | "exact";
export type AutomationStatus = "draft" | "active" | "paused";

export interface Automation {
  id: string;
  instagram_account_id: string;
  instagram_username: string;
  instagram_user_id: string;
  reel_id: string;
  reel_caption: string | null;
  reel_thumbnail_url: string | null;
  reel_permalink: string | null;
  reel_media_type: string | null;
  reel_published_at: string | null;
  automation_name: string;
  keywords: string[];
  match_mode: MatchMode;
  case_sensitive: boolean;
  dm_message: string;
  status: AutomationStatus;
  last_polled_at: string | null;
  last_poll_error: string | null;
  comments_detected: number;
  replies_sent: number;
  replies_failed: number;
  created_at: string;
  updated_at: string;
}

export interface PollSyncResult {
  automation_id: string;
  comments_fetched: number;
  comments_matched: number;
  replies_sent: number;
  replies_failed: number;
  replies_skipped: number;
  error: string | null;
}

export interface DashboardStats {
  connected_accounts: number;
  total_automations: number;
  active_automations: number;
  paused_automations: number;
  draft_automations: number;
  comments_detected: number;
  dm_replies_sent: number;
  dm_replies_failed: number;
  dm_replies_skipped: number;
  dm_replies_pending: number;
}

export interface ProcessedCommentLog {
  id: string;
  automation_id: string;
  automation_name: string;
  instagram_username: string;
  reel_id: string;
  comment_id: string;
  commenter_username: string | null;
  comment_text: string;
  comment_timestamp: string | null;
  matched_keyword: string | null;
  detection_source: "webhook" | "polling";
  reply_status: "success" | "pending" | "failed" | "skipped";
  meta_message_id: string | null;
  error_code: string | null;
  error_message: string | null;
  attempt_count: number;
  processed_at: string;
}

export interface LogsPageResponse {
  items: ProcessedCommentLog[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}
