# Provider response fixtures

These fixtures are sanitized examples copied or minimally normalized from provider-published API response examples. They are response payloads, not locally invented schemas. Identifiers and model labels are retained where shown in the documentation; no credentials or user data are included.

| Fixture | API response example source |
|---|---|
| `openai_chat.json` | [OpenAI Chat Completions response example](https://developers.openai.com/api/reference/cli/resources/chat/subresources/completions/methods/create) |
| `openai_responses.json` | [OpenAI Responses API response example](https://developers.openai.com/api/reference/python/resources/responses/methods/create) |
| `anthropic_messages.json` | [Anthropic Messages API response example](https://platform.claude.com/docs/en/api/typescript/messages/create) |
| `gemini_generate_content.json` | [Gemini GenerateContent standard response example](https://ai.google.dev/gemini-api/docs/text-generation) |

The response fixtures intentionally cover each provider's common envelope, content and usage fields. Multimodal payloads and stream chunks are exercised by focused test vectors because the providers publish those shapes in separate media and streaming examples. These tests establish compatibility with the documented response shapes; they do not claim live API certification for every model or API version.
