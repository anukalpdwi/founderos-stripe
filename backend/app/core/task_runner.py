"""
TaskRunner — Background Mission Execution Engine

Executes persistent tasks in the background while updating step-level state,
emitting SSE events, handling graceful cancellation, and recording ATXP transactions.
"""

import asyncio
import logging
import time
from typing import Any, Dict, Optional

from app.core.task_manager import (
    PersistentTaskManager,
    TaskCancelledException,
    TaskStatus,
    task_manager,
)
from app.agents.outreach_graph_v2 import run_outreach_pipeline_v2
from app.agents.protocols import ATXPLedger, ATXPTransaction

logger = logging.getLogger("founderos.task_runner")


class MissionRunner:
    """
    Executes high-level founder goals in persistent background tasks.
    Routes strictly according to the validated ExecutionPlan capability.
    """

    @classmethod
    async def run_task(cls, task_id: str, payload: Dict[str, Any]) -> None:
        """Unified dispatcher that routes a persistent task to the authorized capability."""
        capability = str(payload.get("capability") or "outreach").lower()
        if capability == "lead_discovery":
            await cls.run_lead_discovery_task(task_id, payload)
        elif capability == "research":
            await cls.run_research_task(task_id, payload)
        else:
            await cls.run_outreach_task(task_id, payload)

    @classmethod
    async def run_lead_discovery_task(cls, task_id: str, payload: Dict[str, Any]) -> None:
        """Execute a scoped lead discovery mission (no outreach drafting or email sending)."""
        user_id = payload.get("user_id", "default_founder")
        goal = payload.get("campaign_goal", "")
        logger.info(f"🔎 MissionRunner: Starting lead_discovery task {task_id} for goal: {goal[:80]}")

        try:
            task_manager.start_step(task_id, 1, "Understanding ICP & Discovery Criteria")
            if task_manager.is_cancelled(task_id):
                raise TaskCancelledException(f"Task {task_id} cancelled.")
            task_manager.complete_step(task_id, 1, output_summary="Scope: Lead Discovery Only", duration_sec=0.1)

            task_manager.start_step(task_id, 2, "Searching & Verifying Real Leads")
            t0 = time.time()
            from app.agents.jarvis import jarvis
            response_text, _agent_used, metadata = await jarvis._handle_lead_generation(
                user_id=user_id,
                message=goal,
                context="",
                conversation_id=None,
            )
            dur = round(time.time() - t0, 2)
            leads = (metadata or {}).get("leads", [])
            sources = (metadata or {}).get("sources_used", [])
            if not sources and leads:
                sources = [l.get("source_url") for l in leads if isinstance(l, dict) and l.get("source_url")]

            task_manager.complete_step(
                task_id, 2,
                output_summary=f"Discovered {len(leads)} verified leads",
                duration_sec=dur,
            )

            deliverable = {
                "type": "lead_list",
                "criteria": goal,
                "leads": leads,
                "summary": response_text,
                "prospect_research": {
                    "sources_used": sources,
                },
                "is_blocked": False,
                "quality_blocked": False,
            }

            task_manager.complete_task(
                task_id=task_id,
                deliverable=deliverable,
                is_degraded=(len(leads) == 0),
                requires_approval=False,
            )
        except TaskCancelledException as e:
            logger.info(f"🛑 MissionRunner: Lead discovery task {task_id} cancelled: {e}")
            task_manager.request_cancellation(task_id)
        except Exception as e:
            logger.error(f"❌ MissionRunner: Lead discovery task {task_id} failed: {e}", exc_info=True)
            task_manager.fail_task(task_id, f"Lead discovery failed: {str(e)}")

    @classmethod
    async def run_research_task(cls, task_id: str, payload: Dict[str, Any]) -> None:
        """Execute a scoped research/analysis mission (no outreach drafting or email sending)."""
        user_id = payload.get("user_id", "default_founder")
        goal = payload.get("campaign_goal", "")
        logger.info(f"📚 MissionRunner: Starting research task {task_id} for goal: {goal[:80]}")

        try:
            task_manager.start_step(task_id, 1, "Gathering Grounded Market Intelligence")
            t0 = time.time()
            from app.agents.jarvis import jarvis
            response_text, _agent_used, metadata = await jarvis._handle_market_research(
                user_id=user_id,
                message=goal,
                details={"query": goal},
                context="",
                conversation_id=None,
            )
            dur = round(time.time() - t0, 2)
            sources = (metadata or {}).get("sources_used", [])
            task_manager.complete_step(task_id, 1, output_summary=f"Synthesized {len(sources)} sources", duration_sec=dur)

            deliverable = {
                "type": "research_report",
                "query": goal,
                "summary": response_text,
                "prospect_research": {
                    "sources_used": sources,
                },
                "is_blocked": False,
                "quality_blocked": False,
            }
            task_manager.complete_task(
                task_id=task_id,
                deliverable=deliverable,
                is_degraded=False,
                requires_approval=False,
            )
        except TaskCancelledException as e:
            logger.info(f"🛑 MissionRunner: Research task {task_id} cancelled: {e}")
            task_manager.request_cancellation(task_id)
        except Exception as e:
            logger.error(f"❌ MissionRunner: Research task {task_id} failed: {e}", exc_info=True)
            task_manager.fail_task(task_id, f"Research failed: {str(e)}")

    @classmethod
    async def run_outreach_task(cls, task_id: str, payload: Dict[str, Any]) -> None:
        """
        Background worker executing an outreach task through the 4-step verified pipeline.
        """
        user_id = payload.get("user_id", "default_founder")
        company_name = (payload.get("company_name") or "").strip()
        person_name = (payload.get("person_name") or "").strip()
        role = payload.get("role", "Executive")
        campaign_goal = payload.get("campaign_goal", "Book exploratory call")
        tone = payload.get("tone", "professional")
        additional_context = payload.get("additional_context", "")
        recipient_email = payload.get("recipient_email", "")

        if not (company_name or person_name or recipient_email):
            # Try semantic LLM extraction before asking the user
            try:
                from app.core.intent_planner import IntentPlanner
                from app.agents.jarvis import jarvis
                llm_plan = await IntentPlanner.plan_with_llm(
                    goal=campaign_goal,
                    llm_callable=jarvis._call_ai if (jarvis.gemini_model or jarvis.groq_client or jarvis.anthropic_client) else None,
                )
                company_name = (llm_plan.entities.get("company_name") or "").strip()
                person_name = (llm_plan.entities.get("person_name") or "").strip()
            except Exception:
                pass

        if not (company_name or person_name or recipient_email):
            # Instinctive Clarification: ask the user instead of crashing with an error
            task_manager.complete_task(
                task_id=task_id,
                deliverable={
                    "type": "clarification",
                    "question": (
                        "I want to make sure I reach the right person with the right context. "
                        "Who would you like me to outreach to (name, company, or email), and is there a specific angle you'd like me to highlight?"
                    ),
                    "missing_fields": ["target_entity"],
                    "is_blocked": False,
                },
                is_degraded=False,
                requires_approval=False,
            )
            return

        # Enrich missing company_name from stored CRM prospects if person_name was given
        if person_name and not company_name:
            from app.intelligence.contact_discovery import ContactDiscoveryEngine
            stored = ContactDiscoveryEngine._lookup_stored_prospect_channels(person_name, "")
            if stored.get("company_name"):
                company_name = stored["company_name"]
            if not recipient_email and stored.get("email"):
                recipient_email = stored["email"]

        if not company_name and person_name:
            # Individual / angel investor without a single primary company
            company_name = person_name
        if not person_name:
            person_name = f"{company_name} {role}" if role else f"{company_name} Founder"
        intent_type = payload.get("intent_type")
        if not intent_type:
            from app.core.goal_parser import extract_intent_from_goal
            intent_type = extract_intent_from_goal(campaign_goal)["intent_type"]

        logger.info(f"🚀 MissionRunner: Starting outreach task {task_id} for {person_name} at {company_name} (intent: {intent_type})")

        try:
            # ─── Step 1: Target Research & Provenance ───
            t0 = time.time()
            step_name = f"Researching {person_name} & {company_name}"
            task_manager.start_step(task_id, 1, step_name)

            if task_manager.is_cancelled(task_id):
                raise TaskCancelledException(f"Task {task_id} cancelled.")

            # Run full pipeline with step-level tracking
            # Note: run_outreach_pipeline_v2 executes the integrated research, strategy, writer, and critic nodes
            result = await run_outreach_pipeline_v2(
                user_id=user_id,
                company_name=company_name,
                person_name=person_name,
                role=role,
                campaign_goal=campaign_goal,
                intent_type=intent_type,
                tone=tone,
                additional_context=additional_context,
                recipient_email=recipient_email,
            )

            if task_manager.is_cancelled(task_id):
                raise TaskCancelledException(f"Task {task_id} cancelled during execution.")

            stage_latencies = result.get("stage_latencies", {})
            research_sec = stage_latencies.get("research_sec", 0.0)
            task_manager.complete_step(
                task_id, 1,
                output_summary=f"Found {len(result.get('prospect_research', {}).get('sources_used', []))} verified sources",
                duration_sec=research_sec
            )

            # ─── Step 2: Strategic Engagement Angle ───
            if task_manager.is_cancelled(task_id):
                raise TaskCancelledException(f"Task {task_id} cancelled.")

            strat_sec = stage_latencies.get("strategist_sec", 0.0)
            task_manager.start_step(task_id, 2, "Formulating Engagement Strategy")
            strat = result.get("engagement_strategy", {})
            chosen_strat = strat.get("chosen_strategy", "Value proposition")
            task_manager.complete_step(
                task_id, 2,
                output_summary=f"Strategy: {chosen_strat}",
                duration_sec=strat_sec
            )

            # ─── Step 3: Fast 1-Pass Writing ───
            if task_manager.is_cancelled(task_id):
                raise TaskCancelledException(f"Task {task_id} cancelled.")

            writer_sec = stage_latencies.get("writer_sec", 0.0)
            task_manager.start_step(task_id, 3, "Drafting Personalized Outreach & Follow-ups")
            draft = result.get("email_draft", {})
            task_manager.complete_step(
                task_id, 3,
                output_summary=f"Subject: {draft.get('subject', 'Untitled')}",
                duration_sec=writer_sec
            )

            # ─── Step 4: Quality Gate & Evidence Verification ───
            if task_manager.is_cancelled(task_id):
                raise TaskCancelledException(f"Task {task_id} cancelled.")

            critic_sec = stage_latencies.get("critic_sec", 0.0)
            task_manager.start_step(task_id, 4, "Verifying Factual Grounding & Quality Gate")
            critique = result.get("critique", {})
            verdict = critique.get("verdict", "pass")
            grounding = result.get("grounding", {})
            task_manager.complete_step(
                task_id, 4,
                output_summary=f"Verdict: {verdict.upper()} | Score: {critique.get('overall_score', 10.0)}/10",
                duration_sec=critic_sec
            )

            # Assemble structured deliverable
            deliverable = {
                "type": "email_outreach",
                "target": {
                    "company": company_name,
                    "person": person_name,
                    "role": role,
                    "recipient_email": recipient_email,
                },
                "email_draft": draft,
                "followups": result.get("followups", []),
                "critique": critique,
                "grounding": grounding,
                "prospect_research": {
                    "company_summary": result.get("prospect_research", {}).get("company_summary", ""),
                    "sources_used": result.get("prospect_research", {}).get("sources_used", []),
                    "evidence_coverage_score": result.get("prospect_research", {}).get("evidence_coverage_score", 1.0),
                },
                "engagement_strategy": strat,
                "stage_latencies": stage_latencies,
            }

            # ─── Omnichannel Contact Discovery & Adaptive Channel Decision ───
            from app.intelligence.contact_discovery import ContactDiscoveryEngine, DiscoveryMethod, VerificationStatus
            from app.intelligence.outreach_validator import OutreachValidationGate

            logger.info(
                f"🔍 MissionRunner: Running omnichannel contact discovery for {person_name} at {company_name}..."
            )
            contact_discovery_res = await ContactDiscoveryEngine.discover_omnichannel(
                person_name=person_name,
                company_name=company_name,
                role=role,
                research_data=result.get("prospect_research", {}),
                explicit_email=recipient_email,
            )
            deliverable["contact_discovery"] = contact_discovery_res.model_dump()
            deliverable["channels"] = contact_discovery_res.channels
            deliverable["recommended_channel"] = contact_discovery_res.recommended_channel
            deliverable["unavailable_reasons"] = contact_discovery_res.unavailable_reasons

            if contact_discovery_res.is_usable and contact_discovery_res.discovered_email:
                recipient_email = contact_discovery_res.discovered_email

            # Validate recipient email deterministically — NEVER invent or fabricate an address
            rec_val = OutreachValidationGate.validate_recipient_email(
                recipient_email,
                company_name=company_name,
                person_name=person_name
            )
            is_recipient_missing = not rec_val.is_valid
            recommended_channel = contact_discovery_res.recommended_channel or ("email" if not is_recipient_missing else "none")
            deliverable["channel"] = "email" if not is_recipient_missing else recommended_channel
            deliverable["email_missing"] = is_recipient_missing

            # Generate LLM-crafted channel-specific message when falling back to LinkedIn / X / Instagram / Contact Page
            if is_recipient_missing and recommended_channel in {"linkedin", "x", "instagram", "contact_page"}:
                first_name = person_name.split()[0] if person_name else "there"
                hook = (
                    result.get("engagement_strategy", {}).get("hook")
                    or result.get("prospect_research", {}).get("company_summary", "")[:180]
                    or f"what you're building at {company_name}"
                ).strip().rstrip(".")
                channel_constraints = {
                    "linkedin": "Write a crisp, high-signal LinkedIn connection note or DM under 280 characters. Peer-to-peer, no buzzwords, no placeholders.",
                    "x": "Write a sharp, natural X (Twitter) DM under 250 characters. Direct, human, no hashtags or buzzwords.",
                    "instagram": "Write a warm, concise Instagram DM under 280 characters.",
                    "contact_page": "Write a clear, concise website contact-form inquiry under 90 words.",
                }.get(recommended_channel, "Write a concise outreach message.")

                channel_body = ""
                try:
                    from app.agents.jarvis import jarvis
                    if jarvis.gemini_model or jarvis.groq_client or jarvis.anthropic_client:
                        ch_prompt = (
                            f"Target: {person_name} ({role} at {company_name})\n"
                            f"Goal: {campaign_goal}\n"
                            f"Verified Hook/Research: {hook}\n"
                            f"Constraint: {channel_constraints}\n"
                            f"Return ONLY the message text—no quotes, no subject line, no placeholders."
                        )
                        raw_ch = await jarvis._call_ai(ch_prompt)
                        cleaned_ch = str(raw_ch or "").strip().strip('"').strip("'")
                        if cleaned_ch and "trouble connecting" not in cleaned_ch.lower() and "[" not in cleaned_ch:
                            channel_body = cleaned_ch[:295] if recommended_channel in {"linkedin", "x", "instagram"} else cleaned_ch
                except Exception as ch_err:
                    logger.warning(f"Channel LLM copy fallback used for {recommended_channel}: {ch_err}")

                if not channel_body:
                    if recommended_channel == "linkedin":
                        channel_body = (
                            f"Hi {first_name} — {hook}. "
                            f"Building FounderOS-AI to automate GTM, lead research, and ops for founders. "
                            f"Would love to connect."
                        )[:295]
                    elif recommended_channel == "x":
                        channel_body = (
                            f"Hey {first_name}, impressive momentum at {company_name}. "
                            f"Built FounderOS-AI as an AI co-founder for GTM & ops—worth a quick look?"
                        )[:275]
                    else:
                        channel_body = draft.get("body", "")

                deliverable["channel_draft"] = {
                    "channel": recommended_channel,
                    "subject": f"{recommended_channel.title()} message for {person_name}",
                    "body": channel_body,
                    "target_url": contact_discovery_res.channels.get(recommended_channel, {}).get("value", ""),
                }

            # Initialize Version History (v1)
            deliverable["version_history"] = [
                {
                    "version": 1,
                    "channel": deliverable["channel"],
                    "subject": draft.get("subject", ""),
                    "body": (deliverable.get("channel_draft", {}).get("body") if is_recipient_missing and deliverable.get("channel_draft") else draft.get("body", "")),
                    "source": "initial_generation",
                    "instruction": campaign_goal,
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            ]

            # ─── Quality Gate Enforcement + 1-Pass Auto-Repair ───
            verdict_str = str(critique.get("verdict", "pass")).lower()
            overall_score = float(critique.get("overall_score", 10.0) or 0.0)
            is_quality_rejected = (verdict_str == "rejected") or (overall_score < 5.0)

            if is_quality_rejected:
                # Attempt 1 bounded automatic repair using the exact Quality Gate issues
                try:
                    from app.agents.jarvis import jarvis
                    from app.intelligence.quality_gate import QualityGate
                    if jarvis.gemini_model or jarvis.groq_client or jarvis.anthropic_client:
                        issues_list = critique.get("issues", [])
                        issues_text = "; ".join(
                            i.get("issue", str(i)) if isinstance(i, dict) else str(i) for i in issues_list
                        )
                        repair_prompt = (
                            f"Fix this outreach email for {person_name} ({company_name}) so it passes all quality & grounding checks.\n"
                            f"Issues to fix: {issues_text}\n"
                            f"Verified research summary: {result.get('prospect_research', {}).get('company_summary', '')}\n"
                            f"Goal: {campaign_goal}\n"
                            f"Current Subject: {draft.get('subject', '')}\n"
                            f"Current Body:\n{draft.get('body', '')}\n\n"
                            f"Rules: Remove any unverified claims/funding rounds not in the research summary, "
                            f"never use placeholders like [First Name], address {person_name.split()[0]} directly, "
                            f"and keep it sharp and persuasive.\n"
                            f"Return ONLY valid JSON: {{\"subject\": \"...\", \"body\": \"...\"}}"
                        )
                        raw_rep = await jarvis._call_ai(repair_prompt)
                        import json as _json, re as _re
                        m_rep = _re.search(r"\{.*\}", str(raw_rep), _re.DOTALL)
                        if m_rep:
                            parsed_rep = _json.loads(m_rep.group(0))
                            if parsed_rep.get("subject") and parsed_rep.get("body"):
                                draft["subject"] = str(parsed_rep["subject"]).strip()
                                draft["body"] = str(parsed_rep["body"]).strip()
                                deliverable["email_draft"] = draft
                                qg_rep = QualityGate.evaluate(
                                    prospect_research=result.get("prospect_research", {}),
                                    draft_subject=draft["subject"],
                                    draft_body=draft["body"],
                                    followups=result.get("followups", []),
                                    campaign_goal=campaign_goal,
                                    intent_type=intent_type,
                                )
                                critique = qg_rep.model_dump()
                                deliverable["critique"] = critique
                                verdict_str = str(critique.get("verdict", "pass")).lower()
                                overall_score = float(critique.get("overall_score", 10.0) or 0.0)
                                is_quality_rejected = (verdict_str == "rejected") or (overall_score < 5.0)
                                if deliverable.get("version_history"):
                                    deliverable["version_history"].append({
                                        "version": len(deliverable["version_history"]) + 1,
                                        "channel": deliverable["channel"],
                                        "subject": draft["subject"],
                                        "body": draft["body"],
                                        "source": "quality_auto_repair",
                                        "instruction": "Automatic Quality Gate repair",
                                        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                    })
                except Exception as rep_err:
                    logger.warning(f"Quality auto-repair skipped: {rep_err}")

            if is_quality_rejected:
                deliverable["quality_blocked"] = True
                deliverable["is_blocked"] = True
                deliverable["blocker"] = "quality_gate_rejected"
                deliverable["blocker_reason"] = (
                    f"Quality Gate flagged this draft (Score: {overall_score}/10). "
                    f"{critique.get('feedback', 'Edit or click Auto-Fix before sending.')}"
                )
                deliverable["target"]["recipient_email"] = recipient_email
                deliverable["recipient_email"] = recipient_email

                # Still propose ATXP transaction & keep status waiting_for_approval (NOT completed!)
                # so Edit, Revise, Add Email, Alternative Channel, and Send (after fix) remain active.
                txn_idempotency = f"atxp_{task_id}_send"
                txn = ATXPTransaction(
                    user_id=user_id,
                    agent="DeepOutreachWriterAgent",
                    type="email_send" if not is_recipient_missing else "social_outreach",
                    payload={
                        "to": recipient_email,
                        "subject": draft.get("subject", ""),
                        "body": draft.get("body", ""),
                        "task_id": task_id,
                    },
                    requires_approval=True,
                    description=f"Outreach to {person_name} ({company_name}) — Quality Review Required",
                    correlation_id=task_id,
                    idempotency_key=txn_idempotency,
                )
                proposed_txn = ATXPLedger.propose(txn)
                deliverable["atxp_transaction_id"] = proposed_txn.id

                logger.warning(
                    f"⛔ MissionRunner: Quality Gate REJECTED task {task_id} "
                    f"(verdict={verdict_str}, score={overall_score}). Kept in waiting_for_approval for revision."
                )
                task_manager.complete_task(
                    task_id=task_id,
                    deliverable=deliverable,
                    is_degraded=True,
                    requires_approval=True,
                )
                return

            if is_recipient_missing and recommended_channel == "none":
                # Explain the limitation transparently — no verified email AND no alternative channel
                logger.warning(
                    f"⚠️ MissionRunner: No verified email or alternative channel found for {person_name} at {company_name}."
                )
                deliverable["is_blocked"] = True
                deliverable["blocker"] = "no_contact_channel"
                deliverable["blocker_reason"] = (
                    f"No verified email, social profile, or official contact page was found for {person_name} at {company_name}. "
                    f"Research and draft preserved. Add an email address or profile link before approval."
                )
                deliverable["missing_fields"] = ["recipient_email"]
                deliverable["target"]["recipient_email"] = ""
                deliverable["recipient_email"] = ""

                txn_idempotency = f"atxp_{task_id}_send"
                txn = ATXPTransaction(
                    user_id=user_id,
                    agent="DeepOutreachWriterAgent",
                    type="email_send",
                    payload={
                        "to": "",
                        "subject": draft.get("subject", ""),
                        "body": draft.get("body", ""),
                        "task_id": task_id,
                    },
                    requires_approval=True,
                    description=f"Outreach to {person_name} ({company_name}) — Awaiting Contact Channel",
                    correlation_id=task_id,
                    idempotency_key=txn_idempotency,
                )
                proposed_txn = ATXPLedger.propose(txn)
                deliverable["atxp_transaction_id"] = proposed_txn.id

            elif is_recipient_missing and recommended_channel != "none":
                # Adaptive fallback: verified alternative channel found!
                alt_url = contact_discovery_res.channels.get(recommended_channel, {}).get("value", "")
                alt_body = deliverable.get("channel_draft", {}).get("body", draft.get("body", ""))
                deliverable["is_blocked"] = False
                deliverable["blocker"] = "email_unavailable_alternative_ready"
                deliverable["blocker_reason"] = (
                    f"No verified email found for {person_name} ({contact_discovery_res.unavailable_reasons.get('email', 'unverified')}). "
                    f"Recommended channel: {recommended_channel.upper()} ({alt_url}). You can add an email or approve {recommended_channel.title()} outreach."
                )
                deliverable["missing_fields"] = ["recipient_email"]
                deliverable["target"]["recipient_email"] = ""
                deliverable["recipient_email"] = ""

                txn_idempotency = f"atxp_{task_id}_send"
                txn = ATXPTransaction(
                    user_id=user_id,
                    agent="DeepOutreachWriterAgent",
                    type="social_outreach",
                    payload={
                        "channel": recommended_channel,
                        "target_url": alt_url,
                        "subject": f"{recommended_channel.title()} outreach to {person_name}",
                        "body": alt_body,
                        "task_id": task_id,
                    },
                    requires_approval=True,
                    description=f"Send {recommended_channel.title()} outreach to {person_name} ({company_name})",
                    correlation_id=task_id,
                    idempotency_key=txn_idempotency,
                )
                proposed_txn = ATXPLedger.propose(txn)
                deliverable["atxp_transaction_id"] = proposed_txn.id

            else:
                deliverable["is_blocked"] = False
                deliverable["blocker"] = None
                deliverable["blocker_reason"] = None
                deliverable["missing_fields"] = []
                deliverable["target"]["recipient_email"] = recipient_email
                deliverable["recipient_email"] = recipient_email

                # Determine honest description based on verification status
                disc_info = deliverable.get("contact_discovery", {})
                ver_status = disc_info.get("verification_status", "")
                if ver_status == VerificationStatus.VERIFIED:
                    txn_desc = f"Send verified email to {person_name} ({company_name}) — \"{draft.get('subject', '')}\""
                elif ver_status == VerificationStatus.MX_CONFIRMED:
                    txn_desc = f"Send email (MX-confirmed pattern, review required) to {person_name} ({company_name}) — \"{draft.get('subject', '')}\""
                elif ver_status == VerificationStatus.MANUALLY_SUPPLIED:
                    txn_desc = f"Send email (manually supplied, review required) to {person_name} ({company_name}) — \"{draft.get('subject', '')}\""
                else:
                    txn_desc = f"Send email to {person_name} ({company_name}) — \"{draft.get('subject', '')}\""

                # Propose an ATXP transaction so founder can review & approve
                txn_idempotency = f"atxp_{task_id}_send"
                txn = ATXPTransaction(
                    user_id=user_id,
                    agent="DeepOutreachWriterAgent",
                    type="email_send",
                    payload={
                        "to": recipient_email,
                        "subject": draft.get("subject", ""),
                        "body": draft.get("body", ""),
                        "task_id": task_id,
                    },
                    requires_approval=True,
                    description=txn_desc,
                    correlation_id=task_id,
                    idempotency_key=txn_idempotency,
                )
                proposed_txn = ATXPLedger.propose(txn)
                deliverable["atxp_transaction_id"] = proposed_txn.id

            is_degraded = bool(result.get("is_degraded", False))
            # Mark waiting for user approval of side-effect (or input for blocked recipient)
            task_manager.complete_task(
                task_id=task_id,
                deliverable=deliverable,
                is_degraded=is_degraded,
                requires_approval=True,
            )

        except TaskCancelledException as e:
            logger.info(f"🛑 MissionRunner: Outreach task {task_id} aborted cleanly: {e}")
            # Ensure task reflects cancelled state
            task_manager.request_cancellation(task_id)

        except Exception as e:
            logger.error(f"❌ MissionRunner: Outreach task {task_id} failed with error: {e}", exc_info=True)
            task_manager.fail_task(task_id, f"Execution failed: {str(e)}")


mission_runner = MissionRunner()
