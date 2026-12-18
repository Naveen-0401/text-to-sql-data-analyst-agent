# Database Design – E-Commerce Sales Analytics (`analytics` Schema)

## Overview

- **DBMS:** PostgreSQL (tested on PostgreSQL 19.0)
- **Database:** `ecommerce_analytics`
- **Schema:** `analytics`
- **Currency:** Indian Rupees (`INR`, `₹`) stored using `NUMERIC(12, 2)` (never floating-point types)
- **Dataset:** 100% synthetic demonstration dataset seeded reproducibly (`RANDOM_SEED = 42`):
  - `500` customers across 12 Indian cities (Coimbatore, Chennai, Bengaluru, Hyderabad, Mumbai, Delhi, etc.)
  - `100` products across 6 categories (`Electronics`, `Clothing`, `Home Appliances`, `Books`, `Sports`, `Accessories`)
  - `2,000` orders spanning the past 12 months (`Completed`, `Pending`, `Cancelled`; `UPI`, `Credit Card`, `Debit Card`, `Cash on Delivery`)
  - `5,000` order items with historical `unit_price`

## Entity Relationship Diagram

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : appears_in

    CUSTOMERS {
        integer customer_id PK
        varchar customer_name
        varchar city
        varchar state
        date registration_date
    }
    PRODUCTS {
        integer product_id PK
        varchar product_name
        varchar category
        numeric price
        integer stock_quantity
    }
    ORDERS {
        integer order_id PK
        integer customer_id FK
        date order_date
        varchar order_status
        varchar payment_method
    }
    ORDER_ITEMS {
        integer item_id PK
        integer order_id FK
        integer product_id FK
        integer quantity
        numeric unit_price
    }
```

## Access Separation & Security Roles

| Account | Purpose | Privileges |
|---|---|---|
| Setup account (`SETUP_DATABASE_URL`) | Schema creation, role creation, data seeding (`database/seed_data.py`) | Database owner / setup credentials (never used by FastAPI) |
| Application role (`analyst_reader` via `DATABASE_URL`) | Executing AI-generated queries in FastAPI | `CONNECT`, `USAGE ON SCHEMA analytics`, `SELECT` on 4 approved tables only; `NOINHERIT`, `default_transaction_read_only = on`, `search_path = analytics`, `statement_timeout = 5000ms`, `lock_timeout = 2000ms` |

## Business Metric Rules (`database/business_metrics.json`)

- **Revenue:** `SUM(oi.quantity * oi.unit_price)` for `o.order_status = 'Completed'`.
- **Total Orders:** `COUNT(DISTINCT o.order_id)` (prevents double-counting when joining `order_items`).
- **Average Order Value (AOV):** Completed revenue divided by distinct completed orders.
- **Best-Selling Product:** Ranked by `SUM(oi.quantity)` (completed orders) unless the user specifies revenue.
- **Date Filtering:** Always relative to PostgreSQL `CURRENT_DATE`.
- **Historical Pricing:** Uses `order_items.unit_price`, not `products.price`.
