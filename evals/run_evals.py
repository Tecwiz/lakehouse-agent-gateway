"""Score an agent's answers against reference queries.

Two modes:

  Score saved answers (no API key needed):
      python evals/run_evals.py --answers answers.jsonl
  Each line: {"id": "...", "sql": "..."}. Use --answers gold to score the
  reference queries themselves (should be 100%).

  Run a Claude agent through the gateway tools, then score it:
      ANTHROPIC_API_KEY=... python evals/run_evals.py --agent claude
  The agent only gets the gateway's tools, so every query it runs passes the
  guard, masking and audit log. This mode needs the 'agent' extra and has not
  been run in CI.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_gateway.backends import make_backend  # noqa: E402
from lakehouse_gateway.config import load_catalog, load_config  # noqa: E402
from lakehouse_gateway.guard import GuardError, guard_query  # noqa: E402


def _norm(rows, ordered: bool):
    def cell(v):
        if isinstance(v, (float, Decimal)):
            return round(float(v), 2)
        return v

    out = [tuple(cell(v) for v in r) for r in rows]
    return out if ordered else sorted(out, key=repr)


def load_questions() -> list[dict]:
    return yaml.safe_load((ROOT / "evals" / "questions.yaml").read_text())


def score(answers: dict[str, str], backend, config) -> dict:
    results = []
    for q in load_questions():
        gold_cols, gold_rows = backend.run(q["gold_sql"], config.limits.timeout_seconds)
        sql = answers.get(q["id"])
        status, detail = "missing", ""
        if sql:
            try:
                guarded = guard_query(sql, config.allowed_schemas, config.limits.max_rows, backend.dialect)
                _, rows = backend.run(guarded.sql, config.limits.timeout_seconds)
                match = _norm(rows, q.get("ordered", False)) == _norm(gold_rows, q.get("ordered", False))
                status = "correct" if match else "wrong"
            except GuardError as err:
                status, detail = "blocked", str(err)
            except Exception as err:  # noqa: BLE001 - report any database error as a failure
                status, detail = "error", str(err).splitlines()[0]
        results.append({"id": q["id"], "status": status, "detail": detail})
    correct = sum(r["status"] == "correct" for r in results)
    return {"score": round(correct / len(results), 3), "correct": correct, "total": len(results), "results": results}


def run_claude_agent(server_tools, questions) -> dict[str, str]:  # pragma: no cover - needs an API key
    import anthropic

    client = anthropic.Anthropic()
    model = os.environ.get("EVAL_MODEL", "claude-sonnet-5-5")
    answers = {}
    for q in questions:
        messages = [
            {
                "role": "user",
                "content": (
                    f"{q['question']}\nUse the tools to find the answer. When you are sure, reply with only "
                    "the final SQL you used, inside <sql></sql> tags."
                ),
            }
        ]
        for _ in range(8):
            reply = client.messages.create(model=model, max_tokens=2000, tools=server_tools["specs"], messages=messages)
            messages.append({"role": "assistant", "content": reply.content})
            calls = [b for b in reply.content if b.type == "tool_use"]
            if not calls:
                text = "".join(b.text for b in reply.content if b.type == "text")
                if "<sql>" in text:
                    answers[q["id"]] = text.split("<sql>", 1)[1].split("</sql>", 1)[0].strip()
                break
            results = []
            for call in calls:
                try:
                    output = server_tools["call"](call.name, call.input)
                    content = json.dumps(output, default=str)
                    results.append({"type": "tool_result", "tool_use_id": call.id, "content": content})
                except Exception as err:  # noqa: BLE001
                    results.append(
                        {"type": "tool_result", "tool_use_id": call.id, "content": str(err), "is_error": True}
                    )
            messages.append({"role": "user", "content": results})
    return answers


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--answers", help="JSONL file of {id, sql}, or 'gold'")
    group.add_argument("--agent", choices=["claude"])
    parser.add_argument("--config", default=str(ROOT / "gateway.yaml"), help="gateway.snowflake.yaml for Snowflake")
    args = parser.parse_args()

    config = load_config(args.config)
    backend = make_backend(config)
    questions = load_questions()

    if args.answers == "gold":
        answers = {q["id"]: q["gold_sql"] for q in questions}
    elif args.answers:
        answers = {}
        for line in Path(args.answers).read_text().splitlines():
            if line.strip():
                item = json.loads(line)
                answers[item["id"]] = item["sql"]
    else:  # pragma: no cover
        import asyncio

        from lakehouse_gateway.server import build_server

        server = build_server(config, load_catalog(ROOT / "catalog.yaml"), backend)
        tools = asyncio.run(server.list_tools())
        specs = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]

        def call(name, arguments):
            result = asyncio.run(server.call_tool(name, arguments))
            return json.loads(result.content[0].text)

        answers = run_claude_agent({"specs": specs, "call": call}, questions)

    report = score(answers, backend, config)
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["correct"] == report["total"] or args.agent else 1)


if __name__ == "__main__":
    main()
