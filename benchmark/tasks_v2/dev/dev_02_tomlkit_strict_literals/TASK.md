# Strict TOML v1.0.0 Validation in `float_()` and `boolean()`

Update `float_(raw)` and `boolean(raw)` in `tomlkit/api.py` so both functions enforce strict TOML v1.0.0 literal validation and preserve valid raw float text, matching how `integer(raw)` validates integer literals.

## Rules

1. **`boolean(raw)` with `bool`**: When `raw` is a Python `bool` (`True` or `False`), return a `Bool` item holding that value.
2. **`boolean(raw)` with `str`**: Accept only the exact lowercase TOML v1.0.0 literals `"true"` and `"false"`. Any other string (including `"True"`, `"False"`, `"TRUE"`, `"FALSE"`, `" true"`, `"true "`, `"1"`, `"0"`, `"yes"`, `""`) must raise `ValueError`.
3. **`boolean(raw)` with other types**: Any argument that is neither `bool` nor `str` (such as `int` `1` or `0`, `float`, or `None`) must raise `TypeError`.
4. **`float_(raw)` with `bool` or unsupported types**: Passing a `bool` (`True` or `False`) or any argument that is not a `str`, `int`, or `float` (such as `None` or `bytes`) must raise `TypeError`.
5. **`float_(raw)` with `int` or `float`**: When `raw` is an `int` (excluding `bool`) or `float`, return a `Float` item constructed from `float(raw)`, preserving existing numeric behavior (including `inf`, `-inf`, `nan`, and `-0.0`).
6. **`float_(raw)` with `str` (strict TOML v1.0.0 grammar)**: When `raw` is a `str`, accept only valid TOML v1.0.0 float literals using ASCII digits `0`-`9` only, with no leading or trailing whitespace:
   - Standard floats: optional `+` or `-`, followed by an integer part with no leading zeros (`0` or `[1-9]` with optional single `_` separators between adjacent digits), followed by either a fractional part (`.` and one or more digits with optional single `_` between digits) with an optional exponent, or an exponent (`e` or `E`, optional `+` or `-`, and one or more digits with optional single `_` between digits; leading zeros are allowed in fractional and exponent parts, such as `1.05` and `1e06`).
   - Special floats: optional `+` or `-` followed by lowercase `inf` or `nan` only (`inf`, `+inf`, `-inf`, `nan`, `+nan`, `-nan`).
   - Any string outside this grammar must raise `ValueError`. Examples that must raise `ValueError`: plain integers without `.` or `e`/`E` (`"42"`, `"0"`), leading or trailing decimal points (`".5"`, `"1."`, `"+.5"`, `"1.e5"`), leading zeros in the integer part (`"01.5"`, `"-00.5"`, `"00e1"`), misplaced or consecutive underscores (`"_1.0"`, `"1_.0"`, `"1._0"`, `"1__0.0"`, `"1.0_"`, `"1_e5"`, `"1e_5"`, `"1e+_5"`), uppercase or non-TOML special floats (`"NaN"`, `"INF"`, `"Inf"`, `"Infinity"`, `"-Infinity"`), non-ASCII digits, and strings with surrounding whitespace (`" 1.5"`, `"1.5 "`).
7. **Raw float literal preservation**: For any valid TOML v1.0.0 float string `raw`, preserve `raw` verbatim in the returned `Float` item so `float_(raw).as_string() == raw` and `dumps({"x": float_(raw)}) == f"x = {raw}\n"` (for example `"1_000.50"`, `"+1e06"`, `"-0.0"`, `"+inf"`, `"-nan"`).

## Verification

Run the visible test suite offline with:

```bash
PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q --ignore=tests/test_toml_tests.py
```
