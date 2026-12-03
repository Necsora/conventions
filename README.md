# Necsora Conventions

> Status: **draft v0** — anything may still change. `0.x` versions make no compatibility guarantees.

This repository defines the shared rules that allow Necsora components to be **composed** into applications, by people and by agents alike.

A component is a reusable building block (identity, notifications, agent execution, …) that:

- solves a problem **on its own** and starts with a single command;
- declares in a **manifest** (`component.yaml`) what it provides and what it requires;
- follows the **conventions** for APIs, events, identity, configuration and observability;
- can be exposed as a service, as a library and as an **MCP server**.

An application is itself a manifest (`application.yaml`) that lists its components and how they are wired together.

## Contents

| Path | What it contains |
|---|---|
| [`docs/01-principles.md`](docs/01-principles.md) | Guiding principles and glossary |
| [`docs/02-component-manifest.md`](docs/02-component-manifest.md) | `component.yaml` specification |
| [`docs/03-technical-conventions.md`](docs/03-technical-conventions.md) | APIs, events, identity, config, observability, versioning |
| [`docs/04-composition.md`](docs/04-composition.md) | `application.yaml` specification and how an app is composed |
| [`docs/05-component-repo-layout.md`](docs/05-component-repo-layout.md) | Standard layout of a component repository and compliance checklist |
| [`schemas/`](schemas/) | JSON Schemas for manifests and events |
| [`examples/`](examples/) | Example manifests (components and an application) |
| [`tools/validate.py`](tools/validate.py) | Manifest validator |

## Validating a manifest

```bash
pip install -r requirements.txt
python tools/validate.py examples/components/notifications/component.yaml
python tools/validate.py examples/applications/association-manager.yaml \
    --components examples/components
```

The validator checks the schema and, for applications, that referenced components exist, versions are compatible and dependencies are satisfied.

## License

This repository is licensed under the [GNU Affero General Public License v3.0](LICENSE) (`AGPL-3.0-only`), with an additional attribution requirement under Section 7(b): see [`NOTICE`](NOTICE). The Necsora name and logo are not covered by the license.

## Contributing

Changes to the spec start with a proposal (an issue labeled `rfc`) followed by a pull request that updates the document, schema and examples together.
