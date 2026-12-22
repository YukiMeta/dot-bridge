# PR integration policy

## Goal

Fast integration for maintainers and collaborators, without giving an untrusted PR authority over the owner's private bridge.

## Borrowed design principles, independently implemented

[Qwen Code: PR lifecycle automation](https://github.com/QwenLM/qwen-code/blob/main/docs/design/2026-12-04-pr-lifecycle-automation.md) separates lifecycle authorization, verification, review, and cancellation and rechecks the current PR head. [Qwen Code: merge actions](https://github.com/QwenLM/qwen-code/blob/main/docs/design/2026-12-15-web-shell-session-pr-merge.zh-CN.md) binds a merge request to an exact head SHA, repository, PR, identity and approved method. Qwen Code is Apache-2.0; this repository remains MIT. We implement the concepts independently; no Qwen source is copied.

## First-stage workflow

1. Open PR -> run read-only CI on an isolated GitHub-hosted runner, no production credentials, no private bridge access.
2. Analyze the diff, changes to permissions/workflows, dependency/license changes, logs and personal information. A PR author cannot approve their own changes as an independent reviewer.
3. Trusted maintainer reviews the precise head SHA. New commits invalidate stale review; conflicting branches must be updated and checked again.
4. Once required checks pass and review is cleared, use GitHub native squash/auto-merge if the repo rules permit it. Never force bypass, never auto-merge unknown external code solely because AI approves it.
5. Verify the merged commit and keep deployment separate: merging public code must not restart or update the existing personal WeChat production service.

## Repository settings still to enable and verify

- Default branch rules: PR required, at least one maintainer approval for contributions, dismiss stale approvals and require latest-push approval; required PR checks; no force-push/deletion; no admin bypass for ordinary operations.
- Enable native auto-merge only after protection exists and a sandbox PR validates the required status checks. A maintainer can authorize auto-merge for a specific PR while checks are pending.
- Never use a privileged `pull_request_target` job to check out or execute fork content. Any future privileged metadata-only workflow must use the default branch, least permissions, validated actor access, current head SHA, and no evaluation of PR-supplied shell or instructions.
- Keep personal configuration in local private storage. Never publish credentials or per-owner agent rules.

This document is the target operating model. A hosted CI run, branch rules, native auto-merge, and production rollout are different stages and must be verified separately.
