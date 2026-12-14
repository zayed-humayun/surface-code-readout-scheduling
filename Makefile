# Reproduce everything: make all   (about 10 minutes on 4 cores)
#
#   make model    deadlines, worst-case gaps, scheduling checks, ALAP check (Python + Stim)
#   make lint     Verilator -Wall lint of 24 configurations
#   make verify   RTL vs reference model on Verilator and Icarus Verilog
#   make synth    iCE40 synthesis + place and route, UltraScale+ synthesis
#   make gate     post-synthesis iCE40 netlists vs reference model (after synth)
#   make figures  results/fig_gap.png, results/fig_cost.png

PY ?= python3
SHELL := /bin/bash
.SHELLFLAGS := -eo pipefail -c

.PHONY: all model lint verify synth gate figures clean

all: model lint verify synth gate figures

model:
	$(PY) model/schedule.py | tee results/deadlines.txt
	$(PY) model/sweep.py
	$(PY) model/check_alap.py | tee results/alap_check.txt

lint:
	for n in 8 24 48; do for u in 1 2 3 4; do for p in 0 1; do \
	  verilator --lint-only -Wall -Irtl rtl/fb_top.sv --top-module fb_top \
	    -GN_ANC=$$n -GN_UNITS=$$u -GPROGRAMMABLE=$$p; \
	done; done; done
	@echo "lint: 24 configurations clean"

verify:
	$(PY) model/verify.py | tee results/verify.txt

synth:
	$(PY) synth/synth.py

gate:
	$(PY) synth/gate_check.py | tee results/gate_check.txt

figures:
	$(PY) model/figures.py

clean:
	rm -rf build
