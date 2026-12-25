# AIJSON

AIJSON is a provider-neutral standard for exchanging structured data and AI interaction events. It defines a versioned streaming JSONL wire format, a canonical event model, schema and formula conventions, and converters for common data formats. It does not require a specific AI provider, model, agent framework, tool runtime, or programming language.

## Provider streaming, multimodal fidelity and compatibility

The Python adapter package exposes incremental provider stream conversion alongside completed-response conversion:

```python
from aijson.adapters.streaming import from_stream, to_stream

# Feed arbitrarily split SSE text/byte chunks or decoded provider chunk dictionaries.
canonical_deltas = from_stream("openai", sse_chunks)
provider_sse = to_stream("anthropic", canonical_events)
```

Streaming adapters currently normalize common OpenAI Chat Completions deltas, Anthropic Messages events and Gemini content chunks. Text deltas are emitted as canonical message events. Partial tool arguments remain inert text fragments until the application assembles and validates them. The adapter does not execute tools.

Multimodal content normalization is available from `aijson.adapters.fidelity.normalize_content_part`. It retains typed text, image, audio, video and file content, including supplied MIME types, media references, timestamps and data. It never fetches media. Provider-only response fields are retained under `extensions.<provider>.unknown_fields` and restored by reverse adapters when possible.

Run the offline provider compatibility evaluation:

```bash
python -m evals.provider_compatibility
pytest
```

Sanitized response-shaped fixtures cover OpenAI Chat Completions, OpenAI Responses, Anthropic Messages and Google Gemini generateContent. These are compatibility regression fixtures, not live API certification; provider APIs evolve and unsupported fields should be added as new fixtures. See [CONFORMANCE.md](CONFORMANCE.md) for stream, multimodal and preservation requirements.


## XLSX layout and formula fidelity

The XLSX adapter preserves sparse worksheet presentation metadata alongside records. Hidden rows and columns remain present in the data model, while renderers can choose Excel-faithful visibility or data-oriented inspection. Non-default row/column dimensions, outline and collapsed states, merged ranges, freeze panes, gridlines, zoom and worksheet visibility are captured where supported. Default properties are omitted to keep the representation lean.

Formula cells are retained as inert `{"$formula":"=A1+B1"}` values. AIJSON also records direct cell-reference dependencies as a derived index, so downstream tools can trace cross-cell relationships without reparsing every formula. Import/export never recalculates formulas. The optional `estimate_layout_tokens(layout, model=...)` helper measures the compact layout payload with tiktoken when installed and otherwise reports a labelled byte-based estimate.

Install XLSX support with `pip install aijson[xlsx]`; install model-aware token counting with `pip install aijson[tokenizer]`.
