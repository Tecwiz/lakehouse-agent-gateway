# Working rules for AI assistants in this repository

This project was built with agentic AI tools working under these rules.

## Never

- Weaken the SQL guard, the engine lock-down or masking to make a test pass.
- Add a tool that writes data, sends data anywhere or reaches the network.
- Put credentials, account names or real personal data in any file. Sample data is fictional.
- Commit or push without being asked.

## Always

- Add a test for every new guard rule, and a hostile example for every new tool.
- Run `ruff check .`, `ruff format --check .` and `pytest` after changes and report the results.
- Record a new or changed design decision in `docs/adr`.
- Mark anything not tested against a real system as untested in the README.

## Style

Plain British English, short sentences, no marketing language.
