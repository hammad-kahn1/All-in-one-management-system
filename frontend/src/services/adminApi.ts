export interface DashboardMetric {
  value: number | null;
  available: boolean;
  label: string;
  reason?: string | null;
}

export interface AuditEntry {
  id: string;
  user_id: string | null;
  user_name: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  metadata: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface AuditPage {
  items: AuditEntry[];
  total: number;
  offset: number;
  limit: number;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  email: string | null;
  phone: string | null;
  address: string | null;
  logo_url: string | null;
  currency: string;
  timezone: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface DashboardOverview {
  organization: Organization;
  metrics: Record<string, DashboardMetric>;
  recent_activity: AuditEntry[];
  monthly_performance: Array<{ period: string; revenue: number; expenses: number }> | null;
  recent_transactions_available: boolean;
  performance_chart_available: boolean;
}

export interface MemberRole {
  id: string;
  name: string;
  branch_id: string | null;
  branch_name: string | null;
}

export interface Member {
  membership_id: string;
  user_id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  is_verified: boolean;
  status: "active" | "invited" | "suspended" | "revoked";
  joined_at: string | null;
  roles: MemberRole[];
  last_activity_at: string | null;
}

export interface MemberPage {
  items: Member[];
  total: number;
  member_count: number;
  status_counts: Record<string, number>;
  offset: number;
  limit: number;
}

export interface AdminRole {
  id: string;
  name: string;
  description: string | null;
  is_system_role: boolean;
  member_count: number;
  permission_keys: string[];
}

export interface AdminPermission {
  key: string;
  description: string | null;
  category: string;
}

export interface Branch {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  address: string | null;
  phone: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}
