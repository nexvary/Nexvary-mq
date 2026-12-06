# Provider configuration

The operator API supports an opt-in in-process fixture and an opt-in loopback
HTTP fixture. Both use the [budget contract](budget-contract.md) and the same
reservation and reconciliation path. The HTTP fixture accepts server-configured
local ports. The [MQ-006 handover](../handover/2026-12-06-mq-006.md) records the
controls that require deployment acceptance before external connectivity.

Planned adapters include OpenAI, Anthropic, Gemini, AWS Bedrock, DeepSeek, Qwen,
OpenRouter, Ollama and compatible endpoints. For each adapter, document
capabilities, egress and secret references, deadlines, retry and fallback
reservations, and usage reconciliation.
