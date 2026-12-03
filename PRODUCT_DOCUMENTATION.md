# Product catalog

Products are owned by an organization and identified by an organization-unique SKU. Non-empty product and variant barcodes are organization-unique. Product categories support parent categories; brands and categories are archived by setting their status inactive, so existing product references remain intact. Products themselves are archived, not deleted.

Simple products and variant-parent products are supported. Variant records carry their own SKU, barcode, attribute map, price overrides, status and independent stock balances. Product images currently store URLs and alt text; file upload/storage is intentionally left to a future media-storage integration.

Products require an organization unit of measure. Prices and taxes use Decimal-backed numeric columns. CSV import accepts `name` and `unit_code` and optional SKU, barcode, description, purchase/selling price and reorder values. Invalid CSV rows are reported individually. Product exports support CSV and XLSX and exclude archived state only when consumers filter it; the current export includes archived products for recordkeeping.

Barcode lookup supports product and variant records. The catalog accepts standard external barcode strings, including common EAN/UPC scanner input; automatic barcode image generation and label printing are not included yet.

## API

- `GET/POST /api/v1/products`
- `GET/PUT/DELETE /api/v1/products/{product_id}` (`DELETE` archives)
- `POST /api/v1/products/{product_id}/restore`
- `GET/POST /api/v1/products/{product_id}/variants`
- `POST /api/v1/products/{product_id}/images`
- `GET /api/v1/products/barcode/{barcode}`
- `GET /api/v1/products/export?format=csv|xlsx`
- `POST /api/v1/products/import` (CSV multipart upload)
- `GET/POST/PUT/DELETE /api/v1/product-categories[/{category_id}]`
- `GET/POST/PUT/DELETE /api/v1/product-brands[/{brand_id}]`
- `GET/POST /api/v1/units-of-measure`

All organization-owned endpoints require `organization_id` and enforce persisted permission checks on the backend.
