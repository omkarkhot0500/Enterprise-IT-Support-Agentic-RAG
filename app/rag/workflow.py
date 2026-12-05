import json
import logging
import re
from typing import Literal
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langchain_tavily import TavilySearch
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import StateGraph, START, END
from app.core.config import get_settings
from app.rag.state import AgentState, RouteDecision, EvidenceGrade
from app.rag.tools import create_ticket
from app.rag.vectorstore import get_retriever

logger = logging.getLogger(__name__)
settings = get_settings()

_llm = None
_web_search = None
_checkpointer = MemorySaver()

# Imp: In LangGraph, each node returns a dictionary of state updates, which LangGraph merges 
# into the shared state and passes to the next node.

# All of the below functions are nodes in the graph



# This function does is: 
# it initializes it and returns the LLM
def llm():
    global _llm
    if _llm is None:
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is missing")
        _llm = ChatGroq(
            model=settings.groq_model,
            temperature=0,
            groq_api_key=settings.groq_api_key,
            max_retries=3,
        )
    return _llm

# This function does is: 
# it initializes it with Tavily Search API key
# and returns the Tavily Search tool
def web_search_tool():
    global _web_search
    if _web_search is None:
        if not settings.tavily_api_key:
            raise RuntimeError("TAVILY_API_KEY is missing")
        _web_search = TavilySearch(
            tavily_api_key=settings.tavily_api_key,
            max_results=5,
            topic="general",
            include_answer=True,
            include_raw_content=False,
        )
    return _web_search

# in simple words what this function does is: 
# it adds a message to the trace list which is a part of the state
def add_trace(state: AgentState, message: str):
    return [*state.get("trace", []), message]

def _prior_messages(state: AgentState):
    messages = state.get("messages", [])
    return messages[:-1] if len(messages) > 1 else []

def _format_history(messages, max_messages: int = 12) -> str:
    if not messages:
        return "No prior conversation."
    lines = []
    for msg in messages[-max_messages:]:
        role = "User" if isinstance(msg, HumanMessage) else "Assistant"
        lines.append(f"{role}: {msg.content}")
    return "\n".join(lines)

def _troubleshooting_context(state: AgentState) -> str:
    parts = []
    if state.get("active_issue"):
        parts.append(f"Active IT issue: {state['active_issue']}")
    if state.get("suggested_steps"):
        parts.append("Steps previously suggested: " + "; ".join(state["suggested_steps"]))
    if state.get("attempted_steps"):
        parts.append("Steps user already tried: " + "; ".join(state["attempted_steps"]))
    if state.get("created_tickets"):
        ticket_summaries = [
            f"{t['ticket_id']} ({t['issue']}, {t['category']}, {t['priority']}, {t['status']})"
            for t in state["created_tickets"]
        ]
        parts.append("Tickets already created in this conversation: " + "; ".join(ticket_summaries))
    return "\n".join(parts)

def _extract_steps(text: str) -> list[str]:
    steps = []
    for line in text.splitlines():
        match = re.match(r"^\s*(?:\d+[.)]|[-*•])\s+(.+?)\s*$", line)
        if match:
            step = re.sub(r"\*\*(.+?)\*\*", r"\1", match.group(1)).strip()
            if step and step not in steps:
                steps.append(step)
    return steps

def _merge_unique(existing: list[str], additions: list[str]) -> list[str]:
    merged = list(existing)
    for item in additions:
        if item and item not in merged:
            merged.append(item)
    return merged

def _contextualize_query(state: AgentState) -> str:
    prior = _prior_messages(state)
    if not prior:
        return state["question"]
    history_text = _format_history(prior)
    ts_context = _troubleshooting_context(state)
    try:
        rewritten = llm().invoke(f"""
Rewrite the latest user message into a clear, standalone search query for an enterprise IT knowledge base.
Use the conversation history and active IT issue to resolve references like "it", "that issue", "those steps", or "still not connecting".
If the message is already standalone, return it concisely without changing its intent.
Do not answer the question. Return only the standalone query text.

Conversation history:
{history_text}
{ts_context}

Latest user message: {state['question']}
""").content.strip()
        return rewritten or state["question"]
    except Exception as exc:
        logger.warning(f"Query contextualization skipped due to: {exc}")
        return state["question"]

# This function does is: 
# it uses LLM to decide whether the question should be answered from the knowledge base or directly
def route_question(state: AgentState):
    prior = _prior_messages(state)
    history_text = _format_history(prior)
    ts_context = _troubleshooting_context(state)
    existing_issue = state.get("active_issue", "")
    existing_suggested = state.get("suggested_steps", [])
    existing_attempted = state.get("attempted_steps", [])
    tried_previous = False
    active_issue = existing_issue
    try:
        router = llm().with_structured_output(RouteDecision, method="json_mode")
        decision = router.invoke(f"""
You route messages for an enterprise IT support assistant.
Consider the full conversation history before choosing a route.

Use "kb" for:
- Questions about company IT policies, VPN, password reset, MFA, laptop setup, software access, security, email, devices, troubleshooting, or technology support.
- Follow-up IT troubleshooting messages asking what to do next or reporting that suggested steps failed (e.g., "I tried all the steps you suggested, but it is still not connecting").

Use "direct" for:
- Greetings, thanks, casual chat, or personal statements (e.g., sharing name, location, hobbies).
- Questions about the conversation itself, previously shared personal details, previous messages, what issue was mentioned, what steps were already tried, or what is currently being discussed (e.g., "what is my name", "where am I from", "what do I like", "what are we talking about", "what is the topic we are discussing", "what issue am I facing", "what steps have I already tried").

Conversation history:
{history_text}
{ts_context}

Latest message: {state['question']}
Return valid JSON with keys "route" ("kb" or "direct"), "active_issue" (string), and "tried_previous_steps" (boolean), like {{"route":"direct","active_issue":"","tried_previous_steps":false}}.
""")
        route = decision.route if decision else "kb"
        if decision and decision.active_issue.strip():
            active_issue = decision.active_issue.strip()
        if decision and decision.tried_previous_steps:
            tried_previous = True
    except Exception as exc:
        logger.warning(f"Routing fallback to 'kb' due to: {exc}")
        route = "kb"

    attempted_steps = list(existing_attempted)
    if tried_previous and existing_suggested:
        attempted_steps = _merge_unique(attempted_steps, existing_suggested)

    return {
        "source_used": route,
        "active_issue": active_issue,
        "attempted_steps": attempted_steps,
        "trace": add_trace(state, f"Router → {route.upper()}"),
    }

# This function does is: 
# it checks if the source_used is 'kb' and decides the next step
def route_after_router(state: AgentState) -> Literal["retrieve_kb", "direct_answer"]:
    return "retrieve_kb" if state["source_used"] == "kb" else "direct_answer"

# This function does is: 
# it retrieves documents from Pinecone based on the current query
def retrieve_kb(state: AgentState):
    query = state["current_query"]
    trace_updates = []
    if state.get("retry_count", 0) == 0 and _prior_messages(state):
        contextualized = _contextualize_query(state)
        if contextualized and contextualized != query:
            query = contextualized
            trace_updates.append(f"Contextualized query → {query}")
    docs = get_retriever().invoke(query)
    trace = [*state.get("trace", []), *trace_updates, f"Private KB retrieval → {len(docs)} chunks"]
    return {"current_query": query, "kb_docs": docs, "trace": trace}

# This function does is: 
# it grades the retrieved documents for relevance
def grade_kb(state: AgentState):
    history_text = _format_history(_prior_messages(state))
    ts_context = _troubleshooting_context(state)
    try:
        grader = llm().with_structured_output(EvidenceGrade, method="json_mode")
        context = "\n\n".join(f"Source: {d.metadata.get('source','unknown')}\n{d.page_content}" for d in state["kb_docs"])
        grade_obj = grader.invoke(f"""
You grade evidence for an enterprise IT support assistant.
Conversation history:
{history_text}
{ts_context}

Latest question: {state['question']}
Search query used: {state['current_query']}
Private company KB evidence:\n{context}
Return good if the evidence is sufficient to answer confidently and specifically (including next steps or escalation guidance when prior steps failed).
Otherwise return weak. JSON: {{"grade":"good"}} or {{"grade":"weak"}}.
""")
        grade = grade_obj.grade if grade_obj else "weak"
    except Exception as exc:
        logger.warning(f"KB evidence grading fallback to 'weak' due to: {exc}")
        grade = "weak"
    return {"kb_grade": grade, "trace": add_trace(state, f"KB evidence grade → {grade.upper()}")}

# This function does is: 
# it checks if the kb_grade is 'good' or 'weak' and decides the next step
def after_kb(state: AgentState) -> Literal["generate_from_kb", "search_web"]:
    return "generate_from_kb" if state["kb_grade"] == "good" else "search_web"

# This function does is: 
# it uses Tavily Search to search the web for the current query
def search_web(state: AgentState):
    result = web_search_tool().invoke({"query": state["current_query"]})
    lines, citations = [], []
    if isinstance(result, dict):
        if result.get("answer"):
            lines.append("Search answer: " + result["answer"])
        for item in result.get("results", []):
            title, url, content = item.get("title", ""), item.get("url", ""), item.get("content", "")
            lines.append(f"Title: {title}\nURL: {url}\nContent: {content}")
            citations.append({"title": title or url, "url": url, "type": "web"})
    else:
        lines.append(str(result))
    return {
        "web_results": "\n\n".join(lines),
        "citations": citations,
        "source_used": "web",
        "trace": add_trace(state, "Web fallback → Tavily search"),
    }

# This function does is: 
# it grades the web results for relevance
def grade_web(state: AgentState):
    history_text = _format_history(_prior_messages(state))
    ts_context = _troubleshooting_context(state)
    try:
        grader = llm().with_structured_output(EvidenceGrade, method="json_mode")
        grade_obj = grader.invoke(f"""
Conversation history:
{history_text}
{ts_context}

Latest question: {state['question']}
Search query used: {state['current_query']}
Web evidence:\n{state['web_results']}
Return good if the evidence is sufficient and directly relevant; otherwise weak.
Return valid JSON like {{"grade":"good"}}.
""")
        grade = grade_obj.grade if grade_obj else "weak"
    except Exception as exc:
        logger.warning(f"Web evidence grading fallback to 'weak' due to: {exc}")
        grade = "weak"
    return {"web_grade": grade, "trace": add_trace(state, f"Web evidence grade → {grade.upper()}")}

# This function does is: 
# it checks if the web_grade is 'good' or 'weak' and decides the next step
def after_web(state: AgentState) -> Literal["generate_from_web", "rewrite_query", "insufficient"]:
    if state["web_grade"] == "good":
        return "generate_from_web"
    if state["retry_count"] < settings.max_retries:
        return "rewrite_query"
    return "insufficient"

# This function does is: 
# it rewrites the query for better private knowledge retrieval and vendor web search
def rewrite_query(state: AgentState):
    history_text = _format_history(_prior_messages(state))
    ts_context = _troubleshooting_context(state)
    rewritten = llm().invoke(f"""
Rewrite this IT support question into a standalone query for better private knowledge retrieval and vendor web search.
Use the conversation history to resolve references, preserve intent, add useful technical keywords, do not answer, return only the query.
Conversation history:
{history_text}
{ts_context}

Latest question: {state['question']}
""").content.strip()
    return {
        "current_query": rewritten,
        "retry_count": state["retry_count"] + 1,
        "trace": add_trace(state, f"Query rewrite → {rewritten}"),
    }

# This function does is: 
# it generates the answer from the private knowledge base
def generate_from_kb(state: AgentState):
    history_text = _format_history(_prior_messages(state))
    ts_context = _troubleshooting_context(state)
    context = "\n\n".join(f"[Source: {d.metadata.get('source','unknown')}]\n{d.page_content}" for d in state["kb_docs"])
    answer = llm().invoke(f"""
You are an enterprise IT support copilot. Answer ONLY from the private company KB below and facts already established in the conversation history.
Be concise, actionable, and safe. If steps are present, present them clearly.
Do NOT repeat troubleshooting steps the user has already tried or confirmed attempting; acknowledge them briefly and provide only remaining/next steps or escalation guidance from the private KB.
Do not invent policy details. Mention that the answer is based on the company's private knowledge base.

Conversation history:
{history_text}
{ts_context}

Latest question: {state['question']}

Private KB:
{context}
""").content
    citations = []
    seen = set()
    for d in state["kb_docs"]:
        src = d.metadata.get("source", "Private KB")
        if src not in seen:
            seen.add(src)
            citations.append({"title": src.split("/")[-1], "url": "", "type": "private_kb"})
    suggested_steps = _merge_unique(state.get("suggested_steps", []), _extract_steps(answer))
    return {
        "messages": [AIMessage(content=answer)],
        "answer": answer,
        "source_used": "private_kb",
        "citations": citations,
        "suggested_steps": suggested_steps,
        "trace": add_trace(state, "Answer generation → PRIVATE KB"),
    }

# This function does is: 
# it generates the answer from the web search
def generate_from_web(state: AgentState):
    history_text = _format_history(_prior_messages(state))
    ts_context = _troubleshooting_context(state)
    answer = llm().invoke(f"""
You are an enterprise IT support copilot. The private company KB was insufficient.
Answer ONLY from the web evidence below and facts already established in the conversation history.
Do NOT repeat troubleshooting steps the user has already tried; acknowledge them briefly and provide only next steps.
Clearly say this is external web information and may need IT validation before changing company-managed systems.

Conversation history:
{history_text}
{ts_context}

Latest question: {state['question']}

Web evidence:
{state['web_results']}
""").content
    suggested_steps = _merge_unique(state.get("suggested_steps", []), _extract_steps(answer))
    return {
        "messages": [AIMessage(content=answer)],
        "answer": answer,
        "source_used": "web_search",
        "suggested_steps": suggested_steps,
        "trace": add_trace(state, "Answer generation → WEB SEARCH"),
    }

# This function does is: 
# it generates the answer directly without any retrieval
def direct_answer(state: AgentState):
    ts_context = _troubleshooting_context(state)
    system_prompt = (
        "You are a helpful enterprise IT support copilot. "
        "Use the conversation history to remember and accurately use details shared by the user "
        "(such as their name, location, preferences, current IT issue, and troubleshooting steps suggested or tried). "
        "Respond briefly, naturally, and accurately based ONLY on the conversation history. "
        "Never invent facts or troubleshooting steps that were not mentioned in the conversation."
    )
    if ts_context:
        system_prompt += f"\n\nCurrent troubleshooting context:\n{ts_context}"
    messages = [SystemMessage(content=system_prompt), *state.get("messages", [])[-20:]]
    logger.info(
        "direct_answer LLM input | message_count=%d roles=%s",
        len(messages),
        [type(m).__name__ for m in messages],
    )
    answer = llm().invoke(messages).content
    return {
        "messages": [AIMessage(content=answer)],
        "answer": answer,
        "source_used": "direct",
        "trace": add_trace(state, "Direct response → no retrieval"),
    }

# This function does is: 
# it returns the answer when the web search is not sufficient
def insufficient(state: AgentState):
    answer = "I couldn't find enough reliable evidence in the company knowledge base or external search to answer confidently. Please contact the IT help desk or provide more details."
    return {
        "messages": [AIMessage(content=answer)],
        "answer": answer,
        "source_used": "insufficient_evidence",
        "trace": add_trace(state, "Stopped → insufficient reliable evidence"),
    }


def _replace_last_ai_message(state: AgentState, content: str) -> AIMessage:
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, AIMessage):
            return AIMessage(id=msg.id, content=content) if msg.id else AIMessage(content=content)
    return AIMessage(content=content)

# This function does is: 
# it evaluates whether the conversation requires creating an IT support ticket 
def evaluate_escalation(state: AgentState):
    history_text = _format_history(state.get("messages", [])[:-1])
    ts_context = _troubleshooting_context(state)
    prompt = f"""
You evaluate whether an enterprise IT support conversation requires creating an IT support ticket via the `create_ticket` tool.

Call `create_ticket` ONLY when one of these is true:
1. Self-service troubleshooting steps have failed or the employee reports the issue still persists after trying them.
2. The employee explicitly requests escalation or asks to open/create an IT support ticket (and the issue is known).
3. The issue clearly requires human IT intervention (such as physical hardware damage/replacement, backend account or network provisioning, locked account after self-service recovery failed, or persistent failure with no remaining self-service fix).

Do NOT call `create_ticket` when:
1. The message is a greeting, thanks, casual chat, or a question about conversation history.
2. The employee is asking a normal informational, policy, or first-time how-to question where troubleshooting has not failed yet and human-only intervention is not required.
3. The employee indicates the issue is resolved or working now.
4. A ticket has ALREADY been created in this conversation for the same unresolved issue (see "Tickets already created in this conversation" below).

Missing-details rule:
If the employee explicitly asks to create a ticket or escalate, AND there is NO clear IT problem described anywhere in the conversation yet, do NOT call `create_ticket`. Instead, reply starting with `CLARIFY: ` followed by a concise question asking for the problem details.

Otherwise, if no ticket should be created, reply ONLY with `NO_TICKET`. Do NOT answer the IT question yourself.

Conversation history:
{history_text}
{ts_context}

Latest user message: {state['question']}
Draft assistant response (from {state.get('source_used', '')}): {state.get('answer', '')}
"""
    try:
        model_with_tools = llm().bind_tools([create_ticket])
        ai_msg = model_with_tools.invoke(prompt)
        tool_calls = getattr(ai_msg, "tool_calls", None) or []
        ticket_call = next((tc for tc in tool_calls if tc.get("name") == "create_ticket"), None)
        if ticket_call:
            return {
                "pending_ticket_call": ticket_call,
                "trace": add_trace(state, "Escalation check → ticket required"),
            }
        text = (ai_msg.content or "").strip()
        if text.upper().startswith("CLARIFY:"):
            clarify_text = text[len("CLARIFY:"):].strip()
            if clarify_text:
                return {
                    "pending_ticket_call": None,
                    "answer": clarify_text,
                    "messages": [_replace_last_ai_message(state, clarify_text)],
                    "trace": add_trace(state, "Escalation check → requested missing details"),
                }
        return {
            "pending_ticket_call": None,
            "trace": add_trace(state, "Escalation check → no ticket needed"),
        }
    except Exception as exc:
        logger.warning("Escalation evaluation skipped due to: %s", exc)
        return {
            "pending_ticket_call": None,
            "trace": add_trace(state, "Escalation check → skipped"),
        }


# This function does is: 
# it checks if there is a pending ticket call and decides the next step
def after_escalation(state: AgentState) -> Literal["create_ticket_tool", "end"]:
    return "create_ticket_tool" if state.get("pending_ticket_call") else "end"

# This function does is: 
# it invokes the create_ticket tool and handles the response, updating the state accordingly 
# this is most imp because it is the final step in the workflow where the ticket is actually created and the user is informed
# how it works is that it checks if there is a pending ticket call,
# if not it returns None, if yes it invokes the create_ticket tool and gets the response
# , then it checks if the response is successful and if yes it updates the state with the
# ticket details and returns the confirmation message, if not it returns a failure message
def create_ticket_tool(state: AgentState):
    tool_call = state.get("pending_ticket_call")
    if not tool_call:
        return {"pending_ticket_call": None}

    tool_message = create_ticket.invoke(tool_call)
    raw_content = tool_message.content
    try:
        payload = json.loads(raw_content) if isinstance(raw_content, str) else raw_content
    except Exception:
        payload = {"success": False, "error": str(raw_content)}

    if isinstance(payload, dict) and payload.get("success") and payload.get("ticket"):
        ticket = payload["ticket"]
        lead = (
            "Your issue could not be resolved through the available troubleshooting steps. "
            "I've created an IT support ticket for you."
            if state.get("attempted_steps")
            else "I've created an IT support ticket for your issue so our IT team can assist you."
        )
        confirmation = (
            f"{lead}\n\n"
            f"Ticket ID: {ticket['ticket_id']}\n"
            f"Category: {ticket['category']}\n"
            f"Priority: {ticket['priority']}\n"
            f"Status: {ticket['status']}\n\n"
            "The IT support team can now review your issue."
        )
        created_tickets = [*state.get("created_tickets", []), ticket]
        return {
            "ticket": ticket,
            "created_tickets": created_tickets,
            "pending_ticket_call": None,
            "answer": confirmation,
            "messages": [_replace_last_ai_message(state, confirmation)],
            "trace": [
                *state.get("trace", []),
                f"Tool → create_ticket ({ticket['ticket_id']})",
                f"Ticket created → {ticket['ticket_id']} ({ticket['category']} / {ticket['priority']} / {ticket['status']})",
            ],
        }

    failure_msg = (
        "I determined that your issue requires IT support escalation, "
        "but I could not save the support ticket to the database right now. "
        "No ticket was created. Please contact the IT Service Desk directly or try again."
    )
    return {
        "ticket": None,
        "pending_ticket_call": None,
        "answer": failure_msg,
        "messages": [_replace_last_ai_message(state, failure_msg)],
        "trace": [*state.get("trace", []), "Tool → create_ticket (FAILED)"],
    }


# This function does is: 
# Here we add all the nodes and edges to the graph
def build_graph():
    graph = StateGraph(AgentState)
    for name, fn in {
        "route_question": route_question,
        "retrieve_kb": retrieve_kb,
        "grade_kb": grade_kb,
        "search_web": search_web,
        "grade_web": grade_web,
        "rewrite_query": rewrite_query,
        "generate_from_kb": generate_from_kb,
        "generate_from_web": generate_from_web,
        "direct_answer": direct_answer,
        "insufficient": insufficient,
        "evaluate_escalation": evaluate_escalation,
        "create_ticket_tool": create_ticket_tool,
    }.items():
        graph.add_node(name, fn)

    graph.add_edge(START, "route_question")
    # here what conditional edge does is 
    # it checks the output of the previous node and the output of the edge is one of "retrieve_kb" or "direct_answer"
    graph.add_conditional_edges("route_question", route_after_router, {
        "retrieve_kb": "retrieve_kb", "direct_answer": "direct_answer"
    })
    
    graph.add_edge("retrieve_kb", "grade_kb")
    graph.add_conditional_edges("grade_kb", after_kb, {
        "generate_from_kb": "generate_from_kb", "search_web": "search_web"
    })
    
    graph.add_edge("search_web", "grade_web")
    graph.add_conditional_edges("grade_web", after_web, {
        "generate_from_web": "generate_from_web", "rewrite_query": "rewrite_query", "insufficient": "insufficient"
    })
    
    graph.add_edge("rewrite_query", "retrieve_kb")
    
    # Here we add an edge from the "generate_from_kb" node to the "evaluate_escalation" node,
    # because after generating an answer from the knowledge base, we want to check
    # if the conversation requires creating an IT support ticket. Similarly,
    # we add edges from "generate_from_web", "direct_answer", and "insufficient"
    # to "evaluate_escalation" to ensure that after any of these nodes, we evaluate if escalation is needed.
    graph.add_edge("generate_from_kb", "evaluate_escalation") 
    graph.add_edge("generate_from_web", "evaluate_escalation")
    graph.add_edge("direct_answer", "evaluate_escalation")
    graph.add_edge("insufficient", "evaluate_escalation")
    
    graph.add_conditional_edges("evaluate_escalation", after_escalation, {
        "create_ticket_tool": "create_ticket_tool", "end": END
    })
    graph.add_edge("create_ticket_tool", END)
    return graph.compile(checkpointer=_checkpointer)

# calling the build_graph() method to create the graph
agent_graph = build_graph()


# this function is used to ask the question to the agent meaning it is the main function that will be called by the user
# it is a wrapper around the graph.invoke() method
# it initializes the state of the agent and calls the graph
def ask(question: str, thread_id: str | None = None):
    resolved_thread_id = thread_id or "default"
    initial = {
        "messages": [HumanMessage(content=question)],
        "question": question,
        "current_query": question,
        "kb_docs": [],
        "web_results": "",
        "kb_grade": "",
        "web_grade": "",
        "answer": "",
        "source_used": "",
        "retry_count": 0,
        "trace": [],
        "citations": [],
        "ticket": None,
        "pending_ticket_call": None,
    }
    config = {"configurable": {"thread_id": resolved_thread_id}}
    existing = agent_graph.get_state(config)
    prior_count = len(existing.values.get("messages", [])) if existing and existing.values else 0
    logger.info(
        "LangGraph invoke | thread_id=%s restored_messages=%d",
        resolved_thread_id,
        prior_count,
    )
    return agent_graph.invoke(initial, config=config)
