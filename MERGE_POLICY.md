# PR integration policy

## Goal

Fast integration for maintainers and collaborators, without giving an untrusted PR authority over the owner's private bridge.

## Borrowed design principles, independently implemented

[Qwen Code: PR lifecycle automation](https://github.com/QwenLM/qwen-code/blob/main/docs/design/2026-12-04-pr-lifecycle-automation.md) separates lifecycle authorization, verification, review, and cancellation and rechecks the current PR head. [Qwen Code: merge actions](https://github.com/QwenLM/qwen-code/blob/main/docs/design/2026-12-15-web-shell-session-pr-merge.zh-CN.md) binds a merge request to an exact head SHA, repository, PR, identity and approved method. Qwen Code is Apache-2.0; the current edition of this repository follows its own licensing terms in COMMERCIAL_LICENSE.md. We implement the concepts independently; no Qwen source is copied.

## First-stage workflow

1. Open PR -> run read-only CI on an isolated GitHub-hosted runner, no production credentials, no private bridge access.
2. Analyze the diff, changes to permissions/workflows, dependency/license changes, logs and personal information. A PR author cannot approve their own changes as an independent reviewer.
3. Trusted maintainer reviews the precise head SHA. New commits invalidate stale review; conflicting branches must be updated and checked again.
4. Once required checks pass and review is cleared, use GitHub native squash/auto-merge if the repo rules permit it. Never force bypass, never auto-merge unknown external code solely because AI approves it.
5. Verify the merged commit and keep deployment separate: merging public code must not restart or update the existing personal WeChat production service.

## Repository settings and next verification

- The bootstrap PR #1 passed hosted prototype CI and was merged. The main branch now requires a PR, the successful Prototype tests check on the current branch, up-to-date code, and no bypass, force-push or deletion.
- For one-maintainer bootstrap, independent-review requirement is procedural, not enforced by GitHub. Do not merge unknown external contributions without review; when a second maintainer is available, enable required independent approval, stale-approval dismissal, and approval of the latest push.
- GitHub native auto-merge is enabled. A maintainer can authorize it for a specific PR while checks are pending; do not set it indiscriminately. A documentation-only PR #2 verified the native auto-merge path after CI passed.
- Never use a privileged `pull_request_target` job to check out or execute fork content. Any future privileged metadata-only workflow must use the default branch, least permissions, validated actor access, current head SHA, and no evaluation of PR-supplied shell or instructions.
- Keep personal configuration in local private storage. Never publish credentials or per-owner agent rules.

This document describes the first-stage operating model. Hosted CI and branch settings are verified; native auto-merge has also been verified on documentation PRs. Production deployment is a separate acceptance stage.
