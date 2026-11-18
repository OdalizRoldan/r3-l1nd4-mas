# Research and GitHub workflow

Use English for new code, comments, documentation, commits, PR titles and PR descriptions. Preserve historical research artifacts and records unless a separately scoped change explicitly revises them; identify translations and corrections rather than silently changing evidence.

Work from a feature branch and use a reviewable PR for each concern; do not push directly to `main`. Start with the relevant spec and task record, document decisions, inspect the complete diff, run appropriate available checks, and state observed results and unrun checks. PR descriptions should include SPEC/TASK, WHAT, WHY, HOW TO TEST, RISKS and AI USED; add screenshots for visible UI changes. Keep dependent PRs explicitly stacked and merge in order after review. Do not claim approval, acceptance or a release before it occurs.

Preserve frozen datasets, prompts, model configuration, raw results and graph snapshots. Record versions, provenance, run conditions, costs where applicable, limitations and deviations; separate historical observations from newly executed checks. Preregister or specify a revised protocol before generating new comparison results. Do not infer causation or generalization beyond what the experimental design supports.

The `Offline checks` workflow runs on pull requests and pushes to `main`: it installs locked dependencies, compiles the Python sources and validates both system profiles. It does not run live graph operations, model calls, or the research evaluation.
