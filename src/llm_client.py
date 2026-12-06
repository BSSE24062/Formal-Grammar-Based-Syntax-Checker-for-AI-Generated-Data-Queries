"""Gemini LLM client for generating SQL queries from natural language or test prompts.

Uses only Python's standard library (urllib, json, os) so no external packages
are required. Reads GEMINI_API_KEY from environment variables or a local .env
file, with an interactive prompt fallback if not configured.
"""

from getpass import getpass
import http.client
import json
import os
import re
import socket
import ssl
import urllib.error
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest")
FALLBACK_MODELS = (
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
    "gemini-3.8-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
)
API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

RETRYABLE_HTTP_CODES = ("HTTP 404", "HTTP 429", "HTTP 500", "HTTP 502", "HTTP 503", "HTTP 504")
EXCLUDED_MODEL_KEYWORDS = (
    "embedding",
    "aqa",
    "imagen",
    "veo",
    "tts",
    "audio",
    "image",
    "robotics",
    "computer-use",
    "deep-research",
)

UNIX_CA_BUNDLE_PATHS = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/cert.pem",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/usr/ssl/certs/ca-bundle.crt",
    "/mingw64/etc/ssl/certs/ca-bundle.crt",
    "/ucrt64/etc/ssl/certs/ca-bundle.crt",
    "/mingw64/ssl/certs/ca-bundle.crt",
    "/ucrt64/ssl/certs/ca-bundle.crt",
    "/usr/local/etc/openssl@3/cert.pem",
    "/usr/local/etc/openssl/cert.pem",
)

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


def _is_retryable_error(exc):
    """Return True if an error justifies trying another Gemini model."""
    msg = str(exc)
    if any(code in msg for code in RETRYABLE_HTTP_CODES):
        return True
    if "timed out" in msg.lower() or "connection error" in msg.lower():
        return True
    return False


def _score_discovered_model(model_name):
    """Sort key prioritizing fast, high-availability Flash/Lite Gemini text models."""
    lower = model_name.lower()
    if "flash-lite-latest" in lower:
        return (0, lower)
    if "flash-latest" in lower:
        return (1, lower)
    if "flash-lite" in lower:
        return (2, lower)
    if "flash" in lower and "preview" not in lower:
        return (3, lower)
    if "flash" in lower:
        return (4, lower)
    if "pro" in lower and "preview" not in lower:
        return (5, lower)
    return (6, lower)


def _is_cert_verify_error(exc):
    """Return True when an exception indicates TLS certificate verification failure."""
    if isinstance(exc, ssl.SSLCertVerificationError):
        return True
    reason = getattr(exc, "reason", None)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return True
    return "CERTIFICATE_VERIFY_FAILED" in str(exc)


def _build_windows_store_context():
    """Build an SSLContext populated from Windows ROOT and CA certificate stores."""
    if not hasattr(ssl, "enum_certificates"):
        return None
    pem_blocks = []
    for store_name in ("ROOT", "CA"):
        try:
            for cert_bytes, encoding, _trust in ssl.enum_certificates(store_name):
                if encoding == "x509_asn":
                    pem_blocks.append(ssl.DER_cert_to_PEM_cert(cert_bytes))
        except OSError:
            continue
    if not pem_blocks:
        return None
    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cadata="\n".join(pem_blocks))
    return ctx


def _build_ssl_contexts():
    """Yield verified SSLContext candidates across default, certifi, Windows, and Unix CA stores."""
    yield ("default", ssl.create_default_context())

    try:
        import certifi  # optional package if installed
        ca_path = certifi.where()
        if ca_path and os.path.isfile(ca_path):
            yield ("certifi", ssl.create_default_context(cafile=ca_path))
    except ImportError:
        pass

    win_ctx = _build_windows_store_context()
    if win_ctx is not None:
        yield ("windows_store", win_ctx)

    for ca_path in UNIX_CA_BUNDLE_PATHS:
        if os.path.isfile(ca_path):
            yield (ca_path, ssl.create_default_context(cafile=ca_path))


class GeminiClient:
    """Lightweight Gemini REST client for SQL generation."""

    def __init__(self, api_key=None, model=None, timeout=60):
        self.api_key = api_key
        self.model = model or DEFAULT_MODEL
        self.timeout = timeout
        self._discovered_models = None
        self._ssl_context = None

    def _ensure_key(self):
        if not self.api_key:
            self.api_key = resolve_api_key(prompt_if_missing=True)
        return self.api_key

    def _open_with_ssl_context(self, req, ssl_ctx):
        with urllib.request.urlopen(req, timeout=self.timeout, context=ssl_ctx) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _request_json(self, url, payload=None):
        api_key = self._ensure_key()
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"x-goog-api-key": api_key}
        if payload is not None:
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(
            url,
            data=data,
            headers=headers,
            method="POST" if payload is not None else "GET",
        )

        contexts = [("cached", self._ssl_context)] if self._ssl_context is not None else list(_build_ssl_contexts())
        last_cert_error = None

        for _label, ssl_ctx in contexts:
            try:
                result = self._open_with_ssl_context(req, ssl_ctx)
                self._ssl_context = ssl_ctx
                return result
            except urllib.error.HTTPError as exc:
                self._ssl_context = ssl_ctx
                err_body = exc.read().decode("utf-8", errors="replace")
                try:
                    err_json = json.loads(err_body)
                    msg = err_json.get("error", {}).get("message", err_body)
                except json.JSONDecodeError:
                    msg = err_body
                raise GeminiClientError(f"HTTP {exc.code}: {msg}") from exc
            except (TimeoutError, socket.timeout) as exc:
                raise GeminiClientError(
                    f"Request timed out after {self.timeout}s."
                ) from exc
            except urllib.error.URLError as exc:
                if _is_cert_verify_error(exc):
                    last_cert_error = exc
                    continue
                raise GeminiClientError(
                    f"Network error contacting Gemini API: {exc.reason}"
                ) from exc
            except (http.client.HTTPException, OSError, json.JSONDecodeError) as exc:
                if _is_cert_verify_error(exc):
                    last_cert_error = exc
                    continue
                raise GeminiClientError(
                    f"Connection error contacting Gemini API: {exc}"
                ) from exc

        raise GeminiClientError(
            "SSL certificate verification failed contacting Gemini API "
            f"({last_cert_error}). Fix by running 'pip install certifi' "
            "(on MSYS2 run 'pacman -S ca-certificates'; on macOS run Python's "
            "'Install Certificates.command'; on Linux/WSL run 'sudo apt install -y ca-certificates')."
        )

    def _post_generate(self, model_name, payload):
        url = f"{API_BASE_URL}/{model_name}:generateContent"
        try:
            return self._request_json(url, payload=payload)
        except GeminiClientError as exc:
            raise GeminiClientError(f"[{model_name}] {exc}") from exc

    def discover_available_models(self):
        """Query Gemini API /v1beta/models to find live generateContent text models."""
        if self._discovered_models is not None:
            return self._discovered_models

        try:
            data = self._request_json(API_BASE_URL, payload=None)
        except GeminiClientError:
            self._discovered_models = []
            return []

        found = []
        for entry in data.get("models") or []:
            if not isinstance(entry, dict):
                continue
            methods = entry.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            raw_name = str(entry.get("name", ""))
            short_name = raw_name.split("/", 1)[-1]
            lower = short_name.lower()
            if not lower.startswith("gemini"):
                continue
            if any(bad in lower for bad in EXCLUDED_MODEL_KEYWORDS):
                continue
            found.append(short_name)

        found.sort(key=_score_discovered_model)
        self._discovered_models = found
        return found

    def _generate_with_fallback(self, payload):
        tried = []
        static_candidates = [self.model] + [m for m in FALLBACK_MODELS if m != self.model]
        last_error = None

        for model_name in static_candidates:
            tried.append(model_name)
            try:
                response = self._post_generate(model_name, payload)
                self.model = model_name
                return _extract_candidate_text(response)
            except GeminiClientError as exc:
                last_error = exc
                if not _is_retryable_error(exc):
                    raise

        # If static defaults were unavailable/overloaded/timed out, query live models.
        for model_name in self.discover_available_models():
            if model_name in tried:
                continue
            if len(tried) >= 8:
                break
            tried.append(model_name)
            try:
                response = self._post_generate(model_name, payload)
                self.model = model_name
                return _extract_candidate_text(response)
            except GeminiClientError as exc:
                last_error = exc
                if not _is_retryable_error(exc):
                    raise

        raise GeminiClientError(
            f"All tried Gemini models failed ({', '.join(tried)}): {last_error}"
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
