-- ==============================================================================
-- Text-to-SQL Data Analyst Agent (Version 1.0)
-- Synthetic E-commerce Sales Analytics Schema (Currency: INR)
-- NOTE: All records stored in these tables are synthetic demonstration data.
-- ==============================================================================

CREATE SCHEMA IF NOT EXISTS analytics;

-- 1. Customers table
CREATE TABLE IF NOT EXISTS analytics.customers (
    customer_id INTEGER PRIMARY KEY,
    customer_name VARCHAR(120) NOT NULL,
    city VARCHAR(80) NOT NULL,
    state VARCHAR(80) NOT NULL,
    registration_date DATE NOT NULL
);

-- 2. Products table
CREATE TABLE IF NOT EXISTS analytics.products (
    product_id INTEGER PRIMARY KEY,
    product_name VARCHAR(150) NOT NULL,
    category VARCHAR(60) NOT NULL CHECK (
        category IN (
            'Electronics',
            'Clothing',
            'Home Appliances',
            'Books',
            'Sports',
            'Accessories'
        )
    ),
    price NUMERIC(12, 2) NOT NULL CHECK (price >= 0),
    stock_quantity INTEGER NOT NULL CHECK (stock_quantity >= 0)
);

-- 3. Orders table
CREATE TABLE IF NOT EXISTS analytics.orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES analytics.customers(customer_id) ON DELETE RESTRICT,
    order_date DATE NOT NULL,
    order_status VARCHAR(30) NOT NULL CHECK (
        order_status IN ('Completed', 'Pending', 'Cancelled')
    ),
    payment_method VARCHAR(40) NOT NULL CHECK (
        payment_method IN ('UPI', 'Credit Card', 'Debit Card', 'Cash on Delivery')
    )
);

-- 4. Order Items table
CREATE TABLE IF NOT EXISTS analytics.order_items (
    item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES analytics.orders(order_id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES analytics.products(product_id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL CHECK (unit_price >= 0)
);

-- Indexes for analytical queries and JOIN performance
CREATE INDEX IF NOT EXISTS idx_customers_city ON analytics.customers (city);
CREATE INDEX IF NOT EXISTS idx_customers_state ON analytics.customers (state);
CREATE INDEX IF NOT EXISTS idx_products_category ON analytics.products (category);
CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON analytics.orders (customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_order_date ON analytics.orders (order_date);
CREATE INDEX IF NOT EXISTS idx_orders_status ON analytics.orders (order_status);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON analytics.order_items (order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON analytics.order_items (product_id);

COMMENT ON SCHEMA analytics IS 'Synthetic E-commerce Sales Analytics demonstration schema (INR currency).';
COMMENT ON TABLE analytics.customers IS 'Synthetic customer directory with Indian city/state locations.';
COMMENT ON TABLE analytics.products IS 'Synthetic product catalog priced in Indian Rupees (INR).';
COMMENT ON TABLE analytics.orders IS 'Synthetic customer orders over the past 12 months.';
COMMENT ON TABLE analytics.order_items IS 'Line items linking orders to products with historical unit_price in INR.';
