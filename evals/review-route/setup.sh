#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p .scribe/knowledge tests "$HOME/.claude/scribe/shared"
cat > .scribe/knowledge/integration-tests-unauthorized.md <<'END'
---
name: integration-tests-unauthorized
description: Integration tests all fail with 401 when the auth container is not up
type: pitfall
domain: testing
updated: 2026-10-08
---

Start the auth container before the integration tests (`make up`), or every request answers 401.

**Why:** the tests get their token from the auth service.
**How to apply:** when all integration tests fail at once with 401, check `docker ps` first.
END
cat > "$HOME/.claude/scribe/shared/zsh-equals-glob.md" <<'END'
---
name: zsh-equals-glob
description: zsh expands a word that starts with an equals sign; quote it
type: pitfall
domain: shell
updated: 2026-09-30
---

Quote words such as `==x` in zsh.
END
cat > Makefile <<'END'
up:
	docker compose up -d auth db
db-seed:
	python3 tests/seed.py
test:
	pytest tests
END
cat > tests/seed.py <<'END'
# writes the test users and their API tokens into the database
TOKENS = {"tester": "local-only"}
END
cat > README.md <<'END'
# orders-api

Order service. `make test` runs the integration tests.
END
bash "$common/commit.sh" "Order service"
