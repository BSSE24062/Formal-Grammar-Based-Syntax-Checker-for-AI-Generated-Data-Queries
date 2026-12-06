"""Gemini LLM client for generating SQL queries from natural language or test prompts.

Uses only Python's standard library (urllib, json, os) so no external packages
are required. Reads GEMINI_API_KEY from environment variables or a local .env
file, with an interactive prompt fallback if not configured.
"""

from getpass import getpass
import json
import os
import re
import urllib.error
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
FALLBACK_MODELS = ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest")
API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

SQL_GRAMMAR_BRIEF = """
Supported SQL SELECT subset grammar:
- Must be a single SELECT statement ending with a semicolon ';'.
- Clauses in order:
  1. SELECT [DISTINCT] (* | item1 [AS alias1], item2 [AS alias2], ...)
     - Items may be column identifiers (no table.column dots) or aggregate calls:
       COUNT(*), COUNT([DISTINCT] col), SUM([DISTINCT] col), AVG([DISTINCT] col),
       MIN([DISTINCT] col), MAX([DISTINCT] col).
  2. FROM table_name [AS alias]
  3. Optional WHERE condition (no aggregate functions allowed in WHERE)
     - Supports comparisons (=, >, <, >=, <=, !=, <>), IS [NOT] NULL,
       boolean operators AND, OR, NOT, parentheses (...), numbers, 'single-quoted'
       strings, TRUE, FALSE.
  4. Optional GROUP BY col1, col2, ... (no ASC/DESC here)
  5. Optional HAVING condition (same as WHERE, plus aggregate calls like COUNT(*) > 5)
  6. Optional ORDER BY item1 [ASC|DESC], item2 [ASC|DESC], ...
- Unsupported: JOIN, INSERT, UPDATE, DELETE, subqueries, IN, LIKE, BETWEEN, LIMIT,
  arithmetic (+, -, *, /), and table.column dot notation.
""".strip()


class GeminiClientError(Exception):
    """Raised when the Gemini API cannot be reached or returns an invalid response."""


def _strip_quotes(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def load_dotenv_key(key_names=("GEMINI_API_KEY", "GOOGLE_API_KEY")):
    """Check root .env and src/.env for an API key without overriding os.environ."""
    candidate_paths = (
        os.path.join(ROOT_DIR, ".env"),
        os.path.join(SRC_DIR, ".env"),
    )
    for path in candidate_paths:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                for raw_line in fh:
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    if k.startswith("export "):
                        k = k[len("export "):].strip()
                    if k in key_names:
                        cleaned = _strip_quotes(v.strip())
                        if cleaned:
                            return cleaned
        except OSError:
            continue
    return None


def resolve_api_key(prompt_if_missing=True):
    """Resolve GEMINI_API_KEY from env, .env, or optional interactive prompt."""
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val

    dotenv_val = load_dotenv_key()
    if dotenv_val:
        os.environ["GEMINI_API_KEY"] = dotenv_val
        return dotenv_val

    if not prompt_if_missing:
        raise GeminiClientError(
            "GEMINI_API_KEY is not set. Set it as an environment variable or in a .env file."
        )

    print("\nGEMINI_API_KEY not found in environment or .env file.")
    entered = getpass("Enter your Gemini API key (input hidden): ").strip()
    if not entered:
        raise GeminiClientError("No Gemini API key was provided.")
    os.environ["GEMINI_API_KEY"] = entered
    return entered


def clean_sql_output(raw_text):
    """Remove markdown code fences or extra whitespace from an LLM SQL response."""
    text = raw_text.strip()
    fence_match = re.match(r"^```(?:sql)?\s*(.*?)\s*```$", text, re.DOTALL | re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    return text


def _extract_candidate_text(response_payload):
    """Extract generated text from a Gemini generateContent JSON payload."""
    candidates = response_payload.get("candidates") or []
    if not candidates:
        prompt_feedback = response_payload.get("promptFeedback")
        raise GeminiClientError(
            f"Gemini returned no candidates (feedback: {prompt_feedback})."
        )
    parts = candidates[0].get("content", {}).get("parts") or []
    texts = [part.get("text", "") for part in parts if isinstance(part, dict)]
    combined = "".join(texts).strip()
    if not combined:
        raise GeminiClientError("Gemini returned an empty text response.")
    return combined


class GeminiClient:
    """Lightweight Gemini REST client for SQL generation."""

    def __init__(self, api_key=None, model=None, timeout=30):
        self.api_key = api_key
        self.model = model or DEFAULT_MODEL
        self.timeout = timeout

    def _ensure_key(self):
        if not self.api_key:
            self.api_key = resolve_api_key(prompt_if_missing=True)
        return self.api_key

    def _post_generate(self, model_name, payload):
        api_key = self._ensure_key()
        url = f"{API_BASE_URL}/{model_name}:generateContent"
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            try:
                err_json = json.loads(err_body)
                msg = err_json.get("error", {}).get("message", err_body)
            except json.JSONDecodeError:
                msg = err_body
            raise GeminiClientError(f"HTTP {exc.code} ({model_name}): {msg}") from exc
        except urllib.error.URLError as exc:
            raise GeminiClientError(f"Network error contacting Gemini API: {exc.reason}") from exc

    def _generate_with_fallback(self, payload):
        tried = []
        models_to_try = [self.model] + [m for m in FALLBACK_MODELS if m != self.model]
        last_error = None
        for model_name in models_to_try:
            tried.append(model_name)
            try:
                response = self._post_generate(model_name, payload)
                self.model = model_name
                return _extract_candidate_text(response)
            except GeminiClientError as exc:
                last_error = exc
                # Retry on 404 model-not-found; fail fast on auth/network errors.
                if "HTTP 404" not in str(exc):
                    raise
        raise GeminiClientError(
            f"All Gemini models failed ({', '.join(tried)}): {last_error}"
        )

    def generate_sql_from_prompt(self, user_request, strict_grammar=True):
        """Translate a natural-language request into a single SQL SELECT query."""
        if not user_request or not user_request.strip():
            raise GeminiClientError("Prompt cannot be empty.")

        if strict_grammar:
            system_text = (
                "You are an SQL query generator for a Theory of Automata syntax checker.\n"
                "Convert the user's request into ONE SQL query following ONLY this grammar:\n"
                f"{SQL_GRAMMAR_BRIEF}\n"
                "Return ONLY the raw SQL query string with no markdown, no backticks, and no explanation."
            )
        else:
            system_text = (
                "You are an SQL query generator. Convert the user's request into ONE SQL query.\n"
                "Return ONLY the raw SQL query string with no markdown, no backticks, and no explanation."
            )

        payload = {
            "systemInstruction": {"parts": [{"text": system_text}]},
            "contents": [{"role": "user", "parts": [{"text": user_request.strip()}]}],
            "generationConfig": {
                "temperature": 0.2,
            },
        }
        raw_text = self._generate_with_fallback(payload)
        return clean_sql_output(raw_text)

    def generate_test_queries(self, mode="mixed", count=5):
        """Ask Gemini to generate sample SQL queries for testing the tokenizer & parser.

        Args:
            mode: 'valid', 'invalid', or 'mixed'.
            count: Number of queries to generate (1..15).

        Returns:
            List of dicts with keys 'description' and 'sql'.
        """
        count = max(1, min(int(count), 15))
        mode = mode.lower().strip()
        if mode not in ("valid", "invalid", "mixed"):
            mode = "mixed"

        mode_instruction = {
            "valid": (
                f"Generate {count} diverse VALID SQL queries that strictly obey the supported grammar."
            ),
            "invalid": (
                f"Generate {count} diverse INVALID SQL queries that violate the supported grammar "
                "(e.g., missing semicolon, SUM(*), aggregate in WHERE, JOIN, INSERT, missing BY after GROUP, "
                "or unclosed parenthesis) so the syntax checker rejects them."
            ),
            "mixed": (
                f"Generate {count} diverse SQL queries: roughly half VALID queries obeying the supported "
                "grammar, and half INVALID queries violating it (e.g., JOIN, INSERT, SUM(*), missing ';', "
                "aggregate inside WHERE, or GROUP without BY)."
            ),
        }[mode]

        prompt = (
            f"{mode_instruction}\n\n"
            f"{SQL_GRAMMAR_BRIEF}\n\n"
            "Return a JSON array of objects, each with exactly two string fields: "
            '"description" (short label) and "sql" (the SQL query).'
        )

        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "responseMimeType": "application/json",
            },
        }
        raw_text = clean_sql_output(self._generate_with_fallback(payload))
        try:
            items = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise GeminiClientError(f"Gemini returned invalid JSON for test queries: {exc}") from exc

        if not isinstance(items, list):
            raise GeminiClientError("Expected a JSON array of queries from Gemini.")

        normalized = []
        for idx, item in enumerate(items, start=1):
            if isinstance(item, dict) and "sql" in item:
                normalized.append({
                    "description": str(item.get("description") or f"Generated query #{idx}"),
                    "sql": clean_sql_output(str(item["sql"])),
                })
            elif isinstance(item, str):
                normalized.append({
                    "description": f"Generated query #{idx}",
                    "sql": clean_sql_output(item),
                })

        if not normalized:
            raise GeminiClientError("Gemini returned no usable SQL queries.")
        return normalized
