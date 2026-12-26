# AGENTS.md

Guide for coding agents working in this repo. `README.md` is the user-facing doc (written in Chinese); keep the two in sync.

## What this is

A source-only repo for one Hex customization: the `zh-cleanup-ollama` transform, which cleans Chinese dictation with a local Ollama model. Hex itself, model weights, and Hex's app data are not here. The installed copies (`~/.config/hex/hex.config.ts`, `~/Library/Application Support/hex/`) are outputs of `install.sh` — never edit them as the source of truth.

## Layout

| File | Role |
| --- | --- |
| `hex.config.ts` | Transform definition: CJK/length gate, cleanup prompt with `<transcript>` delimiter & few-shot examples, Ollama request, artifact stripping, response validation, timeout. |
| `install.sh` | macOS installer/updater for the current user: copy config, rewrite trust hash, add transform to Global mode. |
| `tests/eval.py` | Python 3 stdlib unit test & live Ollama regression/boundary evaluator (parses constants directly from `hex.config.ts`). |
| `tests/cases.json` | Curated regression & boundary test cases (gate, Mandarin, Cantonese, code-mix, preservation, anti-execution / prompt injection). |
| `README.md` | Setup, verification, and modification instructions. |

There is no `package.json` or build step. Run `python3 tests/eval.py --unit` offline and `python3 tests/eval.py` against local Ollama.

## Commands

```sh
./install.sh                 # install config, trust hash, and Global-mode transform
./install.sh --with-model    # also start Ollama and pull qwen3.5:4b if missing

python3 tests/eval.py --unit # offline unit tests for gate, wrapping, and validators
python3 tests/eval.py        # live regression & boundary eval against local Ollama

hex commands check           # load the installed config and report what it registers / errors
hex settings get dictation_processing.default_mode --json
hex status --json
(cd ~/.config/hex && npx -y -p typescript tsc)   # typecheck the installed copy
```

`./install.sh` mutates the live user setup (config, trust file, Hex settings), so run it only when the task calls for installing or updating it. `hex commands check` reads `~/.config/hex`, not this repo, so run `./install.sh` first after editing. For a live check, dictate Chinese in Hex and confirm the cleaned text is pasted.

## Invariants in `hex.config.ts`

- **Local only.** The single network call is `POST http://127.0.0.1:11434/api/chat` (Ollama). Do not add other hosts or telemetry; the installer's trust file approves this config's `fetch`.
- **CJK gate.** `CJK = /[\u3400-\u9fff\uf900-\ufaff]/`; text without CJK is returned unchanged. Keep that early return before any request.
- **Fixed request shape.** Model `qwen3.5:4b`, `stream: false`, `think: false`, `options.temperature: 0`; transform timeout 60000 ms (Hex's maximum).
- **Prompt contract.** Remove fillers, stutters, meaningless repetitions, and self-corrections; add punctuation; fix only clear homophone typos. Preserve Cantonese wording and colloquial tone, use simplified Chinese, keep English words / identifiers / commands / proper nouns / numbers verbatim, never summarize, and never answer or execute the dictated text. Don't weaken these rules.
- **Fail loudly.** Throw on HTTP failure, an empty answer, or an implausibly long answer so Hex falls back to the original text. Never catch errors and return input or a suspect answer as if it were cleaned.
- **Hex runtime, not Node.** Hex runs this in embedded QuickJS with TypeScript types erased: allowed imports are `@hex/commands`, `node:child_process`, `node:util`, and relative files only. No npm packages, enums, namespaces, constructor parameter properties, or `import x = require()`. Keep it a single file unless you also make the installer's trust hash cover relative imports (currently it hashes only `hex.config.ts`).
- **ID coupling.** The `transformations` key `zh-cleanup-ollama` must match `TRANSFORM_ID` in `install.sh` and the id stored in Hex settings. Do not take a built-in id (`lowercase`, `spongebob-case`, `no-trailing-punctuation`).

## Installer contract (`install.sh`)

- macOS only, requires `hex` and `python3`; rebuilds fine when re-run (idempotent).
- Copies `hex.config.ts` to `~/.config/hex/hex.config.ts` with mode 600, first backing up a differing existing file to `hex.config.ts.bak.<timestamp>`.
- Writes `~/Library/Application Support/hex/transform-trust.json` as `{"approved":"<hash>"}` where hash is exactly `sha256("hex.config.ts\0" + file bytes + "\0")` (see the `shasum` pipeline). Any config edit changes the hash; re-running the installer is how approval is renewed — no manual Allow click.
- Settings merge: read `dictation_processing.default_mode`, append the transform id to its `transformations` array if missing, and write back that same mode value with only that array changed. Do not duplicate the id or touch other settings.
- `--with-model` starts Ollama only if needed and pulls `qwen3.5:4b` only when missing.
- Only bash, macOS/coreutils tools, `python3` stdlib, `hex`, `curl`, and `ollama`. Don't add dependency installs.
- When changing the transform id, model, or timeout: update the config, `TRANSFORM_ID` / `MODEL` in `install.sh`, the prompt and description strings, and `README.md` together.

## Do not commit

- `~/.config/hex/hex.d.ts`, `~/.config/hex/tsconfig.json`, and the generated `~/.config/hex/AGENTS.md`. `hex commands init` writes or refreshes these; the repo-root `AGENTS.md` (this file) is a separate project guide, not that generated file.
- Hex app data (`~/Library/Application Support/hex/settings.json`, trust file, history), the Hex app, and Ollama model weights.

## Notes

- README and installer messages are in Chinese; keep that language for user-facing text. Code comments in `hex.config.ts` are English.
- Update `README.md` whenever behavior, setup, or limitations change.
- Per-app dictation modes replace Global's transformations; if one is added, include `zh-cleanup-ollama` there too.
- Ollama must be running; otherwise the transform fails and Hex pastes the uncleaned transcript. The config does not depend on Apple Intelligence cleanup, which is unavailable on this Mac (`deviceNotEligible`).
