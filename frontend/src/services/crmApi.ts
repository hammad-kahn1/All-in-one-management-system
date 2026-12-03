export type CRMKind = "customers" | "suppliers";

export interface CRMRecord {
  id: string;
  organization_id: string;
  code: string;
  customer_type?: "individual" | "company";
  full_name?: string | null;
  company_name: string | null;
  contact_person?: string | null;
  email: string | null;
  phone: string | null;
  alternative_phone: string | null;
  tax_identification_number: string | null;
  website: string | null;
  category_id: string | null;
  credit_limit?: string | number;
  currency: string;
  payment_terms: string | null;
  status: "active" | "inactive";
  notes: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CRMPage {
  items: CRMRecord[];
  total: number;
  offset: number;
  limit: number;
}

export interface CRMCategory {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface CRMAddress {
  id: string;
  organization_id: string;
  address_type: "billing" | "shipping" | "other";
  street: string;
  city: string;
  state: string | null;
  postal_code: string | null;
  country: string;
  is_default_billing: boolean;
  is_default_shipping: boolean;
  created_at: string;
  updated_at: string;
}

export interface CRMContact {
  id: string;
  organization_id: string;
  full_name: string;
  job_title: string | null;
  email: string | null;
  phone: string | null;
  department: string | null;
  is_primary: boolean;
  created_at: string;
  updated_at: string;
}

export interface CRMNote {
  id: string;
  organization_id: string;
  user_id: string | null;
  body: string;
  created_at: string;
}
