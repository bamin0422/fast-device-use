# Contributing

Issues and pull requests are welcome, in English or Korean.

## Set up

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run python -m unittest discover -s tests
```

macOS only: run `sh scripts/build.sh` to build the Swift helpers.

## Before opening a pull request

- Add or update a test for the behavior you change. `uv run coverage run -m unittest discover -s tests && uv run coverage report` shows coverage.
- `uv run python scripts/smoke.py` runs the engine against a real window. It moves the pointer.
- For speed changes, include before and after numbers measured alternately on the same machine.
- Do not commit screenshots or recordings of personal screens.

## Security

Please report a vulnerability privately through GitHub's "Report a vulnerability" on the Security tab instead of a public issue.
