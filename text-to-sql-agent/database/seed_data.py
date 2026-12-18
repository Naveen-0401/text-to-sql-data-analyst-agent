"""
Synthetic E-commerce Sales Analytics Database Seeder (Version 1.0).

NOTE: All generated records are 100% synthetic demonstration data (Currency: INR).
- Uses a fixed random seed (42) for full reproducibility.
- Never silently deletes or overwrites an existing populated database.
- Use `--reset` explicitly in development to truncate and re-seed tables.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import List, Tuple
from urllib.parse import urlparse, urlunparse


def _ensure_windows_libpq_on_path() -> None:
    """Ensure PostgreSQL libpq.dll is discoverable on Windows for psycopg."""
    if sys.platform != "win32":
        return
    pg_root = Path(r"C:\Program Files\PostgreSQL")
    if not pg_root.exists():
        return
    versions = sorted(pg_root.iterdir(), key=lambda p: p.name, reverse=True)
    for ver_dir in versions:
        bin_dir = ver_dir / "bin"
        if (bin_dir / "libpq.dll").exists():
            bin_str = str(bin_dir)
            if bin_str not in os.environ.get("PATH", ""):
                os.environ["PATH"] = bin_str + os.pathsep + os.environ.get("PATH", "")
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(bin_str)
            break


_ensure_windows_libpq_on_path()

import psycopg
from psycopg import sql
from dotenv import load_dotenv

RANDOM_SEED = 42
NUM_CUSTOMERS = 500
NUM_PRODUCTS = 100
NUM_ORDERS = 2000
NUM_ORDER_ITEMS = 5000

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL_PATH = Path(__file__).resolve().parent / "schema.sql"

INDIAN_LOCATIONS: List[Tuple[str, str]] = [
    ("Coimbatore", "Tamil Nadu"),
    ("Chennai", "Tamil Nadu"),
    ("Bengaluru", "Karnataka"),
    ("Hyderabad", "Telangana"),
    ("Mumbai", "Maharashtra"),
    ("Delhi", "Delhi"),
    ("Pune", "Maharashtra"),
    ("Kochi", "Kerala"),
    ("Kolkata", "West Bengal"),
    ("Ahmedabad", "Gujarat"),
    ("Jaipur", "Rajasthan"),
    ("Lucknow", "Uttar Pradesh"),
]

FIRST_NAMES = [
    "Aarav", "Aditi", "Akash", "Ananya", "Arjun", "Bhavna", "Deepak", "Divya",
    "Gaurav", "Harish", "Ishaan", "Kavya", "Karthik", "Lakshmi", "Manish", "Meera",
    "Nikhil", "Nisha", "Pranav", "Priya", "Rahul", "Ramesh", "Riya", "Rohan",
    "Sahil", "Sangeetha", "Sanjay", "Shreya", "Siddharth", "Sneha", "Suresh", "Swathi",
    "Tanvi", "Varun", "Vidya", "Vikram", "Vivek", "Yash", "Pooja", "Nandini",
]

LAST_NAMES = [
    "Sharma", "Verma", "Nair", "Iyer", "Reddy", "Patel", "Kulkarni", "Menon",
    "Gupta", "Singh", "Rao", "Subramanian", "Joshi", "Deshmukh", "Bhat", "Das",
    "Chatterjee", "Pillai", "Agarwal", "Mehta", "Krishnan", "Sundaram", "Natarajan", "Malhotra",
]

PRODUCT_TEMPLATES = {
    "Electronics": [
        "Wireless Noise-Cancelling Headphones", "4K Smart LED TV 43-inch", "Bluetooth Soundbar",
        "Mechanical Gaming Keyboard", "Ergonomic Wireless Mouse", "27-inch IPS Monitor",
        "Portable SSD 1TB", "USB-C Fast Charger 65W", "Smartwatch AMOLED", "Tablet 11-inch Wi-Fi",
        "Laptop Backpack Pro", "Webcam Full HD 1080p", "Action Camera 4K", "Power Bank 20000mAh",
        "Wi-Fi 6 Dual-Band Router", "Wireless Earbuds ANC", "Bluetooth Speaker Mini",
        "Graphics Drawing Tablet",
    ],
    "Clothing": [
        "Cotton Formal Shirt", "Slim Fit Denim Jeans", "Breathable Running T-Shirt",
        "Handloom Kurta Set", "Merino Wool Pullover", "Chino Casual Trousers",
        "Linen Summer Shirt", "Hooded Fleece Sweatshirt", "Ethnic Silk Dupatta",
        "Track Pants Athletic", "Polo Collar T-Shirt", "Rainproof Windcheater Jacket",
        "Cotton Saree Handwoven", "Formal Blazer Classic", "Yoga Leggings Stretch",
        "Pajama Lounge Set",
    ],
    "Home Appliances": [
        "Mixer Grinder 750W", "Automatic Drip Coffee Maker", "Air Fryer 4.5L Digital",
        "HEPA Air Purifier", "Inverter Microwave Oven 28L", "Induction Cooktop 2000W",
        "Electric Kettle 1.5L Steel", "Robot Vacuum Cleaner", "Steam Iron Ceramic",
        "Water Purifier RO+UV", "Wet & Dry Vacuum Cleaner", "Cold Press Juicer",
        "Ceiling Fan BLDC Energy Saver", "Toaster 4-Slice Pop-Up", "Rice Cooker Electric",
        "Garment Steamer Handheld",
    ],
    "Books": [
        "Mastering PostgreSQL Systems", "Python Data Engineering Handbook", "Clean Software Architecture",
        "Indian Economic History", "Modern Distributed Systems", "Algorithms & Problem Solving",
        "Practical Machine Learning", "Design Patterns Explained", "Financial Literacy India",
        "World Geography Atlas", "Classic Short Stories Collection", "Linear Algebra Intuitive Guide",
        "Effective Technical Leadership", "Operating Systems Concepts", "Compiler Design Fundamentals",
        "Artificial Intelligence Foundations",
    ],
    "Sports": [
        "Graphite Badminton Racket", "Kashmir Willow Cricket Bat", "Anti-Slip Yoga Mat 6mm",
        "Adjustable Dumbbell Set 20kg", "FIFA Quality Football Size 5", "Running Shoes Cushion Pro",
        "Skipping Rope Steel Cable", "Tennis Racket Carbon", "Resistance Bands Set",
        "Cycling Helmet Ventilated", "Gym Duffel Bag 40L", "Table Tennis Paddle Set",
        "Swimming Goggles Anti-Fog", "Kettlebell Cast Iron 12kg", "Foam Roller Recovery",
        "Basketball Indoor Outdoor",
    ],
    "Accessories": [
        "Leather Bi-Fold Wallet", "Polarized UV Sunglasses", "Stainless Steel Water Bottle",
        "Analog Chronograph Watch", "Canvas Messenger Bag", "Travel Neck Pillow Memory Foam",
        "RFID Passport Holder", "Braided Leather Belt", "Laptop Sleeve 14-inch",
        "Desk Organizer Bamboo", "Blue Light Blocking Glasses", "Keychain Multi-Tool",
        "Hard-Shell Cabin Trolley", "Phone Stand Aluminum", "Umbrella Compact Windproof",
        "Ceramic Travel Mug",
    ],
}

CATEGORY_PRICE_RANGES = {
    "Electronics": (1499, 64999),
    "Clothing": (499, 5499),
    "Home Appliances": (1899, 39999),
    "Books": (299, 2499),
    "Sports": (599, 14999),
    "Accessories": (349, 4999),
}

ORDER_STATUSES = ["Completed", "Pending", "Cancelled"]
ORDER_STATUS_WEIGHTS = [0.76, 0.12, 0.12]

PAYMENT_METHODS = ["UPI", "Credit Card", "Debit Card", "Cash on Delivery"]
PAYMENT_METHOD_WEIGHTS = [0.46, 0.24, 0.18, 0.12]


def _round_inr(amount: float) -> Decimal:
    return Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def generate_synthetic_dataset(reference_date: date | None = None):
    """Generate deterministic synthetic e-commerce records using RANDOM_SEED."""
    rng = random.Random(RANDOM_SEED)
    today = reference_date or date.today()
    year_start = today - timedelta(days=364)

    # 1. Customers (500)
    customers = []
    for cid in range(1, NUM_CUSTOMERS + 1):
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        city, state = rng.choice(INDIAN_LOCATIONS)
        # Registration between 24 months ago and 10 days ago
        reg_offset = rng.randint(10, 730)
        reg_date = today - timedelta(days=reg_offset)
        customers.append((cid, name, city, state, reg_date))

    # 2. Products (100)
    products = []
    categories = list(PRODUCT_TEMPLATES.keys())
    all_candidates: List[Tuple[str, str]] = []
    for cat in categories:
        for pname in PRODUCT_TEMPLATES[cat]:
            all_candidates.append((pname, cat))
    # Expand deterministically if slightly fewer than 100 templates
    variant_idx = 1
    while len(all_candidates) < NUM_PRODUCTS:
        cat = categories[(variant_idx - 1) % len(categories)]
        base_name = PRODUCT_TEMPLATES[cat][(variant_idx - 1) % len(PRODUCT_TEMPLATES[cat])]
        all_candidates.append((f"{base_name} Edition {variant_idx}", cat))
        variant_idx += 1

    rng.shuffle(all_candidates)
    selected_products = all_candidates[:NUM_PRODUCTS]
    product_price_map = {}

    for pid, (pname, cat) in enumerate(selected_products, start=1):
        low, high = CATEGORY_PRICE_RANGES[cat]
        # Round nicely to realistic INR price points
        raw_price = rng.randint(low, high)
        price = _round_inr(raw_price)
        stock = rng.randint(5, 250)
        products.append((pid, pname, cat, price, stock))
        product_price_map[pid] = price

    # 3. Orders (2,000) covering the previous 12 months relative to today
    orders = []
    for oid in range(1, NUM_ORDERS + 1):
        cust = rng.choice(customers)
        cid = cust[0]
        reg_date = cust[4]
        earliest_order_date = max(year_start, reg_date)
        if earliest_order_date > today:
            earliest_order_date = today
        span_days = (today - earliest_order_date).days
        # Ensure recent days and current month have solid coverage
        if oid <= 120:
            # Recent 7 days
            order_date = today - timedelta(days=rng.randint(0, min(6, span_days)))
        elif oid <= 320:
            # Current month / recent 30 days
            order_date = today - timedelta(days=rng.randint(0, min(29, span_days)))
        else:
            order_date = earliest_order_date + timedelta(days=rng.randint(0, span_days))

        status = rng.choices(ORDER_STATUSES, weights=ORDER_STATUS_WEIGHTS, k=1)[0]
        payment = rng.choices(PAYMENT_METHODS, weights=PAYMENT_METHOD_WEIGHTS, k=1)[0]
        orders.append((oid, cid, order_date, status, payment))

    # 4. Order Items (5,000) - ensure every order gets at least 1 item, total = 5,000
    items_per_order = [1] * NUM_ORDERS
    remaining = NUM_ORDER_ITEMS - NUM_ORDERS
    for _ in range(remaining):
        idx = rng.randrange(NUM_ORDERS)
        items_per_order[idx] += 1

    order_items = []
    item_id = 1
    for oid in range(1, NUM_ORDERS + 1):
        count = items_per_order[oid - 1]
        chosen_pids = rng.sample(range(1, NUM_PRODUCTS + 1), k=min(count, NUM_PRODUCTS))
        for pid in chosen_pids:
            qty = rng.choices([1, 2, 3, 4, 5], weights=[0.50, 0.26, 0.14, 0.06, 0.04], k=1)[0]
            catalog_price = float(product_price_map[pid])
            # Historical unit_price reflects small +/- 8% historical variance from current price
            factor = rng.uniform(0.92, 1.05)
            unit_price = _round_inr(max(50.0, catalog_price * factor))
            order_items.append((item_id, oid, pid, qty, unit_price))
            item_id += 1

    return customers, products, orders, order_items


def _get_setup_url() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    url = os.getenv("SETUP_DATABASE_URL")
    if not url:
        raise RuntimeError(
            "SETUP_DATABASE_URL is not configured. Copy .env.example to .env and set SETUP_DATABASE_URL."
        )
    return url


def apply_schema(conn: psycopg.Connection) -> None:
    sql_text = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql_text)
    conn.commit()


def configure_readonly_role(conn: psycopg.Connection, readonly_url: str, db_name: str) -> None:
    parsed = urlparse(readonly_url)
    role_name = parsed.username or "analyst_reader"
    role_password = parsed.password
    if not role_password or "replace_with" in role_password:
        raise RuntimeError(
            "DATABASE_URL must contain a real password for analyst_reader before configuring the role."
        )

    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role_name,))
        exists = cur.fetchone() is not None
        if not exists:
            cur.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN PASSWORD {} "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION"
                ).format(sql.Identifier(role_name), sql.Literal(role_password))
            )
        else:
            cur.execute(
                sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {} NOINHERIT").format(
                    sql.Identifier(role_name), sql.Literal(role_password)
                )
            )

        cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        cur.execute(
            sql.SQL("REVOKE ALL ON SCHEMA public FROM {}").format(
                sql.Identifier(role_name)
            )
        )
        cur.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(db_name),
                sql.Identifier(role_name),
            )
        )
        cur.execute(
            sql.SQL("GRANT USAGE ON SCHEMA analytics TO {}").format(
                sql.Identifier(role_name)
            )
        )
        cur.execute(
            sql.SQL(
                "GRANT SELECT ON analytics.customers, analytics.products, "
                "analytics.orders, analytics.order_items TO {}"
            ).format(sql.Identifier(role_name))
        )
        cur.execute(
            sql.SQL(
                "REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER "
                "ON ALL TABLES IN SCHEMA analytics FROM {}"
            ).format(sql.Identifier(role_name))
        )
        cur.execute(
            sql.SQL("ALTER ROLE {} SET search_path = analytics").format(
                sql.Identifier(role_name)
            )
        )
        cur.execute(
            sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(
                sql.Identifier(role_name)
            )
        )
        cur.execute(
            sql.SQL("ALTER ROLE {} SET statement_timeout = '5000'").format(
                sql.Identifier(role_name)
            )
        )
        cur.execute(
            sql.SQL("ALTER ROLE {} SET lock_timeout = '2000'").format(
                sql.Identifier(role_name)
            )
        )
    conn.commit()


def ensure_database_exists(setup_url: str) -> str:
    """Create the target database if it does not exist yet."""
    parsed = urlparse(setup_url)
    db_name = parsed.path.lstrip("/") or "ecommerce_analytics"
    maintenance_url = urlunparse(parsed._replace(path="/postgres"))

    with psycopg.connect(maintenance_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
            if cur.fetchone() is None:
                cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
                print(f"Created database '{db_name}'.")
    return db_name


def seed_database(reset: bool = False, configure_role: bool = False) -> None:
    setup_url = _get_setup_url()
    db_name = ensure_database_exists(setup_url)

    with psycopg.connect(setup_url) as conn:
        apply_schema(conn)

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM analytics.customers")
            existing_customers = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM analytics.orders")
            existing_orders = cur.fetchone()[0]

        if (existing_customers > 0 or existing_orders > 0) and not reset:
            print(
                f"Existing data detected (customers={existing_customers}, orders={existing_orders}). "
                "Refusing to overwrite silently. Use --reset explicitly in development if you want to re-seed."
            )
            if configure_role:
                readonly_url = os.getenv("DATABASE_URL", "")
                configure_readonly_role(conn, readonly_url, db_name)
                print("Read-only role 'analyst_reader' verified/updated.")
            return

        if reset:
            print("Explicit --reset requested: truncating analytics tables...")
            with conn.cursor() as cur:
                cur.execute(
                    "TRUNCATE TABLE analytics.order_items, analytics.orders, "
                    "analytics.products, analytics.customers RESTART IDENTITY CASCADE"
                )
            conn.commit()

        customers, products, orders, order_items = generate_synthetic_dataset()

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO analytics.customers (customer_id, customer_name, city, state, registration_date) "
                "VALUES (%s, %s, %s, %s, %s)",
                customers,
            )
            cur.executemany(
                "INSERT INTO analytics.products (product_id, product_name, category, price, stock_quantity) "
                "VALUES (%s, %s, %s, %s, %s)",
                products,
            )
            cur.executemany(
                "INSERT INTO analytics.orders (order_id, customer_id, order_date, order_status, payment_method) "
                "VALUES (%s, %s, %s, %s, %s)",
                orders,
            )
            cur.executemany(
                "INSERT INTO analytics.order_items (item_id, order_id, product_id, quantity, unit_price) "
                "VALUES (%s, %s, %s, %s, %s)",
                order_items,
            )
        conn.commit()

        print(
            f"Seeded synthetic dataset successfully: "
            f"{len(customers)} customers, {len(products)} products, "
            f"{len(orders)} orders, {len(order_items)} order_items."
        )

        if configure_role:
            readonly_url = os.getenv("DATABASE_URL", "")
            configure_readonly_role(conn, readonly_url, db_name)
            print("Read-only role 'analyst_reader' configured successfully.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed the synthetic E-commerce Sales Analytics PostgreSQL database."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Development only: truncate existing analytics tables before re-seeding.",
    )
    parser.add_argument(
        "--configure-role",
        action="store_true",
        help="Create/update the restricted 'analyst_reader' PostgreSQL role from DATABASE_URL.",
    )
    args = parser.parse_args()

    try:
        seed_database(reset=args.reset, configure_role=args.configure_role)
        return 0
    except Exception as exc:
        print(f"Database seeding failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
