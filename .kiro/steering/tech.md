# Tech Stack

## Language & Runtime
- Python 3.10+
- No virtual environment tooling enforced (plain pip)

## Dependencies
- `pandas >= 2.0.0` — DataFrame processing, CSV I/O, chunked reading
- `hypothesis >= 6.0.0` — Property-based testing
- `pytest >= 7.0.0` — Test runner

Install: `pip install -r requirements.txt`

## Code Style
- Type hints used throughout (`from __future__ import annotations`)
- Dataclasses for configuration and result types
- Docstrings on all public classes and methods
- `logging` module for warnings/errors (no print statements in library code)
- snake_case for all Python identifiers
- Modules are small and focused — one component per file

## Common Commands

### Run the tool
```bash
python reconcile.py --source data/dbo_workers.csv --target data/gold_workers.csv --join-key worker_id
```

### Run all tests
```bash
pytest
```

### Run unit tests only
```bash
pytest tests/ -k "not test_property"
```

### Run property-based tests only
```bash
pytest tests/ -k "test_property"
```

### Run a specific test file
```bash
pytest tests/test_normalizer.py -v
```

## Testing Approach
- Unit tests: specific examples and edge cases per component
- Property-based tests (Hypothesis): correctness properties validated across randomized inputs
- Custom Hypothesis strategies defined in `tests/strategies.py`
- Shared fixtures in `tests/conftest.py`
- Test files follow `test_<module>.py` naming for unit tests
- Property test files follow `test_property_<module>.py` naming
- ~188 total tests (unit + property-based)
