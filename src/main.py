"""Interactive CLI entry point for the Formal-Grammar SQL Syntax Checker.

Pipeline:
    User / Gemini LLM -> DFA Tokenizer (src/tokenizer.py)
                      -> Recursive-Descent Parser (src/query_parser.py)
                      -> JSON Query History (src/query_history.json)

Run from the project root:
    python src/main.py
"""

import argparse
from getpass import getpass
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.history import DEFAULT_HISTORY_PATH, append_query_record, load_history
from src.llm_client import GeminiClient, GeminiClientError
from src.parser_base import QuerySyntaxError
from src.query_parser import parse_tokens
from src.tokenizer import tokenize_with_trace


def evaluate_and_record(sql, source, prompt="", show_tokens=False, history_path=DEFAULT_HISTORY_PATH):
    """Run DFA tokenization + parsing on `sql`, print the result, and save to history."""
    tokens = []
    trace = []
    try:
        tokens, trace = tokenize_with_trace(sql)
        accepted, reason = parse_tokens(tokens)
    except QuerySyntaxError as exc:
        accepted, reason = False, str(exc)

    status_label = "Accepted" if accepted else "Rejected"
    record = append_query_record(
        sql=sql,
        accepted=accepted,
        reason=reason,
        source=source,
        prompt=prompt,
        tokens=tokens,
        history_path=history_path,
    )

    print(f"\nSQL      : {sql}")
    print(f"Status   : {status_label}")
    print(f"Reason   : {reason}")
    print(f"Saved as : Record #{record['id']} -> {history_path}")

    if show_tokens and tokens:
        print("Tokens   :")
        for tok_type, lexeme, pos in tokens:
            print(f"  - ({tok_type!r}, {lexeme!r}, pos={pos})")
        if trace:
            print("DFA Trace:")
            for pos, lexeme, tok_type, step in trace:
                print(f"  - pos={pos}: {lexeme!r} -> {tok_type} [{step}]")

    return record


def handle_gemini_prompt(client, show_tokens):
    """Prompt the user in natural language, fetch SQL from Gemini, and validate it."""
    nl_prompt = input("\nDescribe the SQL query you want Gemini to generate: ").strip()
    if not nl_prompt:
        print("Prompt cannot be empty.")
        return

    strict_choice = input("Constrain Gemini to the 6-clause grammar? [Y/n]: ").strip().lower()
    strict_grammar = strict_choice not in ("n", "no")

    try:
        print("Contacting Gemini API...")
        sql = client.generate_sql_from_prompt(nl_prompt, strict_grammar=strict_grammar)
    except GeminiClientError as exc:
        print(f"[Gemini Error] {exc}")
        return

    source = "gemini_nl_strict" if strict_grammar else "gemini_nl_unconstrained"
    evaluate_and_record(sql, source=source, prompt=nl_prompt, show_tokens=show_tokens)


def handle_gemini_batch(client, show_tokens):
    """Ask Gemini to generate multiple valid/invalid/mixed SQL test queries."""
    mode = input("\nBatch type [valid / invalid / mixed] (default: mixed): ").strip().lower() or "mixed"
    if mode not in ("valid", "invalid", "mixed"):
        print("Invalid mode; defaulting to 'mixed'.")
        mode = "mixed"

    raw_count = input("How many queries should Gemini generate? [1-15] (default: 5): ").strip() or "5"
    try:
        count = max(1, min(int(raw_count), 15))
    except ValueError:
        print("Invalid number; defaulting to 5.")
        count = 5

    try:
        print(f"Asking Gemini for {count} {mode} SQL queries...")
        items = client.generate_test_queries(mode=mode, count=count)
    except GeminiClientError as exc:
        print(f"[Gemini Error] {exc}")
        return

    accepted_count = 0
    for idx, item in enumerate(items, start=1):
        print(f"\n--- Query {idx}/{len(items)}: {item['description']} ---")
        rec = evaluate_and_record(
            item["sql"],
            source=f"gemini_batch_{mode}",
            prompt=item["description"],
            show_tokens=show_tokens,
        )
        if rec["status"] == "Accepted":
            accepted_count += 1

    print(
        f"\nBatch Summary: {accepted_count}/{len(items)} Accepted, "
        f"{len(items) - accepted_count}/{len(items)} Rejected."
    )


def handle_manual_sql(show_tokens):
    """Read a raw SQL query from the user, validate it, and save to history."""
    sql = input("\nEnter SQL query: ").strip()
    if not sql:
        print("SQL query cannot be empty.")
        return
    evaluate_and_record(sql, source="manual", prompt="Manual CLI input", show_tokens=show_tokens)


def handle_view_history():
    """Display saved query records from src/query_history.json."""
    try:
        records = load_history()
    except ValueError as exc:
        print(f"[History Error] {exc}")
        return

    if not records:
        print("\nQuery history is empty.")
        return

    print(f"\n=== Saved Query History ({len(records)} total) ===")
    for rec in records[-20:]:
        print(
            f"#{rec.get('id')} [{rec.get('status')}] ({rec.get('timestamp')}) "
            f"[{rec.get('source')}]"
        )
        if rec.get("prompt"):
            print(f"   Prompt: {rec['prompt']}")
        print(f"   SQL   : {rec.get('sql')}")
        print(f"   Reason: {rec.get('reason')}")
    if len(records) > 20:
        print(f"(Showing the latest 20 of {len(records)} records in {DEFAULT_HISTORY_PATH})")


def handle_set_api_key(client):
    """Allow updating the Gemini API key in memory for the current session."""
    new_key = getpass("\nEnter Gemini API key (input hidden, leave blank to cancel): ").strip()
    if not new_key:
        print("API key unchanged.")
        return
    os.environ["GEMINI_API_KEY"] = new_key
    client.api_key = new_key
    print("Gemini API key updated for this session.")


def run_interactive_menu():
    """Run the interactive CLI loop."""
    client = GeminiClient()
    show_tokens = False

    print("=" * 64)
    print("  Formal-Grammar SQL Syntax Checker (DFA Tokenizer + Parser)")
    print("=" * 64)

    while True:
        trace_state = "ON" if show_tokens else "OFF"
        print(
            "\nMenu:\n"
            "  1. Ask Gemini for a SQL query (natural language -> SQL)\n"
            "  2. Ask Gemini to generate test SQL queries (valid / invalid / mixed)\n"
            "  3. Enter a SQL query manually\n"
            "  4. View saved query history\n"
            f"  5. Toggle token & DFA trace output (currently {trace_state})\n"
            "  6. Set/update Gemini API key for this session\n"
            "  0. Exit"
        )
        choice = input("Select an option: ").strip()

        if choice == "1":
            handle_gemini_prompt(client, show_tokens)
        elif choice == "2":
            handle_gemini_batch(client, show_tokens)
        elif choice == "3":
            handle_manual_sql(show_tokens)
        elif choice == "4":
            handle_view_history()
        elif choice == "5":
            show_tokens = not show_tokens
            print(f"Token & DFA trace output is now {'ON' if show_tokens else 'OFF'}.")
        elif choice == "6":
            handle_set_api_key(client)
        elif choice == "0":
            print("Goodbye!")
            break
        else:
            print("Invalid option. Please choose 0-6.")


def main():
    parser = argparse.ArgumentParser(
        description="Formal-Grammar SQL Syntax Checker with Gemini LLM & DFA Tokenizer."
    )
    parser.add_argument("--sql", help="Evaluate a single SQL query non-interactively.")
    parser.add_argument("--tokens", action="store_true", help="Print tokens and DFA trace.")
    args = parser.parse_args()

    if args.sql is not None:
        rec = evaluate_and_record(
            args.sql,
            source="cli_arg",
            prompt="CLI --sql argument",
            show_tokens=args.tokens,
        )
        sys.exit(0 if rec["status"] == "Accepted" else 1)

    run_interactive_menu()


if __name__ == "__main__":
    main()
