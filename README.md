# RepoLens AI

RepoLens AI indexes a local source repository, retrieves relevant code, and
answers developer questions with file and line citations. It uses only Python's
standard library. An OpenAI-compatible chat-completions API can be configured
for generated answers; without credentials, RepoLens returns the relevant
retrieved excerpts directly.

## Requirements

Python 3.10 or later. No third-party packages are required.

## Quick start

Run commands from the repository root (or pass `--repository /path/to/project`):

```sh
python -m repolens.cli index
python -m repolens.cli search "where is authentication handled?"
python -m repolens.cli ask "How are access tokens verified?"
python -m repolens.cli serve
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) to use the local web
interface. Indexing skips common generated/dependency directories, binary files,
and files larger than 1 MB. The SQLite index is stored in `.repolens/` inside
the target repository.

To enable generated answers with an OpenAI-compatible provider, set:

```sh
export REPOLENS_API_KEY="your-api-key"
# Optional; defaults to OpenAI's API endpoint and gpt-4o-mini.
export REPOLENS_BASE_URL="https://api.openai.com/v1"
export REPOLENS_MODEL="gpt-4o-mini"
```

Keep the server bound to localhost unless you provide appropriate network
access controls. Source excerpts are sent to the configured model provider
when generated answers are enabled.

## Tests

```sh
python -m unittest discover -s tests -v
```
