# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Headings track the Venv Recipes generator since its rename. Each entry identifies
the affected manager versions separately. Tools installed by a manager have
their own upstream versions.

## [Unreleased]

### Added

- Run `<distribution> clean` to preview the space selected for removal,
  what stays in the environment and known files that need manual review.
  The existing `<distribution>-clean` command still works.
- Go and rclone report changes to selected project, configuration and log
  files. Lean remembers Lake project locations so you can find outputs
  before deleting the environment.
- Each package guide walks through the first launch, version selection,
  offline use, verification and cleanup.

### Changed

- The four 0.4.1 managers use `ansi-footer` 0.9.0. Python 3.9 remains
  the minimum supported version for the managers.

### Fixed

- Pressing Ctrl+C in a manager or the generator exits with status 130
  without a Python traceback. Repeat an interrupted manager download to
  reuse the partial archive when the server supports resuming it.
- Cleanup now shares the installation lock, even while the first install
  is still creating its private directory.
- `list` reports a missing archive digest in the release metadata. A separate
  checksum list may still supply it when you run `info` or `use`.
- `check` reports an invalid SDK receipt when the file count is missing.
- Extraction stops before installation if a file copied for an archive
  link differs from the original archive member.
- Editing a returned JSON release or exported settings leaves later
  lookups and recipe exports unchanged.
- Lake leaves previously inaccessible and shared project files alone
  when access or hard links change during a build.

### Security

- Destructive options require their full spelling. Abbreviations such as
  `remove VERSION --a` can no longer trigger a deletion.

## [0.11.0] - 2026-12-24

### Added

- The four 0.3.0 managers show download, checksum, extraction and file
  verification progress on interactive terminals. Set
  `VENV_RECIPES_PROGRESS=plain` for text or `off` for silence.

### Changed

- The managers now depend on `ansi-footer`. Include its dependencies when
  preparing an offline installation.

## [0.10.0] - 2026-12-22

### Changed

- The 0.2.0 catalog uses one portable manager wheel per tool. Each manager
  downloads the selected build from the upstream project.

### Removed

- The generator no longer builds platform wheels with embedded binaries.
  Update older recipes to declare a version manager.

## [0.9.0] - 2026-12-22

### Added

- `venv-gh`, `venv-go` and `venv-rclone` 0.1.0 bring version selection,
  verified downloads and offline reuse to GitHub CLI, Go and rclone.

## [0.8.0] - 2026-12-22

### Added

- `venv-lean4` 0.1.0 installs Lean and Lake on first use. Retry the same
  command after an interruption to reuse the partial download.
- Save an inventory outside a virtual environment and check it later for
  changed, missing or unexpected files.

### Changed

- The project became Venv Recipes. The new `venv-` package names identify
  managers that keep tool installations in a virtual environment.

[Unreleased]: https://github.com/Kerrigan29a/venv-recipes/compare/5f35bb0...HEAD
[0.11.0]: https://github.com/Kerrigan29a/venv-recipes/compare/9b724bc...5f35bb0
[0.10.0]: https://github.com/Kerrigan29a/venv-recipes/compare/71525c1...9b724bc
[0.9.0]: https://github.com/Kerrigan29a/venv-recipes/compare/1d37a7e...71525c1
[0.8.0]: https://github.com/Kerrigan29a/venv-recipes/compare/2d6e7ff...1d37a7e
