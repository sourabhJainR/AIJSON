# Contributing

1. Keep the wire format deterministic and independent of any model provider.
2. Preserve unknown metadata where possible.
3. Add tests for valid, invalid, boundary and adversarial inputs.
4. Never evaluate formulas during parsing or conversion.
5. Keep optional dependencies optional and provide actionable installation errors.
6. Document lossy conversions and backwards-compatibility impact.
7. Run pytest and ruff before submitting a pull request.
