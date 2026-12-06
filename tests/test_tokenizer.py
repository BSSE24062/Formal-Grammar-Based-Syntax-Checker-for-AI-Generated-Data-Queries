"""
Comprehensive unit tests for the DFA tokenizer, JSON query history logger,
and Gemini LLM client (mocked HTTP) so `python -m unittest discover tests`
verifies both the parser and tokenizer subsystems together.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.history import append_query_record, clear_history, load_history
from src.llm_client import (
    GeminiClient,
    GeminiClientError,
    clean_sql_output,
    load_dotenv_key,
)
from src.main import evaluate_and_record
from src.parser_base import QuerySyntaxError
from src.tokenizer import KEYWORDS, tokenize, tokenize_with_trace


class _FakeHTTPResponse:
    def __init__(self, payload):
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestTokenizerValidCases(unittest.TestCase):
    """Valid lexical inputs covering every token type, operator, and boundary."""

    def test_01_all_keywords_recognized_case_insensitively(self):
        for kw in sorted(KEYWORDS):
            with self.subTest(keyword=kw):
                tokens = tokenize(kw.lower())
                self.assertEqual(tokens[0], (kw, kw.lower(), 0))
                self.assertEqual(tokens[1], ("EOF", "", len(kw)))

    def test_02_identifiers_sharing_keyword_prefixes_stay_id(self):
        tokens = tokenize("selected order_by count1 from_table true_value null_count")
        self.assertEqual(
            [t[0] for t in tokens],
            ["ID", "ID", "ID", "ID", "ID", "ID", "EOF"],
        )

    def test_03_all_operators_and_symbols(self):
        sql = "(*,;) = > < >= <= != <>"
        tokens = tokenize(sql)
        self.assertEqual(
            [(t[0], t[1]) for t in tokens],
            [
                ("(", "("),
                ("*", "*"),
                (",", ","),
                (";", ";"),
                (")", ")"),
                ("OP", "="),
                ("OP", ">"),
                ("OP", "<"),
                ("OP", ">="),
                ("OP", "<="),
                ("OP", "!="),
                ("OP", "<>"),
                ("EOF", ""),
            ],
        )

    def test_04_numbers_integers_decimals_and_negatives(self):
        tokens = tokenize("0 42 -5 3.14 -0.75")
        self.assertEqual(
            tokens,
            [
                ("NUMBER", "0", 0),
                ("NUMBER", "42", 2),
                ("NUMBER", "-5", 5),
                ("NUMBER", "3.14", 8),
                ("NUMBER", "-0.75", 13),
                ("EOF", "", 18),
            ],
        )

    def test_05_strings_and_empty_string_with_exact_positions(self):
        tokens = tokenize("'' 'hello world' 'CS-101'")
        self.assertEqual(
            tokens,
            [
                ("STRING", "''", 0),
                ("STRING", "'hello world'", 3),
                ("STRING", "'CS-101'", 17),
                ("EOF", "", 25),
            ],
        )

    def test_06_adjacent_tokens_without_spaces(self):
        tokens = tokenize("COUNT(*),AVG(score)>=3.5;")
        self.assertEqual(
            [(t[0], t[1]) for t in tokens],
            [
                ("COUNT", "COUNT"),
                ("(", "("),
                ("*", "*"),
                (")", ")"),
                (",", ","),
                ("AVG", "AVG"),
                ("(", "("),
                ("ID", "score"),
                (")", ")"),
                ("OP", ">="),
                ("NUMBER", "3.5"),
                (";", ";"),
                ("EOF", ""),
            ],
        )

    def test_07_whitespace_tabs_newlines_and_empty(self):
        self.assertEqual(tokenize(""), [("EOF", "", 0)])
        self.assertEqual(tokenize("  \t\n\r  "), [("EOF", "", 7)])

    def test_08_dfa_trace_matches_emitted_tokens(self):
        tokens, trace = tokenize_with_trace("SELECT name FROM users WHERE id != 10;")
        self.assertEqual(len(trace), len(tokens) - 1)
        self.assertEqual(tokens[-1], ("EOF", "", 38))


class TestTokenizerInvalidCases(unittest.TestCase):
    """Lexical failures that must raise QuerySyntaxError."""

    def assert_lexical_error(self, bad_sql):
        with self.assertRaises(QuerySyntaxError):
            tokenize(bad_sql)

    def test_01_unterminated_string(self):
        self.assert_lexical_error("SELECT * FROM users WHERE name = 'Ali;")

    def test_02_standalone_bang(self):
        self.assert_lexical_error("SELECT * FROM users WHERE active ! TRUE;")

    def test_03_standalone_minus(self):
        self.assert_lexical_error("SELECT * FROM users WHERE price - 5 > 0;")

    def test_04_trailing_dot_in_number(self):
        self.assert_lexical_error("SELECT * FROM users WHERE cgpa = 3.;")

    def test_05_leading_dot_in_number(self):
        self.assert_lexical_error("SELECT * FROM users WHERE cgpa = .5;")

    def test_06_table_dot_column_unsupported(self):
        self.assert_lexical_error("SELECT students.name FROM students;")

    def test_07_double_quoted_string_rejected(self):
        self.assert_lexical_error('SELECT * FROM users WHERE role = "admin";')

    def test_08_unknown_symbols_rejected(self):
        for symbol in ("@", "#", "$", "+", "/", "%", "^", "~"):
            with self.subTest(symbol=symbol):
                self.assert_lexical_error(f"SELECT * FROM users WHERE a {symbol} 1;")

    def test_09_non_string_input_rejected(self):
        self.assert_lexical_error(None)
        self.assert_lexical_error(123)


class TestLLMClientAndHistory(unittest.TestCase):
    """Unit tests for query history persistence and GeminiClient (mocked network)."""

    def test_01_history_lifecycle_and_evaluate_and_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            hist_path = os.path.join(tmp, "query_history.json")
            self.assertEqual(load_history(hist_path), [])

            rec_valid = evaluate_and_record(
                "SELECT name FROM students WHERE cgpa >= 3.0;",
                source="manual",
                prompt="valid test",
                history_path=hist_path,
            )
            rec_invalid = evaluate_and_record(
                "SELECT * FROM students JOIN grades;",
                source="gemini_batch_invalid",
                prompt="invalid join test",
                history_path=hist_path,
            )
            rec_lex_err = evaluate_and_record(
                "SELECT * FROM students WHERE name = 'unclosed;",
                source="gemini_batch_invalid",
                prompt="lexical error test",
                history_path=hist_path,
            )

            self.assertEqual(rec_valid["id"], 1)
            self.assertEqual(rec_valid["status"], "Accepted")
            self.assertEqual(rec_invalid["id"], 2)
            self.assertEqual(rec_invalid["status"], "Rejected")
            self.assertEqual(rec_lex_err["id"], 3)
            self.assertEqual(rec_lex_err["status"], "Rejected")
            self.assertIn("Unterminated string", rec_lex_err["reason"])

            loaded = load_history(hist_path)
            self.assertEqual(len(loaded), 3)
            clear_history(hist_path)
            self.assertEqual(load_history(hist_path), [])

    def test_02_clean_sql_output_strips_markdown_fences(self):
        self.assertEqual(
            clean_sql_output("```sql\nSELECT * FROM users;\n```"),
            "SELECT * FROM users;",
        )
        self.assertEqual(
            clean_sql_output("  SELECT id FROM items;  "),
            "SELECT id FROM items;",
        )

    def test_03_dotenv_key_loaded(self):
        key = load_dotenv_key()
        self.assertTrue(key is None or len(key) > 0)

    def test_04_gemini_generate_sql_and_batch_mocked(self):
        client = GeminiClient(api_key="test-key", model="gemini-2.5-flash")
        nl_payload = {
            "candidates": [
                {"content": {"parts": [{"text": "```sql\nSELECT * FROM students;\n```"}]}}
            ]
        }
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(nl_payload)):
            sql = client.generate_sql_from_prompt("show all students")
        self.assertEqual(sql, "SELECT * FROM students;")

        batch_payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    [
                                        {"description": "ok", "sql": "SELECT id FROM users;"},
                                        {"description": "bad", "sql": "SELECT SUM(*) FROM users;"},
                                    ]
                                )
                            }
                        ]
                    }
                }
            ]
        }
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(batch_payload)):
            batch = client.generate_test_queries(mode="mixed", count=2)
        self.assertEqual(len(batch), 2)
        self.assertEqual(batch[0]["sql"], "SELECT id FROM users;")

    def test_05_gemini_404_fallback_and_auth_error(self):
        client = GeminiClient(api_key="test-key", model="bad-model")
        http_404 = urllib.error.HTTPError(
            "https://example.com", 404, "Not Found", {}, io.BytesIO(b'{"error":{"message":"missing"}}')
        )
        ok_payload = {
            "candidates": [{"content": {"parts": [{"text": "SELECT * FROM users;"}]}}]
        }
        with patch("urllib.request.urlopen", side_effect=[http_404, _FakeHTTPResponse(ok_payload)]):
            self.assertEqual(client.generate_sql_from_prompt("all users"), "SELECT * FROM users;")

        http_403 = urllib.error.HTTPError(
            "https://example.com", 403, "Forbidden", {}, io.BytesIO(b'{"error":{"message":"invalid key"}}')
        )
        with patch("urllib.request.urlopen", side_effect=http_403):
            with self.assertRaises(GeminiClientError):
                client.generate_sql_from_prompt("all users")

    def test_06_gemini_503_and_timeout_fallback_without_crash(self):
        client = GeminiClient(api_key="test-key", model="gemini-flash-lite-latest")
        http_503 = urllib.error.HTTPError(
            "https://example.com", 503, "Service Unavailable", {}, io.BytesIO(b'{"error":{"message":"high demand"}}')
        )
        ok_payload = {
            "candidates": [{"content": {"parts": [{"text": "SELECT * FROM customers;"}]}}]
        }
        with patch(
            "urllib.request.urlopen",
            side_effect=[http_503, TimeoutError("The read operation timed out"), _FakeHTTPResponse(ok_payload)],
        ):
            sql = client.generate_sql_from_prompt("all customers")
        self.assertEqual(sql, "SELECT * FROM customers;")

        # When all attempts time out and discovery yields nothing, raise GeminiClientError cleanly
        client_fail = GeminiClient(api_key="test-key", model="gemini-flash-lite-latest")
        with patch("urllib.request.urlopen", side_effect=TimeoutError("The read operation timed out")):
            with self.assertRaises(GeminiClientError):
                client_fail.generate_sql_from_prompt("all customers")

    def test_07_gemini_live_model_discovery_fallback(self):
        client = GeminiClient(api_key="test-key", model="custom-missing")
        http_404 = urllib.error.HTTPError(
            "https://example.com", 404, "Not Found", {}, io.BytesIO(b'{"error":{"message":"missing"}}')
        )
        models_list_payload = {
            "models": [
                {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
                {"name": "models/gemini-3.8-flash-live-custom", "supportedGenerationMethods": ["generateContent"]},
            ]
        }
        ok_payload = {
            "candidates": [{"content": {"parts": [{"text": "SELECT id FROM users;"}]}}]
        }
        # 7 static candidates (custom-missing + 6 FALLBACK_MODELS) all 404 -> discover models -> succeed
        side_effects = [http_404] * 7 + [_FakeHTTPResponse(models_list_payload), _FakeHTTPResponse(ok_payload)]
        with patch("urllib.request.urlopen", side_effect=side_effects):
            sql = client.generate_sql_from_prompt("get user ids")
        self.assertEqual(sql, "SELECT id FROM users;")
        self.assertEqual(client.model, "gemini-3.8-flash-live-custom")

    def test_08_ssl_certificate_fallback_and_clear_error(self):
        import ssl

        client = GeminiClient(api_key="test-key", model="gemini-flash-lite-latest")
        cert_err = urllib.error.URLError(
            ssl.SSLCertVerificationError("[SSL: CERTIFICATE_VERIFY_FAILED] unable to get local issuer certificate")
        )
        ok_payload = {
            "candidates": [{"content": {"parts": [{"text": "SELECT * FROM students;"}]}}]
        }
        fake_contexts = [("default", object()), ("windows_store", object())]
        with patch("src.llm_client._build_ssl_contexts", return_value=fake_contexts):
            with patch("urllib.request.urlopen", side_effect=[cert_err, _FakeHTTPResponse(ok_payload)]):
                sql = client.generate_sql_from_prompt("all students")
        self.assertEqual(sql, "SELECT * FROM students;")
        self.assertIs(client._ssl_context, fake_contexts[1][1])

        client_fail = GeminiClient(api_key="test-key", model="gemini-flash-lite-latest")
        with patch("src.llm_client._build_ssl_contexts", return_value=fake_contexts):
            with patch("urllib.request.urlopen", side_effect=[cert_err, cert_err]):
                with self.assertRaises(GeminiClientError) as ctx:
                    client_fail.generate_sql_from_prompt("all students")
        self.assertIn("SSL certificate verification failed", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
