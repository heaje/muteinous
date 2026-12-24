# Muteinous v2

Muteinous v2 is the new Windows-first desktop application for source-aware profanity censorship of supported video-game content. Its architecture avoids maintained game-specific knowledge and prioritizes preserving original data and native asset fidelity.

## For coding agents and contributors

Use the [documentation portal](docs/README.md) to find the current requirements, evidence and task-specific reading paths.

1. Read [`AGENTS.md`](AGENTS.md), then the [initial-release scope](docs/release-scope.md) and the applicable **full architecture decisions**.
2. Use [code organization](docs/architecture/code-organization.md) and [test policy](docs/testing.md) when implementing.
3. Check [implementation/development workflow](docs/development.md), [decision coverage](docs/architecture/decision-coverage.md) and [temporary handoffs/findings](.agents/README.md) before repeating investigations.

## Architecture decision history

The [architecture decision log](docs/architecture/decisions.md) is available in this repository as the complete implementation reference. See [architecture documentation governance](docs/development.md#architecture-documentation-governance) for how proposed changes are reviewed and recorded.

## Code signing policy

Muteinous releases are not code signed. The [code signing policy](docs/code-signing-policy.md) explains what Windows SmartScreen and Smart App Control do with unsigned files. The [privacy statement](docs/privacy.md) describes what is sent over a network.

## License and branding

Muteinous project source is licensed under the [Apache License 2.0](LICENSE) (`Apache-2.0`); see [NOTICE](NOTICE). Commercial use and proprietary derivatives are permitted for the project's own source under its terms. The installed application includes GPL components through PyAV, and the combined application is under GPL v3. Third-party materials remain subject to their own licenses; this license does not grant rights to game content, third-party models or trademarks. See the [brand usage policy](docs/brand-usage.md) and [licensing and contribution guidance](docs/licensing.md).
