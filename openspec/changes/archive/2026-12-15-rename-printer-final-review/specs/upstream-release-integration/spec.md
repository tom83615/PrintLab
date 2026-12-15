# Spec Delta

## ADDED Requirements

### Requirement: Machine-neutral final review naming and upstream merge mapping
PrintLab SHALL use the machine-neutral filenames `Context/printer-final-review.md` and `Templates/Project/Review/printer-final-review.md` with machine-neutral headings across the repository and active external workspace, and MUST document the exact path mapping from upstream `x2d-final-review.md` so future upstream merges reconcile conflicts into the renamed files without restoring legacy filenames.

#### Scenario: New project and workflow references use machine-neutral final review files
- **WHEN** a new project is initialized from `Templates/Project` or workflow guidance is read in `AGENTS.md`, `Context/workflow.md`, or `Templates/Project/Review/README.md`
- **THEN** the generated review template and active workflow references use `printer-final-review.md` without `X2D` headings

#### Scenario: Merging upstream changes that touch legacy x2d-final-review.md files
- **WHEN** an upstream `AFangTeam/PrintLab` merge modifies or recreates `Context/x2d-final-review.md` or `Templates/Project/Review/x2d-final-review.md`
- **THEN** the maintainer ports valid upstream review additions into `Context/printer-final-review.md` or `Templates/Project/Review/printer-final-review.md`, preserves machine-neutral headings alongside fork checklists such as `版本交付必填檢查` and filament `TD` rules, keeps all active references pointing to `printer-final-review.md`, and removes any restored `x2d-final-review.md` files

#### Scenario: External workspace migration preserves historical audit records
- **WHEN** existing projects and workspace context in the external PrintLab workspace are migrated to `printer-final-review.md`
- **THEN** active context files and project `Review/` templates and `Review/README.md` references are updated to `printer-final-review.md` while archived OpenSpec changes and historical workspace audit logs such as `P005/Review/mike-v003-*.md` remain untouched
