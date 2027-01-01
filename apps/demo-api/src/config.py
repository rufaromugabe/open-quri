"""AgentSettings - アプリケーション設定"""

from typing import Literal

from pydantic_settings import BaseSettings

# チャット応答と質問の埋め込みに使う API の提供元。索引を作るときにも同じ値を使う
LlmProviderName = Literal["openai", "gemini", "vertex"]


class AgentSettings(BaseSettings):
    """アプリケーション設定"""

    llm_provider: LlmProviderName = "openai"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    # Google Cloud (Vertex AI) service-account JSON, used when LLM_PROVIDER=vertex
    vertex_sa_json: str = ""
    vertex_location: str = "global"
    # Site-wide cap on chat questions per rolling hour (0 disables the cap)
    chat_questions_per_hour: int = 30
    # Index lecture recording transcripts with times when the server starts
    recording_index_on_startup: bool = True
    answer_agent_model_name: str = ""
    # Used for one model call when the main model returns 429/5xx or an empty reply.
    chat_backup_model_name: str = "gemini-3.5-flash"
    index_db_path: str = "data/index.sqlite"
    chat_db_path: str = "data/chat.sqlite"
    materials_dir: str = "data/materials"
    recordings_dir: str = "data/recordings"
    public_base_url: str = "http://localhost:8001"
    # Lecture video/audio delivery: "local" serves /static/recordings from this server,
    # "r2" returns short-lived signed URLs on media_base_url (Cloudflare Worker + private R2 bucket).
    media_backend: str = "local"
    media_base_url: str = ""
    media_signing_secret: str = ""
    # Signed media URLs stay valid this long (12 h covers a 2 h lecture plus pauses)
    media_url_ttl_seconds: int = 43200
    cors_origins: str = "http://localhost:5173"
    # Restrict courses to selected lectures without changing the index:
    # course:lecture-a,lecture-b;other-course:lecture-c. Course-wide 'common' materials stay.
    lecture_allowlist: str = ""
    # 1 にすると、質問ごとに回答までの流れをターミナルと quri_trace_file（JSONL）に書き出す
    quri_trace: bool = False
    quri_trace_file: str = "data/traces.jsonl"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    def require_api_key(self) -> str:
        """LLM_PROVIDER に対応する API キーを返す。

        Raises:
            RuntimeError: そのキーが未設定の場合（設定方法を案内する）
        """
        match self.llm_provider:
            case "openai":
                api_key, env_name, placeholder = self.openai_api_key, "OPENAI_API_KEY", "openai"
            case "gemini":
                api_key, env_name, placeholder = self.gemini_api_key, "GEMINI_API_KEY", "gemini"
        if self.llm_provider == "vertex":
            if not self.vertex_sa_json.strip():
                raise RuntimeError("VERTEX_SA_JSON が設定されていません（LLM_PROVIDER=vertex）。")
            return "vertex"
        if not api_key:
            raise RuntimeError(
                f"{env_name} が設定されていません（LLM_PROVIDER={self.llm_provider}）。\n"
                ".env ファイルに以下を設定してください:\n"
                f"  {env_name}=<your-{placeholder}-api-key>"
            )
        return api_key
