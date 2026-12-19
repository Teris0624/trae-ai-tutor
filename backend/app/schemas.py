from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, description="用户问题")
    mode: str = Field("explain", description="explain | socratic | selftest")
    session_id: Optional[str] = None
    doc_ids: Optional[List[str]] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    web_search: bool = Field(False, description="是否先联网搜索再回答")


class QuizGenerateRequest(BaseModel):
    doc_ids: List[str] = Field(default_factory=list)
    count: int = Field(5, ge=1, le=10)
    difficulty: int = Field(2, ge=1, le=3)
    provider: Optional[str] = None
    model: Optional[str] = None


class QuizSubmitRequest(BaseModel):
    answer: str = Field(..., min_length=1)
    provider: Optional[str] = None
    model: Optional[str] = None


class TreeCreateRequest(BaseModel):
    topic: str = Field(..., min_length=1)
    depth: int = Field(2, ge=1, le=3)
    provider: Optional[str] = None
    model: Optional[str] = None


class NodeAskRequest(BaseModel):
    session_id: Optional[str] = None
    mode: str = "explain"
    provider: Optional[str] = None
    model: Optional[str] = None


class SettingsUpdateRequest(BaseModel):
    provider: Optional[str] = None
    model: Optional[str] = None


class SummarySaveRequest(BaseModel):
    title: str = ""
    content: str = Field(..., min_length=1, description="总结正文（Markdown）")
    session_id: Optional[str] = None


class ExplorerAskRequest(BaseModel):
    question: str = Field(..., min_length=1, description="探索时的问题")
    provider: Optional[str] = None
    model: Optional[str] = None


class WebSummaryRequest(BaseModel):
    query: str = Field(..., min_length=1, description="搜索关键词或问题")
    provider: Optional[str] = None
    model: Optional[str] = None
    rewrite: Optional[bool] = None


class WebDeepRequest(BaseModel):
    query: str = Field(..., min_length=1, description="搜索关键词或问题")
    limit: Optional[int] = Field(None, ge=1, le=15)
    rounds: int = Field(2, ge=1, le=3)
    provider: Optional[str] = None
    model: Optional[str] = None
    rewrite: Optional[bool] = None


class PluginGenerateRequest(BaseModel):
    topic: str = Field(..., min_length=1)
    doc_id: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None


class PluginGradeRequest(BaseModel):
    exercise: Dict[str, Any]
    code: str = ""
