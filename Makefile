# Snap — run `make help`.

ROOT      := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
PY        := $(ROOT)/.venv/bin/python
MAIN      := $(ROOT)/main.py
AUTOSTART := $(HOME)/.config/autostart/snap.desktop
CONFIG    := $(or $(XDG_CONFIG_HOME),$(HOME)/.config)/snap/config.toml
LOG       := $(or $(XDG_STATE_HOME),$(HOME)/.local/state)/snap/snap.log

.DEFAULT_GOAL := help
.PHONY: help install uninstall restart config logs test pep8-test

help: ## Show this help
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

install: ## Dependencies, Ctrl+Shift+1–5 shortcuts, start at login, and start now
	@for p in ffmpeg xdg-user-dir notify-send gsettings pactl; do \
		command -v $$p >/dev/null || echo "warning: $$p not found"; done
	@test -x $(PY) || python3 -m venv $(ROOT)/.venv
	@$(PY) -m pip install -q -r $(ROOT)/requirements.txt
	@$(PY) $(MAIN) install-shortcuts
	@mkdir -p $(dir $(AUTOSTART))
	@printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Snap' 'NoDisplay=true' \
		'Exec=$(PY) $(MAIN)' 'X-GNOME-Autostart-enabled=true' > $(AUTOSTART)
	@$(MAKE) --no-print-directory restart

uninstall: ## Stop Snap, remove shortcuts and autostart (keeps screenshots and config)
	@-$(PY) $(MAIN) quit
	@$(PY) $(MAIN) uninstall-shortcuts
	@rm -f $(AUTOSTART)

restart: ## (Re)start the daemon — after changing code or config
	@-$(PY) $(MAIN) quit; sleep 0.5
	@setsid $(PY) $(MAIN) >/dev/null 2>&1 < /dev/null &
	@echo "Snap started"

config: ## Create ~/.config/snap/config.toml from the defaults (never overwrites)
	@mkdir -p $(dir $(CONFIG))
	@test -e $(CONFIG) && echo "$(CONFIG) already exists" || \
		(cp $(ROOT)/config/default.toml $(CONFIG) && echo "Created $(CONFIG)")

logs: ## Follow the log
	@tail -n 50 -f $(LOG)

test: pep8-test ## Lint, check PEP 8 and run the tests
	@$(PY) -m pyflakes $(ROOT)/*.py $(ROOT)/tests/*.py
	@$(PY) -m pytest -q $(ROOT)/tests

pep8-test: ## Check PEP 8 only (max 99 characters per line)
	@$(PY) -m pycodestyle --max-line-length=99 $(ROOT)/*.py $(ROOT)/tests/*.py && echo "PEP 8: OK"
