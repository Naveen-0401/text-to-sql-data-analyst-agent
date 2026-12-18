"""HTTP client for communicating with the FastAPI backend."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

import httpx
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def get_backend_url() -> str:
    return os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


class BackendClientError(Exception):
    """Raised when the FastAPI backend is unreachable or returns an unexpected error."""


def fetch_health(timeout: float = 5.0) -> Dict[str, Any]:
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.get(f"{get_backend_url()}/health")
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        return {
            "status": "degraded",
            "database_connected": False,
            "database_role": None,
            "schema_ready": False,
            "gemini_configured": False,
            "message": f"Backend unreachable ({exc})",
        }


def fetch_examples(timeout: float = 5.0) -> List[Dict[str, str]]:
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.get(f"{get_backend_url()}/api/examples")
            resp.raise_for_status()
            return resp.json()
    except Exception:
        return [
            {"category": "Date Analytics", "question": "What is the total revenue this month?"},
            {"category": "Multi-Table JOIN", "question": "Which five products generated the highest revenue?"},
            {"category": "Date Analytics", "question": "Show monthly sales trends."},
            {"category": "GROUP BY", "question": "Which city has the highest number of customers?"},
            {"category": "Aggregates", "question": "What is the average order value?"},
            {"category": "GROUP BY", "question": "Show revenue by product category."},
            {"category": "Multi-Table JOIN", "question": "Which customers have spent the most money?"},
            {"category": "GROUP BY", "question": "Compare completed and cancelled orders."},
        ]


def fetch_schema(refresh: bool = False, timeout: float = 10.0) -> Dict[str, Any]:
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.get(
                f"{get_backend_url()}/api/schema",
                params={"refresh": str(refresh).lower()},
            )
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        raise BackendClientError(f"Could not fetch schema from backend: {exc}") from exc


def run_query(question: str, timeout: float = 60.0) -> Dict[str, Any]:
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.post(
                f"{get_backend_url()}/api/query",
                json={"question": question},
            )
            if resp.status_code >= 400:
                detail = resp.text
                try:
                    detail = resp.json().get("detail", detail)
                except Exception:
                    pass
                raise BackendClientError(f"Backend returned HTTP {resp.status_code}: {detail}")
            return resp.json()
    except BackendClientError:
        raise
    except Exception as exc:
        raise BackendClientError(f"Failed to contact FastAPI backend: {exc}") from exc
