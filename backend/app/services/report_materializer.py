import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import settings


def _short_hash(text: str, length: int = 20) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]


def _norm_engine(engine_type: str) -> str:
    val = (engine_type or "").lower()
    if "yaml" in val or "midscene" in val:
        return "midscene-yaml"
    return "playwright"


def _norm_status(status: str) -> str:
    val = (status or "passed").lower()
    if val in ("passed", "pass", "success"):
        return "passed"
    if val in ("failed", "fail"):
        return "failed"
    if val in ("broken", "error"):
        return "broken"
    if val in ("skipped", "skip"):
        return "skipped"
    return "unknown"


def materialize_ui_report(
    *,
    run_key: str,
    report_name: str,
    summary_json: dict[str, Any] | None,
    replay_index: dict[str, Any] | None,
    replay_data: dict[str, Any] | None,
    history_jsonl: str | None,
    case_records: list[dict[str, Any]],
    duration_ms: int,
) -> dict[str, Any]:
    """
    Materialize JSON report files under storage/reports/<run_key>/ so the shared
    report-shell.html + midscene-player.html viewer can render them immediately.
    Returns the normalized summary.json dict.
    """
    root = settings.storage_path / "reports" / run_key
    widgets_dir = root / "widgets"
    replay_data_dir = root / "replay-data"
    history_dir = root / "history"
    widgets_dir.mkdir(parents=True, exist_ok=True)
    replay_data_dir.mkdir(parents=True, exist_ok=True)
    history_dir.mkdir(parents=True, exist_ok=True)

    now_ms = int(time.time() * 1000)
    built_replay_index: dict[str, Any] = dict(replay_index or {})

    # 1. Write caller-supplied replay-data JSONs verbatim if provided
    if replay_data:
        for fname, content in replay_data.items():
            safe_name = Path(fname).name
            (replay_data_dir / safe_name).write_text(
                json.dumps(content, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    # 2. If caller only sent case_records JSON (no pre-built replay_index), synthesize standard replay files
    if not built_replay_index and case_records:
        for idx, rec in enumerate(case_records):
            case_name = rec.get("case_name") or f"Case {idx + 1}"
            module_name = rec.get("module_name") or "default"
            engine = _norm_engine(rec.get("engine_type", "PW"))
            status = _norm_status(rec.get("status", "passed"))
            dur = int(rec.get("duration_ms") or 0)
            suite = rec.get("suite") or (
                f"cases/{module_name}.yaml" if engine == "midscene-yaml" else f"specs/{module_name}.spec.ts"
            )
            full_name = f"{suite} › {case_name}"
            test_id = _short_hash(f"{run_key}:{full_name}", 32)
            history_id = _short_hash(full_name, 32)
            prefix = "ms" if engine == "midscene-yaml" else "pw"
            data_file = f"{prefix}-{test_id[:20]}.json"

            steps_in = rec.get("step_snapshots") or []
            changed_cnt = 0
            failed_steps_cnt = 0
            player_steps = []
            step_cursor = now_ms - dur

            for s_idx, s in enumerate(steps_in):
                s_status = _norm_status(s.get("status", "passed"))
                s_dur = int(s.get("duration_ms") or 500)
                is_changed = bool(s.get("changed"))
                if is_changed:
                    changed_cnt += 1
                if s_status in ("failed", "broken"):
                    failed_steps_cnt += 1

                step_id = f"step-{s_idx + 1}"
                evt: dict[str, Any] = {
                    "id": f"evt-{s_idx + 1}",
                    "stepId": step_id,
                    "source": "midscene" if engine == "midscene-yaml" else "playwright",
                    "actionType": "assert" if "assert" in str(s.get("action", "")).lower() else "action",
                    "title": s.get("action") or s.get("title") or f"Step {s_idx + 1}",
                    "status": s_status,
                    "startedAt": step_cursor,
                    "endedAt": step_cursor + s_dur,
                    "durationMs": s_dur,
                    "details": {
                        "description": s.get("title", ""),
                        "error": s.get("error", ""),
                    },
                }
                if is_changed:
                    evt["expectedValue"] = s.get("expected_value", "")
                    evt["actualValue"] = s.get("actual_value", "")
                    evt["changed"] = True
                if s.get("error"):
                    evt["error"] = {"message": s.get("error")}

                step_obj: dict[str, Any] = {
                    "id": step_id,
                    "phase": "step",
                    "title": s.get("title") or f"Step {s_idx + 1}",
                    "status": s_status,
                    "startedAt": step_cursor,
                    "endedAt": step_cursor + s_dur,
                    "durationMs": s_dur,
                    "events": [evt],
                }
                if is_changed:
                    step_obj["input"] = {
                        "expectedTarget": s.get("expected_value", ""),
                        "actualTarget": s.get("actual_value", ""),
                    }
                if s.get("error"):
                    step_obj["error"] = {"message": s.get("error")}
                player_steps.append(step_obj)
                step_cursor += s_dur

            case_replay = {
                "schemaVersion": 1,
                "engine": engine,
                "caseId": test_id[:20],
                "attemptId": f"{run_key}-{idx}",
                "attemptIndex": int(rec.get("retry_count") or 0),
                "name": case_name,
                "fullName": full_name,
                "sourcePath": suite,
                "status": status,
                "startedAt": now_ms - dur,
                "endedAt": now_ms,
                "durationMs": dur,
                "metadata": {
                    "module": module_name,
                    "owner": rec.get("owner_name") or "qa-team",
                    "feature": module_name,
                    "tags": rec.get("tags") or [],
                },
                "steps": player_steps,
            }
            if rec.get("error_message"):
                case_replay["error"] = {"message": rec["error_message"]}
            if rec.get("ai_token_usage"):
                case_replay["aiUsage"] = rec["ai_token_usage"]

            (replay_data_dir / data_file).write_text(
                json.dumps(case_replay, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            entry: dict[str, Any] = {
                "testId": test_id,
                "historyId": history_id,
                "fullName": full_name,
                "name": case_name,
                "status": status,
                "durationMs": dur,
                "engine": engine,
                "module": module_name,
                "owner": rec.get("owner_name") or "qa-team",
                "suite": suite,
                "dataFile": data_file,
                "dataUrl": f"../replay-data/{data_file}",
                "stepsCount": len(player_steps),
                "changedCount": changed_cnt,
                "failedStepsCount": failed_steps_cnt,
            }
            if rec.get("error_message"):
                entry["failureMessage"] = rec["error_message"]
            built_replay_index[test_id] = entry

    # 3. Build or normalize widgets/summary.json
    if summary_json and summary_json.get("statistic") and summary_json.get("byModule"):
        final_summary = dict(summary_json)
        final_summary.setdefault("reportName", report_name)
        final_summary.setdefault(
            "generatedAt", datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        )
    else:
        entries = list(built_replay_index.values())
        stat = {"failed": 0, "broken": 0, "skipped": 0, "passed": 0, "unknown": 0, "total": len(entries)}
        by_engine: dict[str, dict[str, int]] = {}
        by_module: dict[str, dict[str, int]] = {}
        durs: list[int] = []

        for e in entries:
            st = _norm_status(e.get("status", "passed"))
            stat[st] = stat.get(st, 0) + 1
            eng = e.get("engine") or "playwright"
            mod = e.get("module") or "default"
            by_engine.setdefault(eng, {"total": 0, "passed": 0, "failed": 0})
            by_module.setdefault(mod, {"total": 0, "passed": 0, "failed": 0})
            by_engine[eng]["total"] += 1
            by_module[mod]["total"] += 1
            if st == "passed":
                by_engine[eng]["passed"] += 1
                by_module[mod]["passed"] += 1
            elif st in ("failed", "broken"):
                by_engine[eng]["failed"] += 1
                by_module[mod]["failed"] += 1
            durs.append(int(e.get("durationMs") or 0))

        total = stat["total"]
        pass_rate = round(stat["passed"] / total * 100, 2) if total else 0.0
        sum_dur = sum(durs)
        final_summary = {
            "reportName": report_name,
            "generatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "statistic": stat,
            "time": {
                "start": now_ms - (duration_ms or sum_dur),
                "stop": now_ms,
                "duration": duration_ms or sum_dur,
                "minDuration": min(durs) if durs else 0,
                "maxDuration": max(durs) if durs else 0,
                "sumDuration": sum_dur,
            },
            "passRate": pass_rate,
            "byEngine": by_engine,
            "byModule": by_module,
        }

    (widgets_dir / "summary.json").write_text(
        json.dumps(final_summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (root / "replay-index.json").write_text(
        json.dumps(built_replay_index, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if history_jsonl:
        (history_dir / "history.jsonl").write_text(history_jsonl, encoding="utf-8")

    return final_summary
