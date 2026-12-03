import test from "node:test";
import assert from "node:assert/strict";
import { customerProfileSchema, supplierProfileSchema } from "../src/crm/validation.ts";

const values = {
  customer_type: "company",
  full_name: "",
  company_name: "Northwind",
  contact_person: "",
  email: "billing@northwind.example",
  phone: "",
  alternative_phone: "",
  tax_identification_number: "",
  website: "https://northwind.example",
  category_id: "",
  credit_limit: "1500.00",
  currency: "USD",
  payment_terms: "Net 30",
  status: "active",
  notes: "",
};

test("accepts a valid company customer profile", () => {
  assert.equal(customerProfileSchema.parse(values).company_name, "Northwind");
});

test("requires the correct customer name for each customer type", () => {
  assert.throws(() => customerProfileSchema.parse({ ...values, company_name: " " }));
  assert.throws(() => customerProfileSchema.parse({ ...values, customer_type: "individual", full_name: " " }));
  assert.equal(customerProfileSchema.parse({ ...values, customer_type: "individual", full_name: "Jordan Lee", company_name: "" }).full_name, "Jordan Lee");
});

test("requires supplier company name and validates contact and credit fields", () => {
  assert.equal(supplierProfileSchema.parse(values).company_name, "Northwind");
  assert.throws(() => supplierProfileSchema.parse({ ...values, company_name: "" }));
  assert.throws(() => customerProfileSchema.parse({ ...values, email: "not-an-email" }));
  assert.throws(() => customerProfileSchema.parse({ ...values, credit_limit: "-1" }));
  assert.throws(() => customerProfileSchema.parse({ ...values, currency: "US" }));
});
