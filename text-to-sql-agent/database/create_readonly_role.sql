-- ==============================================================================
-- Read-Only Application Role Configuration
-- Run this script as a PostgreSQL superuser / database setup account ONLY.
-- Replace 'CHANGE_ME_READONLY_PASSWORD' before executing manually, or use
-- database/seed_data.py --configure-role which reads DATABASE_URL securely.
-- ==============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'analyst_reader') THEN
        CREATE ROLE analyst_reader WITH
            LOGIN
            PASSWORD 'CHANGE_ME_READONLY_PASSWORD'
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOINHERIT
            NOREPLICATION;
    END IF;
END
$$;

-- Restrict default public schema creation and unrelated access
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM analyst_reader;

-- Grant minimal required permissions for analytics schema only
GRANT CONNECT ON DATABASE ecommerce_analytics TO analyst_reader;
GRANT USAGE ON SCHEMA analytics TO analyst_reader;

GRANT SELECT ON
    analytics.customers,
    analytics.products,
    analytics.orders,
    analytics.order_items
TO analyst_reader;

-- Explicitly ensure no write privileges exist
REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
ON ALL TABLES IN SCHEMA analytics
FROM analyst_reader;

-- Role-level execution guardrails (defense in depth alongside app-level settings)
ALTER ROLE analyst_reader SET search_path = analytics;
ALTER ROLE analyst_reader SET default_transaction_read_only = on;
ALTER ROLE analyst_reader SET statement_timeout = '5000';
ALTER ROLE analyst_reader SET lock_timeout = '2000';
