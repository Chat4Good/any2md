# OKF compatibility

any2md can emit a subset of [Google Output-Knowledge Format (OKF)](https://google.github.io/output-knowledge-format/)
v0.2-compatible frontmatter so its Markdown is consumable directly by an OKF
bundle pipeline (see `okf-hdb-conversion-strategy.md` and the
`okf-unit-tests` conformance suite).

OKF mode is opt-in via the `--okf` flag:

```bash
any2md --okf slides.pptx -o ./okf-bundle
any2md --okf -r ./corpus -o ./okf-bundle
```

When `--okf` is set, each output file keeps its **SAGE-compatible** frontmatter
unchanged **and** gains the OKF subset:

| OKF field | any2md behaviour |
|---|---|
| `type` | Remapped from the source extension to an OKF concept type (see table below). |
| `description` | The derived abstract (≤300 chars), else the first 300 chars of the body. Replaces SAGE `abstract_for_rag` in this mode. |
| `resource` | Canonical source path: `/documents/<source_file>` (or the `source_url` for URL inputs). |
| `tags` | Source type + `keywords`, each ≤50 chars, deduped. |
| `generated` | `{by: "any2md/<version>", at: "<iso-8601>"}`. |
| `sources` | One entry `{id, resource, title}` per source artifact. |

### Source → OKF concept type

| Source format | OKF `type` |
|---|---|
| `.msg` | `Email Thread` |
| `.pptx` | `Custom:Presentation` |
| `.pdf` | `Custom:Document` |
| `.docx` | `Custom:Document` |
| `.html` | `Custom:Document` |
| `.txt` | `Custom:Document` |

Formats without a concrete OKF concept type use the `Custom:` prefix, which
the OKF conformance tests explicitly allow. Override any mapping with an
explicit, non-reserved value:

```bash
any2md --okf --meta type="Report Section" report.pdf
```

> `type` is intentionally **not** a reserved field, so a user-supplied
> `--meta type=...` always wins over the auto mapping.

### Conformance

The OKF frontmatter emitted by any2md satisfies the
`okf-unit-tests/layer3_okf_generation.py` checks:

- `type` is a non-empty string from the valid enum or `Custom:` prefixed.
- `sources[]` entries each have a non-empty `resource`.
- `tags` is a YAML list of strings (each ≤50 chars).
- `generated.by` follows the `<producer>/<version>` convention.
- `title` is ≤200 chars.

End-to-end: `python -m pytest tests/unit/test_okf_frontmatter.py`.
