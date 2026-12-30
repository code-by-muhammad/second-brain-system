# Contributing

Problems, questions and corrections are welcome in the [issues](https://github.com/code-by-muhammad/second-brain-system/issues). Report a vulnerability in private, as [SECURITY.md](SECURITY.md#report-a-vulnerability) describes.

## Report a problem

Give the version (`brain_cli.py health` shows it), the system, what you did, what you expected and what you saw. Add the output of the setup command with `--check`. Leave out note text, project names, tokens and files from the runtime folder: issues are public.

## Send a change

Open an issue first for anything larger than a small fix, so that we agree on the goal before you write code.

1. Prepare the checkout with `uv sync --locked --python 3.12`.
2. Write a test that fails without your change. Tests use made-up names and notes, never real ones.
3. Run the tests. They work in a folder of their own and do not touch an installed Second Brain.

   ```text
   uv run --locked python -B -m pytest -q -p no:cacheprovider -p pytest_asyncio.plugin -p no:faulthandler
   ```

4. Stage your files and run `python build_release.py`. It writes the SHA256 of every file to `release-manifest.json`, and CI refuses a checkout in which one does not match. When you change a file that a `security-exceptions*.json` file lists, update its hash there too.
5. Write commit messages as [Conventional Commits](https://www.conventionalcommits.org/): `fix(search): ...`, at most 72 characters in the first line.

A change is merged when CI passes on Windows, macOS and Linux and the exact commit has been reviewed.

## Rules for the code

- The notes belong to their owner. No code path may delete a note, or rewrite one that a person wrote.
- Never overwrite a settings or instruction file that somebody edited. Keep it and report it.
- The service listens on `127.0.0.1` only. Nothing sends note text anywhere, except the Git sync and the wiki compiler that the owner turned on.
- An error message gives a reason and the next step, without the text of a note.
- No new dependency without a reason in the pull request.
