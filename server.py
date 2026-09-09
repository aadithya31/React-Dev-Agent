"""
FastAPI server with SSE streaming for the React Dev Agent migration dashboard.

Provides:
- POST /api/migrate  — accepts HTML/MD, streams SSE events through the pipeline
- GET  /api/health   — system health check
- GET  /api/examples — returns sample HTML/MD for demo purposes
- GET  /api/download/{session_id} — download the generated project as .zip
- GET  /api/screenshots/{session_id}/{component} — serve component screenshots
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator

from dotenv import load_dotenv

load_dotenv()

from langfuse import observe, get_client, propagate_attributes

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from agents.parser_agent import ParserAgent
from agents.component_agent import ComponentAgent
from agents.code_gen_agent import CodeGenAgent
from memory.graphiti_client import GraphitiClient
from memory.schemas import MigrationStatus
from project_scaffolder import ProjectScaffolder
from validators.code_validator import CodeValidator
from validators.debugger import DebuggerAgent
from validators.playwright_validator import PlaywrightVisualValidator
from evals.langfuse_eval import LangfuseEvaluator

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

# ── Session State (zip paths, screenshots) ─────────────────────────────────

_session_zips: dict[str, Path] = {}       # session_id → zip file path
_session_screenshots: dict[str, dict[str, str]] = {}  # session_id → {comp_name: path}

# ── Request / Response Models ──────────────────────────────────────────────

class FilePair(BaseModel):
    html_content: str
    md_content: str = ""
    comment: str = ""

class MigrateRequest(BaseModel):
    pairs: list[FilePair] = Field(default_factory=list, description="List of HTML/MD pairs")
    zip_data: str = Field(default="", description="Base64 encoded ZIP file")
    global_comment: str = Field(default="")
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    llm_provider: str = Field(default="gemini", description="LLM provider: 'gemini' or 'nvidia'")


class SSEEvent(BaseModel):
    """Structure of each SSE payload."""
    event_type: str       # system | agent_start | agent_progress | agent_complete | handoff | component | code_gen | validation_result | debug_fix | fidelity_score | langfuse_eval | pipeline_complete | error
    agent_name: str       # parser | component | codegen | validator | debugger | playwright | langfuse | orchestrator | system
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

@observe()
async def _migration_stream(
    req: MigrateRequest
) -> AsyncGenerator[str, None]:
    """
    Generator that runs the 07-stage pipeline and yields SSE events
    at each milestone, including baton handoff alerts.
    """
    session_id = req.session_id
    
    get_client().update_current_span(
        name="migration_pipeline",
        input=req.model_dump()
    )
    
    with propagate_attributes(session_id=session_id):
        async for event in _migration_stream_inner(req):
            yield event

async def _migration_stream_inner(
    req: MigrateRequest
) -> AsyncGenerator[str, None]:
    """
    Generator that runs the 07-stage pipeline and yields SSE events
    at each milestone, including baton handoff alerts.
    """

    # ── System boot ────────────────────────────────────────────────────
    session_id = req.session_id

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
        message=f"📡 Session {session_id} locked.",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.2)

    # Initialize agents
    llm_provider = req.llm_provider
    graphiti = GraphitiClient()
    parser_agent = ParserAgent()
    component_agent = ComponentAgent()
    code_gen_agent = CodeGenAgent(
        graphiti=graphiti,
        enable_visual_validation=True,
        output_dir="./output",
        llm_provider=llm_provider,
    )
    scaffolder = ProjectScaffolder(output_dir="./output")
    code_validator = CodeValidator(output_dir="./output")
    debugger_agent = DebuggerAgent(llm_provider=llm_provider)
    playwright_validator = PlaywrightVisualValidator(output_dir="./output")
    langfuse_evaluator = LangfuseEvaluator(llm_provider=llm_provider)

    provider_label = "Google Gemini 2.0 Flash" if llm_provider == "gemini" else "NVIDIA NIM / DeepSeek V4 Pro"
    yield _sse_format(SSEEvent(
        event_type="system",
        agent_name="orchestrator",
        status="active",
        message=f"🤖 LLM Provider: {provider_label}",
        timestamp=_now(),
        session_id=session_id,
        data={"llm_provider": llm_provider, "llm_provider_label": provider_label},
    ))
    await asyncio.sleep(0.2)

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
        message="🔬 STAGE 01 — Structural Identifier engaged. Scanning HTML DOM and MD context...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.5)

    try:
        parsed = parser_agent.run(req)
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
        message="✅ STAGE 01 — Structural Identifier COMPLETE. ParsedStructure artifact ready.",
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
        message="🔄 Stage 01 complete, handing over the baton to Stage 02 — Component Identifier. Transferring ParsedStructure artifact...",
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
        message="🧩 STAGE 02 — Component Identifier engaged. Analyzing component boundaries...",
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
        message=f"✅ STAGE 02 — Component Identifier COMPLETE. {len(component_map.components)} components registered, root={component_map.root_component_id}",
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
        message="🔄 Stage 02 complete, handing over the baton to Stage 03 — Code Generator. Querying Graphiti subgraph...",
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
        message="⚙️ STAGE 03 — Code Generator engaged. Traversing Graphiti subgraph for code synthesis...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.5)

    try:
        result = await code_gen_agent.run(
            component_map.root_component_id,
            session_id=session_id,
        )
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
        message=f"✅ STAGE 03 — Code Generator COMPLETE. {len(result.files)} component files generated.",
        timestamp=_now(),
        session_id=session_id,
        data={"file_count": len(result.files)},
    ))
    await asyncio.sleep(0.3)

    # ── Handoff 3→4 ────────────────────────────────────────────────────
    yield _sse_format(SSEEvent(
        event_type="handoff",
        agent_name="orchestrator",
        status="active",
        message="🔄 Stage 03 complete, handing over the baton to Stage 04 — Code Validator. Initiating type-check loop...",
        timestamp=_now(),
        session_id=session_id,
        data={"from": "codegen", "to": "validator"},
    ))
    await asyncio.sleep(0.6)

    # ══════════════════════════════════════════════════════════════════
    # STAGE 04 & 05: Code Validator (3 Loops) + Debugger
    # ══════════════════════════════════════════════════════════════════

    debug_loop_count = 0
    max_loops = 3
    validation_passed = False

    for loop_i in range(max_loops):
        # ── Stage 04: Code Validator ───────────────────────────────────
        yield _sse_format(SSEEvent(
            event_type="agent_start",
            agent_name="validator",
            status="active",
            message=f"🛡️ STAGE 04 — Code Validator engaged. TypeScript type-check loop {loop_i + 1}/{max_loops}...",
            timestamp=_now(),
            session_id=session_id,
            data={"loop_iteration": loop_i + 1, "max_loops": max_loops},
        ))
        await asyncio.sleep(0.4)

        try:
            validation = await code_validator.validate(result, iteration=loop_i)
        except Exception as exc:
            yield _sse_format(SSEEvent(
                event_type="error",
                agent_name="validator",
                status="error",
                message=f"❌ Code Validator FAILURE: {exc}",
                timestamp=_now(),
                session_id=session_id,
            ))
            validation = None
            break

        # Emit validation result
        yield _sse_format(SSEEvent(
            event_type="validation_result",
            agent_name="validator",
            status="active" if not validation.passed else "complete",
            message=(
                f"✅ STAGE 04 — Code Validator PASSED. Zero type errors detected."
                if validation.passed
                else f"⚠️ STAGE 04 — Code Validator found {validation.error_count} errors (loop {loop_i + 1}/{max_loops})"
            ),
            timestamp=_now(),
            session_id=session_id,
            data={
                "passed": validation.passed,
                "error_count": validation.error_count,
                "loop_iteration": loop_i + 1,
                "max_loops": max_loops,
                "errors": [e.model_dump() for e in validation.errors[:5]],
            },
        ))
        await asyncio.sleep(0.3)

        # ── Stage 06: Visual Validator (Playwright) INSIDE LOOP ────────
        yield _sse_format(SSEEvent(
            event_type="agent_start",
            agent_name="playwright",
            status="active",
            message=f"🎭 STAGE 06 — Visual Validator engaged in loop {loop_i + 1}. Rendering full screen for comparison...",
            timestamp=_now(),
            session_id=session_id,
        ))
        await asyncio.sleep(0.4)

        pw_score = None
        try:
            pw_score = await playwright_validator.validate(
                result, original_html=parsed.raw_html, session_id=session_id,
            )
        except Exception as exc:
            yield _sse_format(SSEEvent(
                event_type="error",
                agent_name="playwright",
                status="error",
                message=f"⚠️ Playwright validation failed (non-fatal): {exc}",
                timestamp=_now(),
                session_id=session_id,
            ))

        if pw_score:
            yield _sse_format(SSEEvent(
                event_type="fidelity_score",
                agent_name="playwright",
                status="complete",
                message=f"📊 STAGE 06 — Fidelity Score: {pw_score.score}/100 — {pw_score.details}",
                timestamp=_now(),
                session_id=session_id,
                data={
                    "score": pw_score.score,
                    "breakdown": pw_score.breakdown,
                    "details": pw_score.details,
                    "original_screenshot": pw_score.original_screenshot,
                    "generated_screenshot": pw_score.generated_screenshot,
                },
            ))
        else:
            yield _sse_format(SSEEvent(
                event_type="fidelity_score",
                agent_name="playwright",
                status="complete",
                message="📊 STAGE 06 — Fidelity Score: N/A (Playwright unavailable)",
                timestamp=_now(),
                session_id=session_id,
                data={"score": 0, "breakdown": {}, "details": "Playwright unavailable"},
            ))
        await asyncio.sleep(0.3)

        # Evaluate if we should break the loop
        visual_passed = pw_score.score >= 95 if pw_score else True
        if validation.passed and visual_passed:
            validation_passed = True
            debug_loop_count = loop_i
            break

        debug_loop_count = loop_i + 1

        # If not last loop, hand off to debugger
        if loop_i < max_loops - 1:
            # ── Handoff 4/6→5 ────────────────────────────────────────────
            yield _sse_format(SSEEvent(
                event_type="handoff",
                agent_name="orchestrator",
                status="active",
                message=f"🔄 Code or Visual issues found, handing over the baton to Stage 05 — Debugger. Repair attempt {loop_i + 1}/{max_loops}...",
                timestamp=_now(),
                session_id=session_id,
                data={"from": "validator", "to": "debugger", "attempt": loop_i + 1},
            ))
            await asyncio.sleep(0.5)

            # ── Stage 05: Debugger ─────────────────────────────────────
            yield _sse_format(SSEEvent(
                event_type="agent_start",
                agent_name="debugger",
                status="active",
                message=f"🐛 STAGE 05 — Debugger Agent engaged. Analyzing errors and visual fidelity for repair...",
                timestamp=_now(),
                session_id=session_id,
                data={"error_count": validation.error_count, "visual_score": pw_score.score if pw_score else 100, "attempt": loop_i + 1},
            ))
            await asyncio.sleep(0.4)

            try:
                result = await debugger_agent.repair(
                    result, 
                    validation, 
                    pw_score=pw_score, 
                    original_html=parsed.raw_html
                )
            except Exception as exc:
                yield _sse_format(SSEEvent(
                    event_type="error",
                    agent_name="debugger",
                    status="error",
                    message=f"❌ Debugger Agent FAILURE: {exc}",
                    timestamp=_now(),
                    session_id=session_id,
                ))
                break

            yield _sse_format(SSEEvent(
                event_type="debug_fix",
                agent_name="debugger",
                status="complete",
                message=f"🔧 STAGE 05 — Debugger applied fixes. Routing back to Code Validator for re-check...",
                timestamp=_now(),
                session_id=session_id,
                data={"attempt": loop_i + 1, "files_patched": len(result.files)},
            ))
            await asyncio.sleep(0.4)

            # ── Handoff 5→4 (loop back) ────────────────────────────────
            yield _sse_format(SSEEvent(
                event_type="handoff",
                agent_name="orchestrator",
                status="active",
                message=f"🔄 Stage 05 complete, handing over the baton back to Stage 04 — Re-validating (attempt {loop_i + 2}/{max_loops})...",
                timestamp=_now(),
                session_id=session_id,
                data={"from": "debugger", "to": "validator", "next_attempt": loop_i + 2},
            ))
            await asyncio.sleep(0.4)

    # Final validator status
    yield _sse_format(SSEEvent(
        event_type="agent_complete",
        agent_name="validator",
        status="complete" if validation_passed else "error",
        message=(
            f"✅ STAGE 04/05/06 — Validation PASSED after {debug_loop_count} debug loop(s)."
            if validation_passed
            else f"⚠️ STAGE 04/05/06 — Validation incomplete after {max_loops} attempts. Continuing pipeline..."
        ),
        timestamp=_now(),
        session_id=session_id,
        data={"validation_passed": validation_passed, "debug_loops": debug_loop_count},
    ))
    await asyncio.sleep(0.3)

    # ── Handoff 6→7 ────────────────────────────────────────────────────
    yield _sse_format(SSEEvent(
        event_type="handoff",
        agent_name="orchestrator",
        status="active",
        message="🔄 Stage 06 complete, handing over the baton to Stage 07 — LLM Eval (Langfuse). Running automated quality assessment...",
        timestamp=_now(),
        session_id=session_id,
        data={"from": "playwright", "to": "langfuse"},
    ))
    await asyncio.sleep(0.6)

    # ══════════════════════════════════════════════════════════════════
    # STAGE 07: LLM Eval (Langfuse)
    # ══════════════════════════════════════════════════════════════════

    yield _sse_format(SSEEvent(
        event_type="agent_start",
        agent_name="langfuse",
        status="active",
        message="🧪 STAGE 07 — LLM Eval (Langfuse) engaged. Running LLM-as-a-judge evaluation...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.4)

    eval_result = None
    try:
        eval_result = await langfuse_evaluator.evaluate(
            result,
            original_html=parsed.raw_html,
            original_md=parsed.raw_md,
            fidelity_score=pw_score.score if pw_score else 0,
            session_id=session_id,
        )
    except Exception as exc:
        yield _sse_format(SSEEvent(
            event_type="error",
            agent_name="langfuse",
            status="error",
            message=f"⚠️ Langfuse evaluation failed (non-fatal): {exc}",
            timestamp=_now(),
            session_id=session_id,
        ))

    if eval_result and eval_result.overall > 0:
        yield _sse_format(SSEEvent(
            event_type="langfuse_eval",
            agent_name="langfuse",
            status="complete",
            message=f"📋 STAGE 07 — LLM Eval Complete. Overall: {eval_result.overall:.0f}/100 — {eval_result.summary[:120]}",
            timestamp=_now(),
            session_id=session_id,
            data={
                "semantic_fidelity": eval_result.semantic_fidelity,
                "code_cleanliness": eval_result.code_cleanliness,
                "requirement_alignment": eval_result.requirement_alignment,
                "overall": eval_result.overall,
                "summary": eval_result.summary,
                "trace_id": eval_result.trace_id,
                "trace_url": eval_result.trace_url,
                "run_url": eval_result.trace_url,
            },
        ))
    else:
        yield _sse_format(SSEEvent(
            event_type="langfuse_eval",
            agent_name="langfuse",
            status="complete",
            message="📋 STAGE 07 — LLM Eval skipped (no Langfuse API keys configured).",
            timestamp=_now(),
            session_id=session_id,
            data={"overall": 0, "summary": "Evaluation skipped."},
        ))
    await asyncio.sleep(0.3)

    yield _sse_format(SSEEvent(
        event_type="agent_complete",
        agent_name="langfuse",
        status="complete",
        message="✅ STAGE 07 — LLM Eval (Langfuse) COMPLETE.",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.3)

    # ══════════════════════════════════════════════════════════════════
    # POST-PIPELINE: Visual Screenshots + Project Scaffolding (.zip)
    # ══════════════════════════════════════════════════════════════════

    screenshots_to_serve = {}
    if pw_score:
        if pw_score.original_screenshot:
            screenshots_to_serve["original"] = pw_score.original_screenshot
        if pw_score.generated_screenshot:
            screenshots_to_serve["generated"] = pw_score.generated_screenshot

    if screenshots_to_serve:
        _session_screenshots[session_id] = screenshots_to_serve
        for name, screenshot_path in screenshots_to_serve.items():
            yield _sse_format(SSEEvent(
                event_type="visual_validation",
                agent_name="orchestrator",
                status="active",
                message=f"  📸 Screenshot captured: {name}",
                timestamp=_now(),
                session_id=session_id,
                data={
                    "component_name": name,
                    "screenshot_url": f"/api/screenshots/{session_id}/{name}",
                },
            ))
            await asyncio.sleep(0.1)

    yield _sse_format(SSEEvent(
        event_type="agent_progress",
        agent_name="orchestrator",
        status="active",
        message="📦 SCAFFOLDER — Packaging project as downloadable .zip...",
        timestamp=_now(),
        session_id=session_id,
    ))
    await asyncio.sleep(0.3)

    try:
        zip_path = await asyncio.to_thread(
            scaffolder.scaffold, result, session_id
        )
        _session_zips[session_id] = zip_path

        zip_size_kb = zip_path.stat().st_size / 1024
        yield _sse_format(SSEEvent(
            event_type="zip_ready",
            agent_name="orchestrator",
            status="complete",
            message=f"✅ Project zip ready: {zip_path.name} ({zip_size_kb:.1f} KB)",
            timestamp=_now(),
            session_id=session_id,
            data={
                "download_url": f"/api/download/{session_id}",
                "file_name": zip_path.name,
                "size_bytes": zip_path.stat().st_size,
            },
        ))
    except Exception as exc:
        yield _sse_format(SSEEvent(
            event_type="error",
            agent_name="orchestrator",
            status="error",
            message=f"⚠️ Zip packaging failed: {exc}",
            timestamp=_now(),
            session_id=session_id,
        ))
    await asyncio.sleep(0.3)

    # ── Pipeline Complete ──────────────────────────────────────────────
    yield _sse_format(SSEEvent(
        event_type="pipeline_complete",
        agent_name="orchestrator",
        status="complete",
        message=f"🎯 MISSION COMPLETE — 07-Stage Pipeline finished. {len(result.files)} React + Tailwind components from {len(parsed.html_elements)} HTML elements. Fidelity: {pw_score.score if pw_score else 'N/A'}/100. All systems nominal.",
        timestamp=_now(),
        session_id=session_id,
        data={
            "total_components": len(component_map.components),
            "total_files": len(result.files),
            "total_edges": len(component_map.edges),
            "root": component_map.root_component_id,
            "download_url": f"/api/download/{session_id}",
            "screenshot_count": len(screenshots_to_serve),
            "debug_loops": debug_loop_count,
            "validation_passed": validation_passed,
            "fidelity_score": pw_score.score if pw_score else 0,
            "fidelity_breakdown": pw_score.breakdown if pw_score else {},
            "langfuse_overall": eval_result.overall if eval_result else 0,
            "langfuse_summary": eval_result.summary if eval_result else "",
            "langfuse_eval": eval_result.model_dump() if eval_result else {},
        },
    ))

    graphiti.close()


# ── Routes ─────────────────────────────────────────────────────────────────

@app.post("/api/migrate")
async def migrate(req: MigrateRequest):
    """Stream SSE events for the entire migration pipeline."""
    if not req.pairs and not req.zip_data:
        raise HTTPException(status_code=400, detail="pairs or zip_data is required")

    return StreamingResponse(
        _migration_stream(req),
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
        "agents": ["parser", "component", "codegen", "validator", "debugger", "playwright", "langfuse"],
        "pipeline_stages": 7,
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


@app.get("/api/download/{session_id}")
async def download_project(session_id: str):
    """Download the generated project as a .zip file."""
    zip_path = _session_zips.get(session_id)
    if not zip_path or not zip_path.exists():
        raise HTTPException(status_code=404, detail="No zip found for this session.")
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=zip_path.name,
    )


@app.get("/api/screenshots/{session_id}/{component}")
async def get_screenshot(session_id: str, component: str):
    """Serve a Playwright-captured component screenshot."""
    screenshots = _session_screenshots.get(session_id, {})
    screenshot_path = screenshots.get(component)
    if not screenshot_path or not Path(screenshot_path).exists():
        raise HTTPException(status_code=404, detail="Screenshot not found.")
    return FileResponse(
        path=screenshot_path,
        media_type="image/png",
        filename=f"{component}.png",
    )
