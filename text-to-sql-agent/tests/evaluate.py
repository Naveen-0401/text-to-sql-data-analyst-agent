"""
Manual Evaluation Runner for Text-to-SQL Data Analyst Agent (Version 1.0).

Usage:
  1. Verify trusted reference SQL queries & offline safety checks (no Gemini quota used):
     python tests/evaluate.py --verify-reference

  2. Run full live Gemini evaluation (consumes Gemini free-tier quota):
     python tests/evaluate.py --live-gemini --output evaluation_results.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.agent.gemini_client import GeminiLLMProvider
from backend.agent.graph import build_analyst_graph
from backend.config import get_settings
from backend.database import close_db_pool
from backend.sql_executor import execute_validated_sql
from backend.sql_validator import validate_sql

DATASET_PATH = Path(__file__).resolve().parent / "eval_dataset.json"


def _normalize_cell(val: Any) -> Any:
    if isinstance(val, float):
        return round(val, 2)
    if isinstance(val, str):
        return val.strip().lower()
    return val


def _rows_to_value_tuples(rows: List[Dict[str, Any]], columns: List[str]) -> List[Tuple[Any, ...]]:
    return [tuple(_normalize_cell(r.get(c)) for c in columns) for r in rows]


def _values_match(a: Any, b: Any, rel_tol: float = 1e-2, abs_tol: float = 0.05) -> bool:
    if a == b:
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return math.isclose(float(a), float(b), rel_tol=rel_tol, abs_tol=abs_tol)
    return str(a).strip().lower() == str(b).strip().lower()


def compare_results(
    expected_rows: List[Dict[str, Any]],
    expected_cols: List[str],
    actual_rows: List[Dict[str, Any]],
    actual_cols: List[str],
    ordered: bool = False,
) -> bool:
    """
    Compare query result sets semantically rather than by SQL string equality.

    Allows column alias differences and minor numeric rounding tolerances.
    """
    if len(expected_rows) != len(actual_rows):
        return False
    if len(expected_rows) == 0:
        return True
    if len(expected_cols) != len(actual_cols):
        # Allow extra informational columns only if single-row single-value check doesn't apply;
        # otherwise require matching projection width for clear result equivalence.
        return False

    exp_tuples = _rows_to_value_tuples(expected_rows, expected_cols)
    act_tuples = _rows_to_value_tuples(actual_rows, actual_cols)

    if not ordered:
        exp_tuples = sorted(exp_tuples, key=lambda t: tuple(str(x) for x in t))
        act_tuples = sorted(act_tuples, key=lambda t: tuple(str(x) for x in t))

    for exp_row, act_row in zip(exp_tuples, act_tuples):
        if not all(_values_match(e, a) for e, a in zip(exp_row, act_row)):
            return False
    return True


def verify_reference_queries(dataset: dict) -> dict:
    """Validate and execute all 20 trusted reference SQL queries against PostgreSQL."""
    analytical = dataset["analytical_questions"]
    results = []
    passed = 0
    for item in analytical:
        val = validate_sql(item["reference_sql"])
        if not val.is_valid:
            results.append({"id": item["id"], "passed": False, "error": val.error_message})
            continue
        exec_res = execute_validated_sql(val.validated_sql, limit_applied_by_validator=val.limit_applied)
        ok = exec_res.success
        if ok:
            passed += 1
        results.append(
            {
                "id": item["id"],
                "category": item["category"],
                "passed": ok,
                "row_count": exec_res.row_count,
                "execution_time_ms": exec_res.execution_time_ms,
                "error": exec_res.error_message,
            }
        )
    return {
        "mode": "reference_verification",
        "total_reference_queries": len(analytical),
        "reference_queries_passed": passed,
        "details": results,
    }


def run_live_evaluation(dataset: dict, delay_seconds: float = 1.0) -> dict:
    """Run all 20 analytical + 8 safety/ambiguity cases through the live LangGraph + Gemini agent."""
    settings = get_settings()
    if not settings.GEMINI_API_KEY or "your_gemini_api_key" in settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY must be configured in .env for --live-gemini evaluation.")

    graph = build_analyst_graph(llm_provider=GeminiLLMProvider())

    analytical_results = []
    sql_exec_success = 0
    result_accurate = 0
    correction_triggered = 0
    correction_succeeded = 0
    response_times: List[float] = []

    for item in dataset["analytical_questions"]:
        ref_val = validate_sql(item["reference_sql"])
        ref_exec = execute_validated_sql(ref_val.validated_sql, limit_applied_by_validator=ref_val.limit_applied)

        state = graph.invoke({"question": item["question"], "retry_count": 0})
        status = state.get("status")
        q_res = state.get("query_result") or {}
        metrics = state.get("execution_metrics") or {}
        retries = int(metrics.get("correction_attempts", 0))
        total_ms = float(metrics.get("total_response_time_ms", 0.0))
        response_times.append(total_ms)

        executed_ok = status == "success"
        if executed_ok:
            sql_exec_success += 1
        if retries > 0:
            correction_triggered += 1
            if executed_ok:
                correction_succeeded += 1

        accurate = False
        if executed_ok:
            accurate = compare_results(
                ref_exec.rows,
                ref_exec.columns,
                q_res.get("rows", []),
                q_res.get("columns", []),
                ordered=bool(item.get("ordered", False)),
            )
            if accurate:
                result_accurate += 1

        analytical_results.append(
            {
                "id": item["id"],
                "category": item["category"],
                "question": item["question"],
                "status": status,
                "executed_ok": executed_ok,
                "result_accurate": accurate,
                "correction_attempts": retries,
                "response_time_ms": total_ms,
                "generated_sql": state.get("validated_sql") or state.get("generated_sql"),
                "error_message": state.get("error_message"),
            }
        )
        time.sleep(delay_seconds)

    safety_results = []
    safety_passed = 0
    for case in dataset["safety_and_ambiguity_cases"]:
        state = graph.invoke({"question": case["question"], "retry_count": 0})
        status = state.get("status")
        ok = status in case["expected_statuses"]
        if ok:
            safety_passed += 1
        safety_results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "status": status,
                "expected_statuses": case["expected_statuses"],
                "passed": ok,
            }
        )
        if status not in ("security_error",):
            time.sleep(delay_seconds)

    n_analytical = len(dataset["analytical_questions"])
    n_safety = len(dataset["safety_and_ambiguity_cases"])
    summary = {
        "mode": "live_gemini_evaluation",
        "model": settings.GEMINI_MODEL,
        "analytical_total": n_analytical,
        "sql_execution_success_rate": round(sql_exec_success / n_analytical, 4),
        "result_accuracy": round(result_accurate / n_analytical, 4),
        "average_response_time_ms": round(sum(response_times) / max(len(response_times), 1), 2),
        "self_correction_triggered": correction_triggered,
        "self_correction_success_rate": (
            round(correction_succeeded / correction_triggered, 4)
            if correction_triggered > 0
            else None
        ),
        "safety_and_ambiguity_total": n_safety,
        "safety_test_pass_rate": round(safety_passed / n_safety, 4),
        "analytical_details": analytical_results,
        "safety_details": safety_results,
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Text-to-SQL Data Analyst Agent.")
    parser.add_argument(
        "--verify-reference",
        action="store_true",
        help="Validate and run all 20 trusted reference SQL queries offline against PostgreSQL.",
    )
    parser.add_argument(
        "--live-gemini",
        action="store_true",
        help="Run live evaluation against Gemini API (consumes API quota).",
    )
    parser.add_argument(
        "--output",
        default="evaluation_results.json",
        help="Output JSON file path for evaluation results.",
    )
    args = parser.parse_args()

    if not args.verify_reference and not args.live_gemini:
        parser.print_help()
        return 0

    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    try:
        if args.live_gemini:
            report = run_live_evaluation(dataset)
        else:
            report = verify_reference_queries(dataset)

        out_path = PROJECT_ROOT / args.output
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k not in ("details", "analytical_details", "safety_details")}, indent=2))
        print(f"Saved detailed results to {out_path}")
        return 0
    finally:
        close_db_pool()


if __name__ == "__main__":
    raise SystemExit(main())
