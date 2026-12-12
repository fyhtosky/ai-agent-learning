"""配置中心（已完成，可直接用）。

用 pydantic-settings 从环境变量 / .env 读配置。
所有模块统一 `from minagent.config import settings` 取配置，不要自己 os.getenv 散落各处。
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM 服务商（OpenAI 兼容协议）
    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"

    # Agent 行为参数（改这里的默认值做实验，观察对 agent 行为的影响）
    temperature: float = 0.3          # 工具调用场景建议低温：决策要稳定
    max_iterations: int = 15          # 单次任务最多循环轮数（防死循环）
    max_context_tokens: int = 16000   # 上下文 token 预算（超过触发裁剪）
    shell_timeout: float = 10.0       # run_shell 超时秒数
    file_read_limit: int = 2000       # read_file 最多读取的字符数


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
