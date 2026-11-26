PY = .venv/bin/python

.PHONY: film setup validate narration keyframes music assemble test

film: setup validate narration keyframes music assemble

setup: .venv/.installed

.venv/.installed: requirements.txt
	python3 -m venv .venv
	$(PY) -m pip install -q -r requirements.txt
	touch $@

validate: setup
	$(PY) pipeline/validate.py

narration: setup
	$(PY) pipeline/narration.py

keyframes: setup
	$(PY) pipeline/reference_sheet.py
	$(PY) pipeline/keyframes.py

music: setup
	$(PY) pipeline/music.py

assemble: setup
	$(PY) pipeline/assemble.py

test: setup
	$(PY) -m unittest discover -s tests
