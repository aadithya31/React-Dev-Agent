"""
FastAPI server with SSE streaming for the React Dev Agent migration dashboard.

Provides:
- POST /api/migrate  — accepts HTML/MD, streams SSE events through the pipeline
- GET  /api/health   — system health check
- GET  /api/examples — returns sample HTML/MD for demo purposes
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agents.parser_agent import ParserAgent
from agents.component_agent import ComponentAgent
from agents.code_gen_agent import CodeGenAgent
from memory.graphiti_client import GraphitiClient
from memory.schemas import MigrationStatus

# ── Logging ────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-8s │ %(name)s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("server")

# ── FastAPI App ────────────────────────────────────────────────────────────

app = FastAPI(
    title="React Dev Agent — Migration Command Center",
    version="1.0.0",
    description="Multi-agent migration engine with real-time SSE telemetry",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Request / Response Models ──────────────────────────────────────────────

class MigrateRequest(BaseModel):
    html_content: str = Field(..., description="Raw legacy HTML to migrate")
    md_content: str = Field(default="", description="Companion Markdown context")
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])


class SSEEvent(BaseModel):
    """Structure of each SSE payload."""
    event_type: str       # system | agent_start | agent_progress | agent_complete | handoff | component | code_gen | pipeline_complete | error
    agent_name: str       # parser | component | codegen | orchestrator | system
    status: str           # idle | active | complete | error
    message: str
    timestamp: str
    data: dict[str, Any] = Field(default_factory=dict)
    session_id: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _sse_format(event: SSEEvent) -> str:
    """Format an SSEEvent into the SSE wire protocol."""
    payload = event.model_dump()
    return f"data: {json.dumps(payload)}\n\n"


# ── SSE Migration Stream ──────────────────────────────────────────────────

async def _migration_stream(
    html_content: str, md_content: str, session_id: str
) -> AsyncGenerator[str, None]:
    """
    Generator that runs the 3-agent pipeline and yields SSE events
    at each milestone, including handoff alerts.
    """

    # ── System boot ────────────────────────────────────────────────────
    yield _sse_format(SSEEvent(
        event_type="system",
        agent_name="orchestrator",
        status="active",
        message="⚡ MISSION CONTROL ONLINE — Initializing migration pipeline...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.3)

    yield _sse_format(SSEEvent(
        event_type="system",
        agent_name="orchestrator",
        status="active",
        message=f"📡 Session {session_id} locked. HTML payload: {len(html_content)} bytes | MD context: {len(md_content)} bytes",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.2)

    # Initialize agents
    graphiti = GraphitiClient()
    parser_agent = ParserAgent()
    component_agent = ComponentAgent()
    code_gen_agent = CodeGenAgent(graphiti=graphiti)

    yield _sse_format(SSEEvent(
        event_type="system",
        agent_name="orchestrator",
        status="active",
        message=f"🔗 Graphiti memory layer: {'LIVE (Neo4j)' if graphiti.is_live else 'MOCK (in-memory)'} — All agents initialized",
        timestamp=_now(),
        session_id=session_id,
        data={"graphiti_mode": "live" if graphiti.is_live else "mock"},
    ))
    await asyncio.sleep(0.4)

    # ══════════════════════════════════════════════════════════════════
    # STAGE 1: Structural Parsing Agent
    # ══════════════════════════════════════════════════════════════════

    yield _sse_format(SSEEvent(
        event_type="agent_start",
        agent_name="parser",
        status="active",
        message="🔬 AGENT 1 — Structural Parser engaged. Scanning HTML DOM and MD context...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.5)

    try:
        parsed = parser_agent.run(html_content, md_content)
    except Exception as exc:
        yield _sse_format(SSEEvent(
            event_type="error",
            agent_name="parser",
            status="error",
            message=f"❌ Parser Agent FAILURE: {exc}",
            timestamp=_now(),
            session_id=session_id,
        ))
        return

    # Stream parsing progress
    yield _sse_format(SSEEvent(
        event_type="agent_progress",
        agent_name="parser",
        status="active",
        message=f"📊 DOM analysis complete — {len(parsed.html_elements)} HTML elements extracted",
        timestamp=_now(),
        session_id=session_id,
        data={"element_count": len(parsed.html_elements)},
    ))
    await asyncio.sleep(0.3)

    yield _sse_format(SSEEvent(
        event_type="agent_progress",
        agent_name="parser",
        status="active",
        message=f"📝 Markdown context parsed — {len(parsed.md_sections)} documentation sections identified",
        timestamp=_now(),
        session_id=session_id,
        data={
            "md_section_count": len(parsed.md_sections),
            "sections": [s.get("heading", "Untitled") for s in parsed.md_sections],
        },
    ))
    await asyncio.sleep(0.3)

    # Stream individual element details
    for i, elem in enumerate(parsed.html_elements[:12]):
        tag = elem.get("tag", "?")
        depth = elem.get("depth", 0)
        classes = elem.get("classes", [])
        elem_id = elem.get("id", "")
        indent = "  " * depth
        detail = f"{indent}<{tag}>"
        if elem_id:
            detail += f' id="{elem_id}"'
        if classes:
            detail += f' class="{" ".join(classes)}"'

        yield _sse_format(SSEEvent(
            event_type="agent_progress",
            agent_name="parser",
            status="active",
            message=f"  🔍 DOM[{i:02d}] {detail}",
            timestamp=_now(),
            session_id=session_id,
            data={"element_index": i, "tag": tag, "depth": depth},
        ))
        await asyncio.sleep(0.08)

    yield _sse_format(SSEEvent(
        event_type="agent_complete",
        agent_name="parser",
        status="complete",
        message="✅ AGENT 1 — Structural Parser COMPLETE. ParsedStructure artifact ready.",
        timestamp=_now(),
        session_id=session_id,
        data={"elements": len(parsed.html_elements), "sections": len(parsed.md_sections)},
    ))
    await asyncio.sleep(0.4)

    # ── Handoff 1→2 ────────────────────────────────────────────────────
    yield _sse_format(SSEEvent(
        event_type="handoff",
        agent_name="orchestrator",
        status="active",
        message="🔄 HANDOFF — [Structural Parser] passing the baton to [Component ID Agent]. Transferring ParsedStructure artifact...",
        timestamp=_now(),
        session_id=session_id,
        data={"from": "parser", "to": "component"},
    ))
    await asyncio.sleep(0.8)

    # ══════════════════════════════════════════════════════════════════
    # STAGE 2: Component Identification Agent
    # ══════════════════════════════════════════════════════════════════

    yield _sse_format(SSEEvent(
        event_type="agent_start",
        agent_name="component",
        status="active",
        message="🧩 AGENT 2 — Component ID Agent engaged. Analyzing component boundaries...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.5)

    try:
        component_map = component_agent.run(parsed)
    except Exception as exc:
        yield _sse_format(SSEEvent(
            event_type="error",
            agent_name="component",
            status="error",
            message=f"❌ Component Agent FAILURE: {exc}",
            timestamp=_now(),
            session_id=session_id,
        ))
        return

    # Stream each discovered component
    for comp in component_map.components:
        props_count = len(comp.props)
        state_count = len(comp.state_variables)
        children = len(comp.children_ids)
        tw = comp.class_name_string or "—"

        yield _sse_format(SSEEvent(
            event_type="component",
            agent_name="component",
            status="active",
            message=f"  🧱 Component: {comp.name} ({comp.semantic_purpose.value}) — {props_count} props, {state_count} state hooks, {children} children",
            timestamp=_now(),
            session_id=session_id,
            data={
                "component_id": comp.component_id,
                "name": comp.name,
                "tag": comp.source_html_tag,
                "semantic_purpose": comp.semantic_purpose.value,
                "tailwind": tw,
                "props_count": props_count,
                "state_count": state_count,
                "children_count": children,
            },
        ))
        await asyncio.sleep(0.25)

    # Upsert to Graphiti
    yield _sse_format(SSEEvent(
        event_type="agent_progress",
        agent_name="component",
        status="active",
        message=f"💾 Upserting {len(component_map.components)} nodes and {len(component_map.edges)} edges to Graphiti memory...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.3)

    graphiti.upsert_component_map(component_map)

    for edge in component_map.edges:
        yield _sse_format(SSEEvent(
            event_type="agent_progress",
            agent_name="component",
            status="active",
            message=f"  📎 EDGE: {edge.source_id} —[{edge.relationship}]→ {edge.target_id}",
            timestamp=_now(),
            session_id=session_id,
            data={"edge": edge.model_dump()},
        ))
        await asyncio.sleep(0.06)

    yield _sse_format(SSEEvent(
        event_type="agent_complete",
        agent_name="component",
        status="complete",
        message=f"✅ AGENT 2 — Component ID Agent COMPLETE. {len(component_map.components)} components registered, root={component_map.root_component_id}",
        timestamp=_now(),
        session_id=session_id,
        data={"component_count": len(component_map.components), "root": component_map.root_component_id},
    ))
    await asyncio.sleep(0.4)

    # ── Handoff 2→3 ────────────────────────────────────────────────────
    yield _sse_format(SSEEvent(
        event_type="handoff",
        agent_name="orchestrator",
        status="active",
        message="🔄 HANDOFF — [Component ID Agent] passing the baton to [Code Gen Agent]. Querying Graphiti subgraph...",
        timestamp=_now(),
        session_id=session_id,
        data={"from": "component", "to": "codegen"},
    ))
    await asyncio.sleep(0.8)

    # ══════════════════════════════════════════════════════════════════
    # STAGE 3: React Code Generation Agent
    # ══════════════════════════════════════════════════════════════════

    if not component_map.root_component_id:
        yield _sse_format(SSEEvent(
            event_type="error",
            agent_name="codegen",
            status="error",
            message="❌ No root component identified. Cannot proceed with code generation.",
            timestamp=_now(),
            session_id=session_id,
        ))
        return

    yield _sse_format(SSEEvent(
        event_type="agent_start",
        agent_name="codegen",
        status="active",
        message="⚙️ AGENT 3 — Code Gen Agent engaged. Traversing Graphiti subgraph for code synthesis...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.5)

    try:
        result = code_gen_agent.run(component_map.root_component_id)
    except Exception as exc:
        yield _sse_format(SSEEvent(
            event_type="error",
            agent_name="codegen",
            status="error",
            message=f"❌ Code Gen Agent FAILURE: {exc}",
            timestamp=_now(),
            session_id=session_id,
        ))
        return

    # Stream each generated file
    for gen_file in result.files:
        lines = gen_file.content.count("\n") + 1
        yield _sse_format(SSEEvent(
            event_type="code_gen",
            agent_name="codegen",
            status="active",
            message=f"  📄 Generated: {gen_file.file_name} ({lines} lines)",
            timestamp=_now(),
            session_id=session_id,
            data={
                "file_name": gen_file.file_name,
                "file_path": gen_file.file_path,
                "content": gen_file.content,
                "component_id": gen_file.component_id,
                "line_count": lines,
            },
        ))
        await asyncio.sleep(0.35)

    # Barrel export
    if result.index_file:
        yield _sse_format(SSEEvent(
            event_type="code_gen",
            agent_name="codegen",
            status="active",
            message="  📦 Generated: index.ts (barrel exports)",
            timestamp=_now(),
            session_id=session_id,
            data={
                "file_name": "index.ts",
                "file_path": "components/index.ts",
                "content": result.index_file,
                "component_id": "barrel",
                "line_count": result.index_file.count("\n") + 1,
            },
        ))
        await asyncio.sleep(0.2)

    yield _sse_format(SSEEvent(
        event_type="agent_complete",
        agent_name="codegen",
        status="complete",
        message=f"✅ AGENT 3 — Code Gen Agent COMPLETE. {len(result.files)} component files generated.",
        timestamp=_now(),
        session_id=session_id,
        data={"file_count": len(result.files)},
    ))
    await asyncio.sleep(0.3)

    # ── Pipeline Complete ──────────────────────────────────────────────
    yield _sse_format(SSEEvent(
        event_type="pipeline_complete",
        agent_name="orchestrator",
        status="complete",
        message=f"🎯 MISSION COMPLETE — {len(result.files)} React + Tailwind components generated from {len(parsed.html_elements)} HTML elements. All systems nominal.",
        timestamp=_now(),
        session_id=session_id,
        data={
            "total_components": len(component_map.components),
            "total_files": len(result.files),
            "total_edges": len(component_map.edges),
            "root": component_map.root_component_id,
        },
    ))

    graphiti.close()


# ── Routes ─────────────────────────────────────────────────────────────────

@app.post("/api/migrate")
async def migrate(req: MigrateRequest):
    """Stream SSE events for the entire migration pipeline."""
    if not req.html_content.strip():
        raise HTTPException(status_code=400, detail="html_content is required")

    return StreamingResponse(
        _migration_stream(req.html_content, req.md_content, req.session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/health")
async def health():
    return {
        "status": "operational",
        "service": "React Dev Agent — Mission Control",
        "timestamp": _now(),
        "agents": ["parser", "component", "codegen"],
    }


@app.get("/api/examples")
async def examples():
    """Return sample HTML/MD for the demo."""
    html_path = Path("examples/sample.html")
    md_path = Path("examples/sample.md")
    return {
        "html": html_path.read_text() if html_path.exists() else "",
        "md": md_path.read_text() if md_path.exists() else "",
    }
