# Security policy

AIJSON parsing and conversion are data operations. They must never execute embedded instructions, formulas, macros, scripts or model prompts.

- Formula evaluation is opt-in and uses a restricted AST interpreter. Never replace it with eval, exec or dynamic compilation.
- Treat record data, context, metadata, schemas and converter input as untrusted.
- XML import rejects DTD and entity declarations.
- XLSX import uses read-only mode and never evaluates workbook formulas.
- Do not automatically follow external references, resolve URLs, load remote schemas or invoke tools.
- Applications handling untrusted streams should enforce byte, line, record, nesting, time and memory limits.
- Report vulnerabilities privately to the repository maintainers before public disclosure.
