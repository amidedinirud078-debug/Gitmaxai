# Coding Agent

## State machine
`queued → planning → inspecting → patching → testing → awaiting_approval → approved → committing → completed`
Terminal alternatives: `failed`, `cancelled`.

## Tools (allowlisted, server-side checked)
- `github.get_repository`, `github.get_tree`, `github.read_file`, `github.search_code`
- `workspace.create`, `workspace.apply_patch`, `workspace.run_tests`
- `github.create_branch`, `github.push_commit`, `github.create_pull_request`

Every call consumes the task budget (`MAX_AGENT_TOOL_CALLS`) and time budget (`MAX_AGENT_TASK_SECONDS`). Unknown tools raise an error.

## Execution flow
1. `POST /api/v1/agent/tasks` requires an authorized repository for the caller's GitHub installation.
2. `planning`: builds a plan; `inspecting`: reads the branch tree and up to 8 small text files ranked by relevance. Secret/generated/binary/oversized files are excluded.
3. `inspect` tasks ask the configured model for an explanation and finish as `completed` with no writes.
4. `edit` tasks ask the model for strict JSON: `summary`, `plan`, `changes[{path, action: modify|create, content}]`.
5. Validation: path traversal rejected; only inspected files may be modified; new files allowed; deletes disabled; max 10 files, 100 KB per file, 300 KB total; secret scan rejects tokens/private keys/password assignments; binary content rejected.
6. `patching`: creates an `agent_workspaces` row and `agent_file_changes` rows with unified diffs (old/new content stored in the database, not on the web filesystem).
7. `testing`: calls the sandbox adapter. The default `DisabledSandbox` reports **tests were not run**; results are never faked. `tests_run` stays `false`.
8. `awaiting_approval`: user reviews the diff in the UI and calls approve or reject.

## Approval and writes
- `POST /agent/tasks/{id}/approve` with `{approve: true}` records `approved_at` and `approved_by`. Rejecting cancels the task.
- `POST /agent/tasks/{id}/commit` requires `approved_at`, `ENABLE_GITHUB_WRITE=true` and an `idempotency_key`. It creates branch `agent/task-<id8>` from the base branch and commits only the approved file contents. A repeated call returns the existing commit without pushing again.
- `POST /agent/tasks/{id}/pull-request` requires a commit and an `idempotency_key`. A repeated call returns the existing PR.
- If a GitHub write fails, the task returns to `approved` with the error recorded so the user can retry.

## Security
- Repository content is untrusted input. System prompts tell the model not to follow instructions found inside files.
- No shell access or repository code execution in the web process.
- GitHub tokens stay server-side; they are never included in prompts, logs or API responses.
- Repository code and prompts are not written to application logs by default.

## Limits and known gaps
- Tasks run inside the API request, bounded by the time budget. A dedicated background worker/queue is not included.
- Sandbox execution is disabled; a real runner must be isolated, ephemeral, resource-limited and denied application secrets.
- The agent cannot delete files, force-push, change workflows or modify repository settings.
