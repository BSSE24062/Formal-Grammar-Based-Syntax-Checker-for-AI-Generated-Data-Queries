"""Persistent JSON query history logger stored in src/query_history.json."""

from datetime import datetime, timezone
import json
import os

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_HISTORY_PATH = os.path.join(SRC_DIR, "query_history.json")


def load_history(history_path=DEFAULT_HISTORY_PATH):
    """Load all saved query history records from JSON.

    Returns an empty list if the history file does not exist yet or is empty.
    """
    if not os.path.isfile(history_path):
        return []

    with open(history_path, "r", encoding="utf-8") as fh:
        content = fh.read().strip()
        if not content:
            return []
        data = json.loads(content)

    if not isinstance(data, list):
        raise ValueError(f"Expected JSON array in {history_path}")
    return data


def save_history(records, history_path=DEFAULT_HISTORY_PATH):
    """Write query history records to disk as formatted JSON."""
    os.makedirs(os.path.dirname(os.path.abspath(history_path)), exist_ok=True)
    with open(history_path, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def append_query_record(
    sql,
    accepted,
    reason,
    source,
    prompt="",
    tokens=None,
    history_path=DEFAULT_HISTORY_PATH,
):
    """Append a single evaluated SQL query record to the history JSON file."""
    records = load_history(history_path)
    token_list = tokens if tokens is not None else []

    record = {
        "id": len(records) + 1,
        "timestamp": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "source": source,
        "prompt": prompt,
        "sql": sql,
        "status": "Accepted" if accepted else "Rejected",
        "reason": reason,
        "token_count": len(token_list),
        "tokens": [
            {"type": tok[0], "value": tok[1], "position": tok[2]}
            for tok in token_list
        ],
    }
    records.append(record)
    save_history(records, history_path)
    return record


def clear_history(history_path=DEFAULT_HISTORY_PATH):
    """Clear all records in the query history file."""
    save_history([], history_path)
