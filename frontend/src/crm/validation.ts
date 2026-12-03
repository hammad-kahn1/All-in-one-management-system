import { z } from "zod";

const baseProfileSchema = z.object({
  customer_type: z.enum(["individual", "company"]),
  full_name: z.string().max(200),
  company_name: z.string().max(200),
  contact_person: z.string().max(200),
  email: z.union([z.literal(""), z.string().email("Enter a valid email address.")]),
  phone: z.string().max(40),
  alternative_phone: z.string().max(40),
  tax_identification_number: z.string().max(100),
  website: z.union([z.literal(""), z.string().url("Enter a valid website URL.")]),
  category_id: z.string(),
  credit_limit: z.string().refine((value) => Number.isFinite(Number(value)) && Number(value) >= 0, "Enter a non-negative credit limit."),
  currency: z.string().length(3, "Use a 3-letter currency code."),
  payment_terms: z.string().max(120),
  status: z.enum(["active", "inactive"]),
  notes: z.string().max(10_000),
});

export const customerProfileSchema = baseProfileSchema.superRefine((values, context) => {
  if (values.customer_type === "individual" && !values.full_name.trim()) {
    context.addIssue({ code: "custom", path: ["full_name"], message: "Enter the customer's full name." });
  }
  if (values.customer_type === "company" && !values.company_name.trim()) {
    context.addIssue({ code: "custom", path: ["company_name"], message: "Enter the company name." });
  }
});

export const supplierProfileSchema = baseProfileSchema.superRefine((values, context) => {
  if (!values.company_name.trim()) {
    context.addIssue({ code: "custom", path: ["company_name"], message: "Enter the supplier company name." });
  }
});

export type CRMProfileFormValues = z.infer<typeof baseProfileSchema>;
