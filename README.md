# Formal-Grammar-Based-Syntax-Checker-for-AI-Generated-Data-Queries

**Course:** Theory of Automata  

**Contributors:** Zakki Ullah Baig (BSSE24062), Hamza Salman (BSSE24017)

## Description

A Python program that uses a **Deterministic Finite Automaton (DFA) tokenizer** and a **Context-Free Grammar (CFG) recursive-descent parser** to validate AI-generated SQL `SELECT` queries without crashing on invalid input.

The application connects to the **Google Gemini API** to generate SQL queries from natural-language prompts (or generate batches of valid/invalid test queries), tokenizes them via an explicit DFA, validates them against a 6-clause SQL grammar, outputs **Accepted** or **Rejected** with the exact error reason and character position, and saves every evaluated query to a JSON history log (`src/query_history.json`).

### Supported SQL Subset
- **Clauses (in order):** `SELECT [DISTINCT]`, `FROM`, optional `WHERE`, optional `GROUP BY`, optional `HAVING`, optional `ORDER BY [ASC | DESC]`, ending with `;`
- **Select items & aggregates:** `*`, column identifiers, `AS` aliases, `COUNT(*)` / `COUNT([DISTINCT] col)`, `SUM`, `AVG`, `MIN`, `MAX`
- **Conditions:** `=`, `>`, `<`, `>=`, `<=`, `!=`, `<>`, `IS [NOT] NULL`, `AND`, `OR`, `NOT`, nested parentheses `(...)`, numbers (integers, decimals, negatives), single-quoted strings, `TRUE`, `FALSE`
- **Rejected syntax:** Missing `;`, `SUM(*)` / `AVG(*)` / `MIN(*)` / `MAX(*)`, aggregates inside `WHERE`, `ASC`/`DESC` inside `GROUP BY`, unsupported commands/clauses (`JOIN`, `INSERT`, `UPDATE`, `DELETE`, `LIMIT`, `IN`, `LIKE`), and lexical errors (e.g., unterminated strings, unsupported symbols)

## Folder Structure

```text
Formal-Grammar-Based-Syntax-Checker-for-AI-Generated-Data-Queries/
├── README.md
├── requirements.txt
├── .gitignore
├── .env                        # Local only (not committed; holds GEMINI_API_KEY)
├── run_tests.py                # Clean grouped test runner for all 52 unit tests
├── test_parser.py              # Standalone parser test runner
├── test_tokenizer.py           # Standalone DFA tokenizer & pipeline test runner
├── src/
│   ├── __init__.py
│   ├── main.py                 # Interactive CLI entry point (Gemini + DFA + Parser + History)
│   ├── tokenizer.py            # Explicit DFA lexical analyzer (DFATokenizer)
│   ├── llm_client.py           # Gemini REST API client (stdlib urllib, zero external deps)
│   ├── history.py              # Persistent JSON query history logger
│   ├── query_history.json      # Auto-created at runtime (gitignored)
│   ├── parser_base.py          # Shared ParserBase helpers & QuerySyntaxError
│   ├── query_parser.py         # Top-level QueryParser & parse_tokens()
│   ├── select_parser.py        # SELECT, DISTINCT, aliases, aggregate call rules
│   ├── clause_parser.py        # GROUP BY and ORDER BY rules
│   └── condition_parser.py     # WHERE, HAVING, and boolean precedence rules
└── tests/
    ├── test_valid_cases.py     # 10 valid 6-clause SQL unit tests
    ├── test_invalid_cases.py   # 10 invalid SQL rejection unit tests
    ├── test_edge_cases.py      # 10 boundary & precedence unit tests
    └── test_tokenizer.py       # 22 unit tests for DFA tokenizer, history, & Gemini client
```

## Requirements

- **Python 3.8 or newer** (uses Python standard library only)
- Optional (for `pip` workflows):
  ```bash
  pip install -r requirements.txt
  ```

## Setup (Gemini API Key)

Create a `.env` file in the project root (already ignored by `.gitignore`):

```env
GEMINI_API_KEY=your_gemini_api_key_here
```

Or export it in your terminal session:
- **PowerShell:**
  ```powershell
  $env:GEMINI_API_KEY="your_gemini_api_key_here"
  ```
- **Bash / macOS / Linux:**
  ```bash
  export GEMINI_API_KEY="your_gemini_api_key_here"
  ```

If `GEMINI_API_KEY` is not set in the environment or `.env`, the CLI will prompt you for it at runtime.

## How to Run

### Interactive Mode (Gemini + Manual SQL + Query History)
```bash
python src/main.py
```

### Single-Query CLI Mode
```bash
python src/main.py --sql "SELECT name FROM students WHERE age >= 18;" --tokens
```

## How to Run the Tests

Run the clean grouped test runner (52 tests covering valid queries, invalid queries, edge cases, DFA tokenizer, history logger, and mocked Gemini client):
```bash
python run_tests.py      # Grouped summary (10/10, 9/9, etc.)
python run_tests.py -v   # Detailed per-test pass/fail list
```

Or run Python's built-in `unittest` discovery directly:
```bash
python -m unittest discover tests -v
```

Run the standalone runners:
```bash
python test_tokenizer.py
python test_parser.py
```