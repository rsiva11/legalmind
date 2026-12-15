# Windows PowerShell can run manage.py directly; GNU Make is optional.
PYTHON ?= python
MODE ?= external
WAIT_TIMEOUT ?= 600
TAIL ?= 80

.DEFAULT_GOAL := help
.PHONY: help init-env init-monitoring check up stop status logs follow verify

help:
	@$(PYTHON) manage.py --help

init-env:
	@$(PYTHON) manage.py init-env

init-monitoring:
	@$(PYTHON) manage.py init-monitoring --mode $(MODE)

check:
	@$(PYTHON) manage.py check --mode $(MODE)

up:
	@$(PYTHON) manage.py up --mode $(MODE) --wait-timeout $(WAIT_TIMEOUT)

stop:
	@$(PYTHON) manage.py stop --mode $(MODE)

status:
	@$(PYTHON) manage.py status --mode $(MODE)

logs:
	@$(PYTHON) manage.py logs --mode $(MODE) --tail $(TAIL)

follow:
	@$(PYTHON) manage.py logs --mode $(MODE) --tail $(TAIL) --follow

verify:
	@$(PYTHON) manage.py verify --mode $(MODE)
