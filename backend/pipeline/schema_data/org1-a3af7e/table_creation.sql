CREATE TABLE IF NOT EXISTS "restaurants" (
    "restaurant_id" VARCHAR NOT NULL PRIMARY KEY,
    "cuisine" VARCHAR,
    "city" VARCHAR,
    "rating" DECIMAL
);

CREATE TABLE IF NOT EXISTS "customers_medium" (
    "customer_id" VARCHAR NOT NULL PRIMARY KEY,
    "city" VARCHAR,
    "signup_date" DATE
);

CREATE TABLE IF NOT EXISTS "menu_items" (
    "item_id" VARCHAR NOT NULL PRIMARY KEY,
    "restaurant_id" VARCHAR,
    "price" DECIMAL,
    FOREIGN KEY ("restaurant_id") REFERENCES "restaurants" ("restaurant_id")
);

CREATE TABLE IF NOT EXISTS "orders_medium" (
    "order_id" VARCHAR NOT NULL PRIMARY KEY,
    "customer_id" VARCHAR,
    "restaurant_id" VARCHAR,
    "order_time" DATE,
    "delivery_time" TIMESTAMP,
    "status" VARCHAR,
    FOREIGN KEY ("customer_id") REFERENCES "customers_medium" ("customer_id"),
    FOREIGN KEY ("restaurant_id") REFERENCES "restaurants" ("restaurant_id")
);

CREATE TABLE IF NOT EXISTS "order_items" (
    "order_id" VARCHAR,
    "item_id" VARCHAR,
    "quantity" SMALLINT,
    "price" DECIMAL,
    FOREIGN KEY ("order_id") REFERENCES "orders_medium" ("order_id"),
    FOREIGN KEY ("item_id") REFERENCES "menu_items" ("item_id")
);