# Repository indexing

Phase 6 adds bounded source indexing for a user's own public GitHub repository submissions.

## API workflow

1. Sign in and submit a canonical public repository URL:
   `POST /api/v1/repositories/analyze`

   Example JSON:
   ```json
   {"url":"https://github.com/OWNER/REPOSITORY"}
   ```

2. Note the returned repository submission ID. Start indexing:
   `POST /api/v1/repositories/{submission_id}/index`

3. Inspect the indexed files and commit:
   `GET /api/v1/repositories/{submission_id}/index`

4. Search indexed source text:
   `GET /api/v1/repositories/{submission_id}/search?q=authentication`

All four endpoints require a valid signed-in session. The submission and its index must belong to the current user. Another user receives a not-found response even if they know the numeric ID.

## What is indexed

The scanner verifies repository metadata and the latest commit through GitHub's public REST API, then streams a bounded ZIP archive from GitHub's codeload host. This avoids making one unauthenticated API request per source file. It records the actual commit SHA, file paths, language labels, byte sizes, Git blob-compatible SHA-1 identifiers and overlapping text chunks. Supported source/configuration formats include Python, JavaScript/TypeScript, JSON, YAML, TOML, Markdown, HTML/CSS, SQL, Go, Rust, Java, C/C++, C#, PHP, Ruby, Vue and Svelte.

The initial search endpoint performs lexical substring matching in stored chunks. It is not an embedding/vector search engine and does not yet answer natural-language questions about the repository.

## Safety and current limits

- Public repositories only; the Super Admin's primary GitHub token and global/private repository catalog are not used.
- Maximum 20 MiB compressed archive, 10,000 archive entries, 100 source files, 256 KiB per file, 8 MiB total source bytes and 2,000 chunks per index.
- Vendor/build/cache directories, lockfiles, binary files, environment files, common key files and likely secret directories are skipped.
- Common credential assignments, GitHub tokens, AWS access keys and PEM private-key blocks are redacted before text is stored. Secret detection is heuristic and cannot guarantee every credential is found; do not publish secrets in public repositories.
- Source code is never executed by the API.
- Indexing currently runs synchronously in the API request. Background workers, incremental refreshes, embeddings, semantic search, and per-user private-repository OAuth are not included in this phase.

## Database

Apply migrations before starting the backend:

```sh
cd backend
alembic upgrade head
```

The new `repository_indexes`, `repository_files` and `repository_chunks` tables have owner IDs, owner-scoped API filters and PostgreSQL ENABLE/FORCE RLS policies.
