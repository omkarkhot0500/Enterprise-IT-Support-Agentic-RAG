from typing import Annotated, List, Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from langchain_core.documents import Document
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

# Below class is to describe the tools which llm can use to get the response.
# In simple words: it is a set of tools that the llm can use to get the response.

class RouteDecision(BaseModel):
    # Literal is used because we are restricting the output of llm to only two values, 
    # if the question is related to IT/support then it will return "kb" 
    # else it will return "direct"
    route: Literal["kb", "direct"] = Field(
        description="kb for IT/support questions needing knowledge lookup; direct for greetings, casual chat, personal info, or questions about the current conversation history"
    )
    active_issue: str = Field(
        default="",
        description="Short label for the ongoing IT issue being discussed (preserve existing active issue if still relevant, empty if none)",
    )
    tried_previous_steps: bool = Field(
        default=False,
        description="True if the user states they already tried previously suggested troubleshooting steps",
    )

class EvidenceGrade(BaseModel):
    # This class is used to determine whether the evidence is sufficient to answer the question
    # Literal is used because we are restricting the output of llm to only two values, 
    # if the evidence is sufficient to answer the question then it will return "good"
    # else it will return "weak"
    grade: Literal["good", "weak"] = Field(description="Whether evidence is sufficient to answer")

# below class is to define the state of the agent
# in simple words: it is a dictionary that will store the state of the agent
# TypedDict is used here to define the structure of the dictionary
# which ensures type safety and better code completion
class AgentState(TypedDict):
    messages: Annotated[List[AnyMessage], add_messages] # full conversation history
    question: str # original question
    current_query: str # query to be used for search
    kb_docs: List[Document] # documents retrieved from knowledge base from pinecone
    web_results: str # results from web search
    kb_grade: str # grade for knowledge base results
    web_grade: str # grade for web search results
    answer: str # final answer
    source_used: str # source used to generate the answer
    retry_count: int # number of retries
    trace: List[str] # trace of the agent
    citations: List[dict] # citations means source document references
    active_issue: str # ongoing IT issue in the conversation
    suggested_steps: List[str] # troubleshooting steps suggested so far
    attempted_steps: List[str] # troubleshooting steps user confirmed trying
    ticket: dict | None # ticket created in the current turn, if any
    created_tickets: List[dict] # tickets created so far in this conversation
    pending_ticket_call: dict | None # pending create_ticket tool call