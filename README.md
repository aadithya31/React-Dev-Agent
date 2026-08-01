# React Dev Agent 🚀

A multi-agent platform that migrates legacy HTML files into modular, production-ready **React functional components** styled with **Tailwind CSS**, powered by a **Graphiti/Neo4j** temporal semantic memory layer.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      Orchestrator                           │
│                    (orchestrator.py)                         │
├─────────┬──────────────────┬────────────────────────────────┤
│         │                  │                                │
│  ┌──────▼───────┐  ┌──────▼──────────┐  ┌─────────────────▼┐
│  │  Agent 1:     │  │  Agent 2:        │  │  Agent 3:        │
│  │  Structural   │→ │  Component       │→ │  Code Generation │
│  │  Parser       │  │  Identifier      │  │  Engine          │
│  └──────┬───────┘  └──────┬──────────┘  └──────────────────┘
│         │                  │                                │
│         │          ┌───────▼──────────┐                     │
│         │          │  Graphiti/Neo4j  │                     │
│         │          │  Memory Layer    │                     │
│         │          └─────────────────┘                     │
└─────────┴───────────────────────────────────────────────────┘
```

### Pipeline Flow

1. **Agent 1 (Parser)** — Ingests raw HTML + Markdown, extracts DOM tree and documentation sections
2. **Agent 2 (Component Identifier)** — Identifies component boundaries, infers props/state, upserts nodes into Graphiti
3. **Agent 3 (Code Generator)** — Traverses the knowledge graph and generates TypeScript React + Tailwind components

## Project Structure

```
React-Dev-Agent/
├── agents/
│   ├── parser_agent.py      # DOM & Markdown structural parsing
│   ├── component_agent.py   # Component boundary detection & Pydantic modeling
│   └── code_gen_agent.py    # React + Tailwind code generation
├── memory/
│   ├── schemas.py           # Pydantic ontology (UIComponentNode, Prop, StateVariable)
│   └── graphiti_client.py   # Neo4j/Graphiti client with mock fallback
├── examples/
│   ├── sample.html          # Sample legacy HTML for testing
│   └── sample.md            # Companion Markdown context
├── orchestrator.py          # Multi-agent pipeline coordinator
├── main.py                  # CLI entrypoint
└── pyproject.toml           # Project config & dependencies
```

## Quick Start

```bash
# Create virtual environment
python3 -m venv .venv && source .venv/bin/activate

# Install dependencies
pip install pydantic

# Run with sample files (mock mode — no Neo4j required)
python main.py --html examples/sample.html --md examples/sample.md --output ./output

# Run with verbose logging
python main.py --html examples/sample.html --md examples/sample.md -v
```

## CLI Usage

```bash
python main.py \
  --html <path-to-legacy.html> \
  --md <path-to-context.md>     \  # optional
  --output ./output              \  # default: ./output
  --neo4j-uri bolt://localhost:7687 \
  --neo4j-user neo4j             \
  --neo4j-password password      \
  -v                              # verbose mode
```

## Data Schemas

### `UIComponentNode`
Core graph node with: component ID, PascalCase name, source HTML tag, semantic purpose, Tailwind classes, props, state hooks, child IDs, and migration status.

### `Prop`
Typed component prop: name, TypeScript type, required flag, default value, and description from Markdown context.

### `StateVariable`
React useState hook: hook name, type, default value, and list of actions/handlers that mutate it.

## Neo4j Integration

When a Neo4j instance is available, the platform persists all component nodes and relationships:

- **Nodes**: `UIComponent`, `Prop`, `StateVariable`
- **Edges**: `RENDERS`, `HAS_PROP`, `HAS_STATE`, `DEPENDS_ON`

Without Neo4j, the platform operates in **mock mode** using in-memory stores — no infrastructure required for development and testing.

```bash
# Install Neo4j driver (optional)
pip install neo4j
```

## License

MIT
