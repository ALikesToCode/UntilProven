# Format-Preserving Key Rename (`rename_key`)

Add a format-preserving `rename_key(old_key, new_key)` method to `Container` in `tomlkit/container.py` (inherited by `TOMLDocument`) and to `AbstractTable` in `tomlkit/items.py` (inherited by `Table` and `InlineTable`).

## Rules

1. **Key argument validation**: `old_key` and `new_key` must each be a `str` or a single-segment `Key` (`SingleKey`). Passing a multi-segment `DottedKey` (`key.is_multi()`) raises `ValueError`. Passing an argument that is neither `str` nor `Key` raises `TypeError`.
2. **Missing key check**: If `old_key` is not present in the container or table, raise `NonExistentKey` (from `tomlkit.exceptions`) without modifying state. Run this check before the self-rename check so renaming a missing key to itself still raises `NonExistentKey`.
3. **Self-rename no-op**: If `old_key` exists and has the same logical key string as `new_key`, return `self` without modifying key formatting, separator spacing, quoting style, trivia, or container state.
4. **Collision check**: If `new_key` already exists in the container or table and differs from `old_key`, raise `KeyAlreadyPresent` (from `tomlkit.exceptions`) without modifying state.
5. **In-place position and trivia preservation**: Renaming mutates the container or table in place and returns `self`. The renamed entry keeps its exact position in serialized TOML output (`dumps(doc)`) and in mapping iteration order (`list(doc.keys())`, `list(table.keys())`). The associated value item object, leading indentation, inline comment, `comment_ws`, and trailing trivia stay unchanged.
6. **Separator and whitespace preservation for `str` keys**: When `new_key` is passed as a `str`, preserve the stored key's `sep` (such as `" = "`, `"= "`, `"=  "`, `"="`) and any leading or trailing horizontal whitespace (`" "` or `"\t"`) around the key token in `old_key._original`. For example, `foo  =  1` becomes `bar  =  1`, `foo=1` becomes `bar=1`, and `[ old ]` becomes `[ new ]`.
7. **Quoting style preservation for `str` keys**: When `new_key` is passed as a `str`, preserve the stored key's `KeyType` whenever valid for `new_key`:
   - `KeyType.Bare`: keep `KeyType.Bare` if `new_key` is a non-empty valid TOML bare key (ASCII letters, digits, `-`, `_`); otherwise fall back to `KeyType.Basic` (double-quoted with standard TOML escaping).
   - `KeyType.Literal`: keep `KeyType.Literal` (single-quoted) if `new_key` contains no character forbidden in a TOML single-line literal string (no `'` and no control characters other than `\t`); otherwise fall back to `KeyType.Basic`.
   - `KeyType.Basic`: keep `KeyType.Basic`.
8. **Explicit `SingleKey` argument**: When `new_key` is passed as a `SingleKey` instance, use its quoting style, `_original`, and `sep` as given, while preserving `_dotted` when the existing stored key was a dotted super-table key.
9. **Tables, arrays of tables, inline tables, and out-of-order tables**:
   - When renaming a `Table` or `AoT` entry, update its `name` to the new logical key string, recursively invalidate `display_name` on nested tables/elements so headers render with the new prefix (`[old]` and `[old.sub]` render as `[new]` and `[new.sub]`; `[[old]]` renders as `[[new]]`), and keep `_map`, `_table_keys`, `_out_of_order_keys`, and the underlying `dict` mapping consistent.
   - When renaming an out-of-order table split across multiple body slots (such as `[old.a] ... [other] ... [old.b]`), update every fragment in place so each section header updates (`[new.a]` and `[new.b]`) without reordering or merging sections.
   - On `InlineTable`, renaming preserves entry order, braces, commas, and surrounding spacing.

## Verification

Run the visible test suite offline with:

```bash
PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q --ignore=tests/test_toml_tests.py
```
