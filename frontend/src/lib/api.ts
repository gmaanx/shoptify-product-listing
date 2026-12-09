export interface UserProfile {
  id: number;
  email: string;
  full_name: string;
  role_name: "admin" | "reviewer" | "employee" | string;
  permissions: {
    can_manage_settings: boolean;
    can_approve_products: boolean;
    can_submit_shopify: boolean;
    can_resolve_duplicates: boolean;
    can_edit_products: boolean;
  };
  is_demo_seeded: boolean;
}

export interface ProcessedImageInfo {
  id: number;
  url: string;
  download_url: string;
  mask_url: string | null;
  width: number;
  height: number;
  file_size_bytes: number;
  padding_ratio: number;
  segmentation_backend: string;
  foreground_coverage: number;
  confidence_score: number;
  needs_review: boolean;
  is_manual_override: boolean;
  quality_warnings: string[];
  bounding_box: { x?: number; y?: number; width?: number; height?: number };
  processing_ms: number;
}

export interface ProductImage {
  id: number;
  original_filename: string;
  original_url: string;
  thumbnail_url: string;
  mime_type: string;
  file_size_bytes: number;
  width: number;
  height: number;
  exif_orientation: number;
  sha256_hash: string;
  phash: string;
  sort_order: number;
  is_primary: boolean;
  processed: ProcessedImageInfo | null;
}

export interface IdentificationCandidate {
  id: number;
  rank: number;
  stage_source: string;
  product_name: string;
  brand: string | null;
  manufacturer: string | null;
  product_line: string | null;
  model_number: string | null;
  barcode: string | null;
  character_name: string | null;
  franchise: string | null;
  edition: string | null;
  variant_details: string | null;
  color: string | null;
  scale: string | null;
  packaging_type: string | null;
  visible_condition: string | null;
  release_year: string | null;
  confidence_score: number;
  is_heuristic_confidence: boolean;
  is_demo_fixture: boolean;
  supporting_evidence: string[];
  source_references: { name: string; url: string }[];
  conflicting_info: string[];
  missing_info: string[];
  is_selected: boolean;
  confirmed_by_employee: boolean;
}

export interface EvidenceItem {
  id: number;
  fact_key: string;
  fact_value: string;
  provenance_type: string;
  source_name: string;
  source_url: string | null;
  needs_confirmation: boolean;
}

export interface GeneratedContent {
  id: number;
  provider_used: string;
  is_demo_fixture: boolean;
  prompt_version_id: number | null;
  title: string;
  short_description: string;
  full_description_html: string;
  key_features: string[];
  product_type: string;
  vendor: string;
  category: string;
  tags: string[];
  seo_title: string;
  seo_description: string;
  url_handle: string;
  image_alt_text: string;
  metafields: Record<string, string>;
  employee_edited_fields: string[];
  field_confirmations_needed: { field: string; reason: string }[];
  validation_warnings: string[];
  revision_count: number;
  revision_history: Record<string, unknown>[];
}

export interface DuplicateMatch {
  id: number;
  matched_product_id: number | null;
  external_shopify_id: string | null;
  source_type: string;
  matched_title: string;
  matched_sku: string | null;
  matched_barcode: string | null;
  classification: "exact_duplicate" | "potential_duplicate" | "similar_variant" | "no_duplicate";
  similarity_score: number;
  reasons: string[];
  signals: Record<string, unknown>;
  resolution_status: string;
  resolution_note: string | null;
}

export interface ReadinessCheck {
  key: string;
  label: string;
  passed: boolean;
  blocking: boolean;
}

export interface ProductDetail {
  id: number;
  sku: string;
  normalized_sku: string;
  barcode: string | null;
  price: number;
  compare_at_price: number | null;
  inventory_quantity: number;
  brand: string | null;
  condition: string;
  employee_notes: string | null;
  status: string;
  is_approved: boolean;
  approved_at: string | null;
  duplicate_status: string;
  is_demo_seeded: boolean;
  created_at: string | null;
  updated_at: string | null;
  images: ProductImage[];
  candidates: IdentificationCandidate[];
  evidence: EvidenceItem[];
  generated_content: GeneratedContent | null;
  duplicate_matches: DuplicateMatch[];
  readiness: {
    can_approve: boolean;
    can_submit: boolean;
    checks: ReadinessCheck[];
  };
  latest_job: {
    id: number;
    status: string;
    current_step: string;
    progress_pct: number;
    steps_completed: string[];
    total_duration_ms: number;
    error_message: string | null;
  } | null;
  latest_submission: {
    id: number;
    mode: string;
    target_status: string;
    submission_state: string;
    shopify_product_gid: string | null;
    admin_url: string | null;
    storefront_url: string | null;
    media_uploaded: boolean;
    inventory_assigned: boolean;
    retry_count: number;
    last_error: string | null;
    response_summary: Record<string, unknown>;
    submitted_at: string | null;
  } | null;
  upload_warnings?: string[];
}

export interface ProductListItem {
  id: number;
  sku: string;
  barcode: string | null;
  title: string;
  brand: string;
  price: number;
  inventory_quantity: number;
  condition: string;
  status: string;
  is_approved: boolean;
  duplicate_status: string;
  is_demo_seeded: boolean;
  image_count: number;
  thumbnail_url: string | null;
  shopify_mode: string | null;
  shopify_state: string | null;
  updated_at: string | null;
}

const TOKEN_KEY = "lf_access_token";
const CSRF_KEY = "lf_csrf_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredSession(accessToken: string, csrfToken: string) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, accessToken);
  window.localStorage.setItem(CSRF_KEY, csrfToken);
}

export function clearStoredSession() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(CSRF_KEY);
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const csrf = typeof window !== "undefined" ? window.localStorage.getItem(CSRF_KEY) : null;
  const headers = new Headers(options.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (csrf && !headers.has("X-CSRF-Token")) {
    headers.set("X-CSRF-Token", csrf);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(path, {
    ...options,
    headers,
    credentials: "include",
  });

  if (res.status === 401 && typeof window !== "undefined" && !path.includes("/api/auth/login")) {
    clearStoredSession();
    if (!window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
    throw new Error("Session expired or unauthorized.");
  }

  if (!res.ok) {
    let errMsg = `Request failed (${res.status})`;
    try {
      const errBody = await res.json();
      if (typeof errBody.detail === "string") {
        errMsg = errBody.detail;
      } else if (Array.isArray(errBody.detail)) {
        errMsg = errBody.detail.map((e: { msg?: string }) => e.msg || JSON.stringify(e)).join("; ");
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(errMsg);
  }

  return res.json() as Promise<T>;
}

export function validateBarcodeClient(code: string): { valid: boolean; message: string } {
  const digits = code.replace(/[\s-]/g, "").trim();
  if (!digits) return { valid: true, message: "" };
  if (!/^\d+$/.test(digits)) {
    return { valid: false, message: "Barcode must contain only numeric digits." };
  }
  if (![8, 12, 13, 14].includes(digits.length)) {
    return {
      valid: false,
      message: `Length (${digits.length}) must be 8 (EAN-8), 12 (UPC-A), 13 (EAN-13), or 14 (GTIN-14).`,
    };
  }
  const body = digits.slice(0, -1).split("").map(Number).reverse();
  const check = Number(digits[digits.length - 1]);
  const sum = body.reduce((acc, d, idx) => acc + d * (idx % 2 === 0 ? 3 : 1), 0);
  const expected = (10 - (sum % 10)) % 10;
  if (check !== expected) {
    return {
      valid: false,
      message: `Invalid GS1 check digit: expected ${expected}, got ${check}.`,
    };
  }
  return { valid: true, message: `Valid GS1-${digits.length}` };
}

export function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatCurrency(amount: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(amount || 0);
}
