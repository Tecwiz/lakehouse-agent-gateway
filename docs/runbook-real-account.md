# Runbook: test the Snowflake backend against a real account

This runs the live tests in `tests/live` against a Snowflake trial, on a Mac. It only needs Snowflake. The full lakehouse run in [streaming-lakehouse-reference](https://github.com/Tecwiz/streaming-lakehouse-reference/blob/main/docs/runbook-real-account.md) includes these same steps as its Stage 2, so if you are doing that run, follow that runbook instead.

Status: **untested**. The commands follow the official documentation listed at the end, and the set-up SQL and backend have offline tests, but the runbook has not yet been run end to end.

## Rules for the run

- Paste each block whole into macOS Terminal. Each one is safe to run again.
- Every check prints `PASS` or `FAIL` and is appended to `~/Documents/Brand-Portfolio/test-logs/gateway-snowflake-<date>.log`.
- Keys and settings live in `~/.gateway-trial` (mode 700, outside iCloud). The teardown block deletes it.
- **Snowflake trial**: 30 days or until the free balance is used, no payment details needed, suspended at the end. Do not add a card or upgrade. Choose **Enterprise** edition (masking policies need it), **AWS**, **Europe (London)**.

## Block 1: tools, offline checks and keys (no account needed)

Put the repository at `~/Documents/Brand-Portfolio/item1/lakehouse-agent-gateway` first.

```bash
setopt interactivecomments 2>/dev/null || true                    # zsh: allow comments when pasting
brew install snowflake-cli python@3.12                             # Snowflake CLI and Python
H="$HOME/.gateway-trial"; mkdir -p "$H" && chmod 700 "$H"          # keys and settings for this run only
LOG="$HOME/Documents/Brand-Portfolio/test-logs/gateway-snowflake-$(date +%F).log"; mkdir -p "$(dirname "$LOG")"
t() { n="$1"; shift; printf '\n=== %s  %s\n' "$(date '+%F %T')" "$n" >> "$LOG"; f="$(mktemp)"; { "$@"; echo $? > "$f"; } 2>&1 | tee -a "$LOG"; if [ "$(cat "$f")" = 0 ]; then echo "PASS  $n" | tee -a "$LOG"; else echo "FAIL  $n" | tee -a "$LOG"; fi; rm -f "$f"; }
cd "$HOME/Documents/Brand-Portfolio/item1/lakehouse-agent-gateway" && { [ -d .venv ] || python3.12 -m venv .venv; } && . .venv/bin/activate
t "install" pip install -q -e ".[dev,snowflake]"
t "ruff" ruff check .
t "ruff format" ruff format --check .
t "unit tests" pytest -q
t "evals on DuckDB" python evals/run_evals.py --answers gold
for k in kev gateway; do [ -f "$H/$k.p8" ] || openssl genrsa 2048 2>/dev/null | openssl pkcs8 -topk8 -inform PEM -out "$H/$k.p8" -nocrypt; openssl rsa -in "$H/$k.p8" -pubout -out "$H/$k.pub" 2>/dev/null; chmod 600 "$H/$k.p8"; done   # your key and the service user's key
deactivate; grep '^FAIL' "$LOG" || echo "No failures. Ready for the Snowflake sign-up."
```

## Block 2: Snowflake (after sign-up)

Have your account identifier (`ORGNAME-ACCOUNTNAME`, from the account menu in Snowsight) and user name ready. The block copies an `ALTER USER` statement with your public key: paste it into a Snowsight worksheet, run it, then press Return.

```bash
setopt interactivecomments 2>/dev/null || true
H="$HOME/.gateway-trial"; LOG="$(ls -t "$HOME"/Documents/Brand-Portfolio/test-logs/gateway-snowflake-*.log | head -1)"
t() { n="$1"; shift; printf '\n=== %s  %s\n' "$(date '+%F %T')" "$n" >> "$LOG"; f="$(mktemp)"; { "$@"; echo $? > "$f"; } 2>&1 | tee -a "$LOG"; if [ "$(cat "$f")" = 0 ]; then echo "PASS  $n" | tee -a "$LOG"; else echo "FAIL  $n" | tee -a "$LOG"; fi; rm -f "$f"; }
snowc() { snow --config-file "$H/snow-config.toml" "$@"; }         # Snowflake CLI with its own config file
printf 'Snowflake account identifier: '; read -r SNOWFLAKE_ACCOUNT; printf 'Snowflake user name: '; read -r SNOWFLAKE_USER; export SNOWFLAKE_ACCOUNT
printf "ALTER USER %s SET RSA_PUBLIC_KEY='%s';\n" "$SNOWFLAKE_USER" "$(grep -v -- '-----' "$H/kev.pub" | tr -d '\n')" | pbcopy
printf 'Paste into Snowsight, run it, then press Return: '; read -r _
touch "$H/snow-config.toml" && chmod 600 "$H/snow-config.toml"
snowc connection list | grep -q gateway-trial || snowc connection add --connection-name gateway-trial --account "$SNOWFLAKE_ACCOUNT" --user "$SNOWFLAKE_USER" --authenticator SNOWFLAKE_JWT --private-key-file "$H/kev.p8" --role ACCOUNTADMIN --no-interactive
t "key-pair connection" snowc connection test -c gateway-trial
cd "$HOME/Documents/Brand-Portfolio/item1/lakehouse-agent-gateway" && . .venv/bin/activate
python -m lakehouse_gateway.snowflake_setup --config gateway.snowflake.yaml > "$H/setup.sql"   # roles, warehouse, sample data, masking, service user
t "Snowflake set-up" snowc sql -c gateway-trial --enable-templating STANDARD -f "$H/setup.sql" -D "admin_user=$SNOWFLAKE_USER" -D "gateway_public_key=$(grep -v -- '-----' "$H/gateway.pub" | tr -d '\n')"
export GATEWAY_SNOWFLAKE_USER=GATEWAY_AGENT GATEWAY_SNOWFLAKE_PRIVATE_KEY_PATH="$H/gateway.p8" GATEWAY_LIVE_SNOWFLAKE=1
t "live tests" pytest -v tests/live
t "evals on Snowflake" python evals/run_evals.py --answers gold --config gateway.snowflake.yaml
deactivate; grep '^FAIL' "$LOG" || echo "No failures. Send the log."
```

## Block 3: teardown

```bash
setopt interactivecomments 2>/dev/null || true
H="$HOME/.gateway-trial"
cd "$HOME/Documents/Brand-Portfolio/item1/lakehouse-agent-gateway" && . .venv/bin/activate
python -m lakehouse_gateway.snowflake_setup --config gateway.snowflake.yaml --teardown > "$H/teardown.sql"   # drops user, database, warehouse and roles
snow --config-file "$H/snow-config.toml" sql -c gateway-trial -f "$H/teardown.sql"
deactivate; rm -rf "$H"                                                                                   # delete keys and settings
```

The trial account is suspended at the end of the trial. With no card on file, nothing is charged.

## Pages checked (December 2026)

Snowflake: [Trial accounts](https://docs.snowflake.com/en/user-guide/admin-trial-account), [Installing Snowflake CLI](https://docs.snowflake.com/en/developer-guide/snowflake-cli/installation/installation), [snow connection add](https://docs.snowflake.com/en/developer-guide/snowflake-cli/command-reference/connection-commands/add-connection), [Executing SQL statements](https://docs.snowflake.com/en/developer-guide/snowflake-cli/sql/execute-sql), [Key-pair authentication](https://docs.snowflake.com/en/user-guide/key-pair-auth), [Column-level security](https://docs.snowflake.com/en/user-guide/security-column-intro).
