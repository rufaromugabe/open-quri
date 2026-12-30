"""LLM_PROVIDER ごとの、チャット応答のモデルと質問の埋め込みの組み立て

チャット応答と埋め込みは同じ提供元の API キー 1 つで動かす。Gemini は、講座の演習で
受講生が Google AI Studio の無料枠のキーだけで demo-api を動かせるようにするためのもの。
"""

from typing import Protocol

from google import genai
from pydantic_ai.models import Model
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider
from quri_chat_core.domain.model_policy import ModelPolicy
from quri_chat_core.infrastructure.agent_factory import create_openai_model
from quri_chat_core.infrastructure.config import OpenAICredentials, build_async_openai_client

from src.config import AgentSettings
from src.infrastructure.embeddings import Embedder, GeminiEmbedder, OpenAIEmbedder


class LlmProvider(Protocol):
    """チャット応答のモデルと質問の埋め込みを、同じ提供元から作る"""

    def create_chat_model(self, model_name: str) -> Model:
        """ANSWER_AGENT_MODEL_NAME のモデルを作る"""
        ...

    def create_embedder(self) -> Embedder:
        """検索と索引づくりに使う埋め込みを作る"""
        ...


class OpenAILlmProvider:
    """OpenAI API で応答と埋め込みを作る"""

    def __init__(self, api_key: str):
        self._creds = OpenAICredentials(api_key=api_key)

    def create_chat_model(self, model_name: str) -> Model:
        return create_openai_model(ModelPolicy(answer_agent_model_name=model_name), self._creds)

    def create_embedder(self) -> Embedder:
        return OpenAIEmbedder(client=build_async_openai_client(self._creds))


class GeminiLlmProvider:
    """Gemini API（Google AI Studio のキー）で応答と埋め込みを作る"""

    def __init__(self, client: genai.Client):
        self._client = client

    def create_chat_model(self, model_name: str) -> Model:
        return GoogleModel(model_name, provider=GoogleProvider(client=self._client))

    def create_embedder(self) -> Embedder:
        return GeminiEmbedder(self._client)


class VertexLlmProvider(GeminiLlmProvider):
    """Google Cloud (Vertex AI) で応答と埋め込みを作る。サービスアカウントの JSON を使う。

    埋め込みは Gemini API と同じ gemini-embedding-001（768 次元）なので、Gemini API で作った索引をそのまま検索できる。
    """


def vertex_client(settings: AgentSettings) -> genai.Client:
    import json

    from google.oauth2 import service_account

    try:
        info = json.loads(settings.vertex_sa_json)
    except ValueError:
        raise RuntimeError("VERTEX_SA_JSON が JSON として読めません。") from None
    credentials = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    return genai.Client(
        vertexai=True,
        project=info.get("project_id"),
        location=settings.vertex_location,
        credentials=credentials,
    )


def create_llm_provider(settings: AgentSettings) -> LlmProvider:
    """LLM_PROVIDER に応じた LlmProvider を作る。

    Raises:
        RuntimeError: LLM_PROVIDER に対応する API キーが未設定の場合
    """
    api_key = settings.require_api_key()
    match settings.llm_provider:
        case "openai":
            return OpenAILlmProvider(api_key)
        case "gemini":
            return GeminiLlmProvider(genai.Client(api_key=api_key))
        case "vertex":
            return VertexLlmProvider(vertex_client(settings))
