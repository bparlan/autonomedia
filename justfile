# Convenience commands for the minimal system

default:
	@echo "Run 'just help' for available commands"

help:
	@echo "Available commands:"
	@echo "  just init-db     # Initialize database tables"
	@echo "  just create-idea TOPIC CONTENT "PLATFORMS"    # Create a new idea"
	@echo "  just approve ID PLATFORM [true|false]    # Approve an idea for a platform"
	@echo "  just post-one-shot ID "PLATFORMS"    # Post idea once to platforms"
	@echo "  just run-scheduler   # Start the background scheduler (runs forever)"
	@echo "  just test-one-shot  # Run integration tests"
	@echo "  just serve          # Start the web server and dashboard"
	@echo "  just test-e2e     # Run Playwright use-case E2E suite (self-contained)"

init-db:
	@uv run python -c "from src.autonomedia.core.database import init_db; init_db()"

create-idea:
	@uv run python -c "from src.autonomedia.core.database import store_idea; store_idea('Test Topic', 'Test Content base', ['mastodon'])"

approve:
	@uv run python -c "from src.autonomedia.core.database import set_verification; set_verification('test-id', 'mastodon', True)"

post-one-shot:
	@uv run python -m src.autonomedia.run_manual --idea-id test-id --platforms mastodon

run-scheduler:
	@uv run python -m src.autonomedia.scheduler

test-one-shot:
	@uv run pytest src/autonomedia/tests/test_one_shot.py -v

serve:
	@uv run python -m src.autonomedia.web.main

test-e2e:
	@uv run playwright install chromium
	@uv run python -m pytest tests/e2e/use_cases -v
# Scope compliance gate: ensure modified files are within declared scope
graph-scope-check scope:
	@if [ -z "{{scope}}" ]; then echo 'Usage: just graph-scope-check file1.py,src/dir/'; exit 1; fi
	@python3 ~/devcode/aef/agent/skills/graph-context/bin/verify-scope.py --scope="{{scope}}" --graph-path=.omp/graph/autonomedia.lbug --graph

# Static checks: lint + typecheck
check:
	@uv run ruff check src/
	@uv run mypy

# Static Validity Gate: verify test collection without execution
test-collect path:
	@uv run python -m pytest --collect-only -q {{path}}
test-file path:
	@uv run python -m pytest {{path}} -q

# Full foundation gate: static checks + graph scope check
gate scope:
	@just check
	@just test-collect "{{scope}}"
	@just graph-scope-check "{{scope}}"

# Single-Test Mutation Oracle Pass (mutmut for pure Python)
mutate test_path source_path:
	@if [ -z "{{test_path}}" ] || [ -z "{{source_path}}" ]; then echo 'Usage: just mutate <test_path> <source_path>'; exit 1; fi
	@uv run mutmut run --paths-to-mutate "{{source_path}}" --tests-dir "{{test_path}}"
