# experiments/v2/results

Statistics of the v2 evaluation (spec 008 RCE-050), written by `agent_v2.stats.compare`
(schema `rce050-stats/1`, documented in `agent_v2/README.md`, section "Statistics
(RCE-050)"). Every file carries its inputs (run directories, registry, analysis code) with
sha256 and the commit; the macros of RDS-070 are generated from these files and the run
records, never typed by hand.

- `dev/`: development only. Tuning runs of RCE-011 on the dev split (RE2-OB rep 1, 30
  cases), used to check the pipeline. They are not evaluation results and are never cited
  as such; p-values in them support no claim.
- Test-split results are written only after the preregistration tag
  (`v2.0-redesign-prereg`) and with `--allow-test`, which is recorded in the file.

Development files (regenerate with the commands below; output is byte-identical for the
same inputs and parameters):

```bash
R=experiments/v2/runs; O=experiments/v2/results/dev
uv run python -m agent_v2.stats.compare $R/tune-5-A2-gptoss $R/tune-5-A4-gptoss \
    --out $O/dev_tune5_a2_vs_a4.json --md-out $O/dev_tune5_a2_vs_a4.md
uv run python -m agent_v2.stats.compare $R/tune-4-A1-gptoss $R/tune-4-A2-gptoss \
    --out $O/dev_tune4_a2_vs_a1.json --md-out $O/dev_tune4_a2_vs_a1.md
uv run python -m agent_v2.stats.compare $R/tune-4-A1-gptoss $R/tune-4-A2-gptoss \
    $R/tune-4b-A1-gptoss $R/tune-4b-A2-gptoss \
    --out $O/dev_tune4_4b_a2_vs_a1_2reps.json --md-out $O/dev_tune4_4b_a2_vs_a1_2reps.md
```
