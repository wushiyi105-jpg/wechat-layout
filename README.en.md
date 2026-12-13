# WeChat article layout

Turn a WeChat Official Account draft into pasteable HTML and check every number in it.

- Core model task: build a real layout from the author's draft and verify its facts
- Deliverable: pasteable layout HTML (inline styles, no scripts, no external assets)
- The program owns block splitting, word counts, numeric sentences, risky terms and the number whitelist
- The model owns section grouping and HTML, title/digest rewriting, and per-claim verdicts
- Hard rules: body text is kept verbatim; numbers are copied; a "supported" verdict must be backed by a source that really contains those numbers

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

export WECHAT_LAYOUT_MODEL_BASE_URL=http://127.0.0.1:8000/v1
export WECHAT_LAYOUT_MODEL_API_KEY=test-key
export WECHAT_LAYOUT_MODEL_NAME=test-model

python -m wechat_layout run --input examples/wechat-layout-case.json
python -m wechat_layout export --report-id WL-XXXXXXXXXXXX --out paste.html
uvicorn wechat_layout.iface.web:app --reload
```

Without model configuration, `run` exits 3 and `POST /reports` returns 503. The tool never pretends a rule pass is a model result.

## Sample (synthetic)

The bundled case is a 12-block warehouse article:

- 346 words over 418 characters, split into 12 blocks (3 headings, 6 paragraphs, 1 quote, 1 list of 3 items, 1 figure caption)
- 8 numeric claims, 5 covered by a source, 3 awaiting records
- 2 risky terms ("最", "第一") with explicit handling
- the model groups them into 7 sections and produces about 3.7 KB of HTML
- all 20 gates pass, `report_id=WL-600B0EA4E624`

## Commands

`intake`, `run`, `show`, `export`, `revise`, `confirm`, `history`, `doctor`.

Exit codes: 2 invalid input, 3 missing model config, 4 timeout/unreachable, 5 invalid output or gate failure, 6 edit rejected or already confirmed, 7 unknown id, 8 tampered digest.

## Web

`GET /`, `POST /intake`, `GET/POST /reports`, `GET /reports/{id}`, `/page`, `/sheet`, `/html`, `POST /reports/{id}/edits`, `/confirm`, `GET /sample`, `GET /healthz`.

## Gates

Twenty checks cover structure, block coverage, verbatim text, claim verdicts, term handling, title/digest limits, provenance, tone, quality and the numeric whitelist. See `docs/AI_CAPABILITIES.md`.

## Boundaries

- Python 3.10+; no real keys in the repo.
- Local checks are lint, compile and a synthetic HTTP smoke run; the project test suite runs in remote CI on 3.10 and 3.12.
- Sample data is synthetic; production use needs an authorized draft and source versions.

## Author

Nathaniel Brooks · GitHub @wushiyi105-jpg · MiltonWouters@outlook.com
