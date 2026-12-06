# Cost control

No provisioned resources or paid model requests are needed to validate the governance baseline. Start device execution with one local emulator and deterministic checks. Add cost reservation, token reconciliation and hard stop conditions before paid providers are enabled. Retry and fallback require reservation against the same session and project limits. Report estimate and provider-recorded actuals independently.

See the [provider budget contract](docs/providers/budget-contract.md) for the
MQ-004 design and the enforcement tests required before provider egress.
