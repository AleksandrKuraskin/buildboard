export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface Flair {
  id: number;
  name: string;
  slug: string;
  description: string;
  min_level: number;
  badge_color: string;
  icon: string;
}

export interface UserBan {
  id: number;
  ban_type: {
    id: number;
    code: string;
    name: string;
    description: string;
  };
  reason: string;
  performed_by_agent: boolean;
  expires_at: string | null;
  is_active: boolean;
  created_at: string;
}

export interface UserPublic {
  id: number;
  username: string;
  bio: string;
  avatar_url: string;
  banner_url: string;
  xp: number;
  level: number;
  active_flair: Flair | null;
  is_banned: boolean;
  builds_count: number;
  date_joined: string;
}

export interface UserProfile {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  bio: string;
  avatar_url: string;
  banner_url: string;
  xp: number;
  level: number;
  next_level_xp: number;
  builds_count: number;
  tokens_balance: string;
  active_flair: number | null;
  active_flair_detail: Flair | null;
  is_banned: boolean;
  active_bans: UserBan[];
  date_joined: string;
}

export interface XPTransaction {
  id: number;
  amount: number;
  reason: string;
  created_at: string;
}

export interface CommissionRecord {
  id: number;
  build: number | null;
  reflink: number | null;
  click: number | null;
  gross_amount_pln: string;
  creator_share_rate: string;
  amount_pln: string;
  platform_amount_pln: string;
  tokens_awarded: string;
  status: string;
  created_at: string;
}

export type PartCategory =
  | 'cpu'
  | 'gpu'
  | 'motherboard'
  | 'ram'
  | 'storage'
  | 'psu'
  | 'case'
  | 'cooling'
  | 'other';

export interface Retailer {
  id: number;
  name: string;
  slug: string;
  base_url: string;
  is_active: boolean;
}

export interface Reflink {
  id: number;
  referral_url: string;
  provider: string;
  is_valid: boolean;
  last_verified_at: string | null;
  expires_at: string | null;
  click_count: number;
}

export interface PartOffer {
  id: number;
  retailer: Retailer;
  price_pln: string;
  currency: string;
  in_stock: boolean;
  product_url: string;
  last_fetched_at: string;
  reflink: Reflink | null;
}

export interface PartReview {
  id: number;
  part: number;
  author: number;
  author_username: string;
  rating: number;
  pros: string;
  cons: string;
  comment: string;
  created_at: string;
}

export interface PartListItem {
  id: number;
  name: string;
  slug: string;
  category: PartCategory;
  manufacturer: string;
  model_number: string;
  tdp_watts: number | null;
  benchmark_score: number | null;
  image_url: string;
  release_year: number | null;
  lowest_price_pln: string | null;
  avg_rating: number | null;
  reviews_count: number;
}

export interface PartDetail extends PartListItem {
  specs: Record<string, unknown>;
  ai_summary: string;
  offers: PartOffer[];
  reviews: PartReview[];
  created_at: string;
  updated_at: string;
  [key: string]: unknown;
}

export type BuildUseCase = 'gaming' | 'workstation' | 'office' | 'streaming' | 'budget' | 'custom';

export interface BuildImage {
  id?: number;
  image_url: string;
  caption: string;
  order: number;
  is_thumbnail?: boolean;
}

export interface BuildPart {
  id?: number;
  category?: PartCategory;
  part: number | null;
  custom_part_name?: string;
  is_custom?: boolean;
  part_detail?: PartListItem | null;
  preferred_offer?: number | null;
  offer_detail?: PartOffer | null;
  quantity: number;
  custom_price_pln?: string | null;
}

export interface BuildComment {
  id: number;
  build: number;
  author: number;
  author_username: string;
  content: string;
  is_flagged: boolean;
  created_at: string;
  updated_at: string;
}

export interface BuildRating {
  id: number;
  build: number;
  user: number;
  username: string;
  score: number;
  created_at: string;
}

export interface BuildListItem {
  id: number;
  title: string;
  slug: string;
  author: number;
  author_username: string;
  use_case: BuildUseCase;
  total_price_pln: string;
  is_published: boolean;
  views_count: number;
  avg_rating: number | null;
  ratings_count: number;
  comments_count: number;
  cover_image: string | null;
  created_at: string;
}

export interface BuildDetail extends BuildListItem {
  description: string;
  is_flagged: boolean;
  build_parts: BuildPart[];
  images: BuildImage[];
  updated_at: string;
  [key: string]: unknown;
}

export interface ForumCategory {
  id: number;
  name: string;
  slug: string;
  description: string;
  order: number;
  threads_count: number;
}

export interface ForumPost {
  id: number;
  thread: number;
  author: number;
  author_username: string;
  parent: number | null;
  content: string;
  is_flagged: boolean;
  created_at: string;
  updated_at: string;
}

export interface ThreadListItem {
  id: number;
  category: number;
  category_name: string;
  author: number;
  author_username: string;
  title: string;
  slug: string;
  is_pinned: boolean;
  is_locked: boolean;
  views_count: number;
  posts_count: number;
  created_at: string;
}

export interface ThreadDetail extends ThreadListItem {
  content: string;
  is_flagged: boolean;
  posts: ForumPost[];
  updated_at: string;
}

export interface CalculatorThinkingStep {
  type: 'thought' | 'tool_call' | 'tool_result' | string;
  step?: number;
  content?: string;
  tool?: string;
  args?: Record<string, unknown>;
  result_count?: number;
}

export interface CalculatorProposedPart {
  category?: string;
  part_id?: number;
  part_name?: string;
  part_slug?: string;
  name?: string;
  slug?: string;
  title?: string;
  product_name?: string;
  model?: string;
  manufacturer?: string;
  price_pln?: string | number;
  price?: string | number;
  benchmark_score?: number | null;
  retailer?: string;
  retailer_name?: string;
  product_url?: string;
  reason?: string;
  part?: number | { id?: number; name?: string; slug?: string; manufacturer?: string } | null;
  part_detail?: { id?: number; name?: string; slug?: string; manufacturer?: string } | null;
  [key: string]: unknown;
}

export interface CalculatorProposal {
  id: number;
  budget_pln: string;
  use_case: string;
  priority_preferences: Record<string, unknown>;
  proposed_parts: CalculatorProposedPart[];
  total_price_pln: string;
  estimated_benchmark_score: number;
  rationale: string;
  thinking_process?: string;
  thinking_steps?: CalculatorThinkingStep[];
  thought_process?: string;
  thoughts?: string;
  created_at: string;
  [key: string]: unknown;
}

export type CalculatorStreamEvent =
  | { kind: 'thought_delta'; step: number; delta: string }
  | { kind: 'thought'; step: number; content: string }
  | { kind: 'tool_call'; step: number; tool: string; args?: Record<string, unknown> }
  | { kind: 'tool_result'; step: number; tool: string; resultCount?: number }
  | { kind: 'proposal'; proposal: CalculatorProposal }
  | { kind: 'done' };

export interface NotificationItem {
  id: number;
  notification_type: string;
  title: string;
  message: string;
  link: string;
  is_read: boolean;
  created_at: string;
}

export interface NotificationPreference {
  on_new_post: boolean;
  on_new_comment: boolean;
  on_new_rating: boolean;
  on_moderation_action: boolean;
  on_level_up: boolean;
  email_enabled: boolean;
}
