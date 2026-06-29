CREATE TABLE IF NOT EXISTS "sample_superstore_people" (
  "regional_manager" VARCHAR,
  "region" VARCHAR PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS "sample_superstore_returns" (
  "order_id" VARCHAR PRIMARY KEY,
  "returned" BOOLEAN
);

CREATE TABLE IF NOT EXISTS "sample_superstore_orders" (
  "row_id" SMALLINT PRIMARY KEY,
  "order_id" VARCHAR,
  "order_date" DATE,
  "ship_date" DATE,
  "ship_mode" VARCHAR,
  "customer_id" VARCHAR,
  "customer_name" VARCHAR,
  "segment" VARCHAR,
  "country/region" VARCHAR,
  "city" VARCHAR,
  "state/province" VARCHAR,
  "postal_code" VARCHAR,
  "region" VARCHAR,
  "product_id" VARCHAR,
  "category" VARCHAR,
  "sub-category" VARCHAR,
  "product_name" TEXT,
  "sales" DECIMAL,
  "quantity" SMALLINT,
  "discount" DECIMAL,
  "profit" DECIMAL,
  FOREIGN KEY ("order_id") REFERENCES "sample_superstore_returns"("order_id"),
  FOREIGN KEY ("region") REFERENCES "sample_superstore_people"("region")
);