# HL7 library for Python

python-hl7 parses, builds and sends HL7 v2.x messages. It supports the
maintained versions of Python (currently 3.11 through 3.15) and has no runtime
dependencies.

## Project structure

```
hl7/          library code; the public API is exported from hl7/__init__.py
hl7/mllp/     asyncio MLLP streams and server
tests/        unittest suite
docs/         Sphinx docs (reStructuredText), run through doctest
```

`docs/contribute.rst` is the human-facing version of this file. Keep the two
consistent when changing workflow rules.

## Setup

[uv](https://docs.astral.sh/uv/) manages the environment:

```bash
make init
```

`uv.lock` is committed, and `pyproject.toml` sets a two-day cooldown
(`exclude-newer`) for new package versions. Don't add or bump dependencies
unless the task calls for it.

## Testing

We aim for a high level of test coverage, primarily through unit tests.

- Whenever you fix a bug, add a test that fails without the fix.
- Use `unittest.mock` only for things that are otherwise hard to test. When
  patching, prefer `autospec=True`.
- The Sphinx docs are run through doctest, not for coverage but to keep the
  documentation accurate. Examples in `docs/*.rst` must run.

```bash
# quick: the unit tests on the current Python
uv run python -m unittest discover -t . -s tests

# full: tox for every supported Python version, plus the docs build and doctests
make tests
```

Run `make tests` before opening a pull request.

## Lint and style

```bash
make format   # ruff format
make lint     # ruff check, and ruff format --check
```

- ruff with its default rule set and an 88-character line length. Commits
  should be free of warnings.
- Follow the style of the surrounding code.
- Loggers are named with `logging.getLogger(__name__)`.

## Documentation

- New or changed public API needs docs: a docstring, an entry in
  `docs/api.rst` if it's new, and a doctested example where it helps.
- Mark new API with `.. versionadded:: x.y.z` and behaviour changes with
  `.. versionchanged:: x.y.z`, using the version being developed (the
  `version` in `pyproject.toml`, without `.devN`).

## Changelog

Don't edit `docs/changelog.rst` in feature or fix pull requests. Every PR
would add a line at the same place and conflict with every other open PR. The
changelog is written in the release pull request, from the commits since the
last release.

That makes the pull request title and description the record of the change.
Pull requests are squash merged, and the description becomes the commit
message, so:

- Write the title as a conventional commit: `fix(util): ...`,
  `feat(mllp): ...`, `docs: ...`, `chore: ...`.
- In the description, say what changes for users of the library, and any
  compatibility concerns. End with `Closes #N` when there is an issue.
- Keep tool metadata out of the description, since it ends up in the git
  history: no attribution comments (`<!-- ... -->`), "Requested by" lines, or
  links to private sessions or project threads. Saying that AI was used is
  welcome.

## Commits and pull requests

- Work on a branch, not `main`.

## Releases

Releases follow `docs/contribute.rst`: a release pull request sets the version
and writes the changelog, then a GitHub release publishes to PyPI through
trusted publishing. Don't create tags or releases, or upload to PyPI.

## Security

- HL7 messages carry patient data. Use only synthetic data in tests, docs and
  examples.
- Don't put message content in log lines, exception messages or ACK error text
  unless the caller asked for it; these end up in logs on both sides.
- Treat received messages as untrusted input: bound sizes and fail cleanly on
  malformed data.

## Reference

- [HL7 v2 definitions](https://hl7-definition.caristix.com/v2/)
