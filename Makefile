run:
	python main.py

install:
	pip install -r requirements.txt

install-dev:
	pip install -r dev-requirements.txt

docker-build:
	docker buildx build --platform linux/amd64 -t discord_music_bot:latest .

docker-run-manually:  docker-build
	docker run --platform linux/amd64 --name DiscordMusicBot --env-file .env -d discord_music_bot:latest

docker-run-compose:
	docker compose up -d

docker-stop:
	docker stop $$(docker ps -aq --filter ancestor=discord_music_bot:latest) || true

docker-rm:
	docker rm $$(docker ps -aq --filter ancestor=discord_music_bot:latest) || true

docker-rmi:
	docker rmi discord_music_bot:latest || true

docker-clean: docker-stop docker-rm docker-rmi

tests:
	python -m coverage erase
	python -m coverage run -m pytest -v -c configs/pytest.ini
	python -m coverage report | tee docs/coverage-report.txt

# Will run normally only after tests run
tests-build-cov-report: tests
	python -m coverage report | tee docs/coverage-report.txt

sec-bandit:
	bandit -c configs/bandit.yml -r . -f txt \
          --severity-level high --confidence-level high \
          | tee docs/bandit-report.txt

lint:
	mypy . --config-file configs/mypy.ini -v > docs/mypy-report-verbose.txt 2>&1

	printf '\nChecked files by mypy:\n'
	sed -n "s/.*BuildSource(path='\([^']*\)'.*/\1/p" docs/mypy-report-verbose.txt \
	| sort -u | tee docs/mypy-files.txt

typecheck:
	ruff check .
	black --check .

format:
	ruff check . --select I --fix
	black .

black-diff:
	black --diff .

# Cleaning
clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -f coverage.xml coverage.json .coverage

.PHONY: tests ci

ci: tests
	make sec-bandit
	make typecheck
	make lint
	make docker-build
	make docker-clean