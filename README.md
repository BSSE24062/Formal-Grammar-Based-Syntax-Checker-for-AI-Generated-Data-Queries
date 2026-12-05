# Formal-Grammar-Based-Syntax-Checker-for-AI-Generated-Data-Queries

**Group:** Group_09  |  **Course:** Theory of Automata

**Members:** Zakkiullah Baig (BSSE24062), Hamza Salman (BSSE24017)

## Description

A Python program uses a finite-automata tokenizer and a parser to validate AI-generated SQL SELECT queries without crashing on bad input. It supports the 6 core clauses with column lists (or *) and optional WHERE clauses containing comparisons, AND, OR, and brackets, while rejecting unsupported syntax like JOIN or INSERT. The tool outputs either Accepted or Rejected along with the specific error reason and character position.

## Folder Structure

```
Group_09_Code/
├── README.md
├── requirements.txt
├── src/
│   └── main.py
├── tests/
├── samples/
└── diagrams/
    └── grammar.txt
```


## Requirements

- Python 3.8 or newer
- Install libraries: `pip install -r requirements.txt`
  The project uses standard python library

## How to Run

```bash
python src/main.py
```

## How to Run the Tests

```bash
python -m unittest discover tests
```