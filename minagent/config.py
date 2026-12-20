"""配置中心（已完成，可直接用）。

用 pydantic-settings 从环境变量 / .env 读配置。
所有模块统一 `from minagent.config import settings` 取配置，不要自己 os.getenv 散落各处。
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# .env 路径锚定到【文件位置】（minagent/ 的上一级 = 项目根），CWD 无关——
# 从任何目录启动 D7 的 server/agent 都能读到配置。
# （曾用 load_dotenv 实现 CWD 无关，三方案对照实验实证：锚定 env_file 可完全替代，
#  少一套机制；相对路径 env_file 换目录启动会读不到配置。）
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM 服务商（OpenAI 兼容协议）
    # ⚠️ 默认值必须是静态字面量，不能用 os.getenv(...)——
    #  ① import 时求值：.env 缺失时得到 None，混进 str 字段（类型失真，错误推迟到使用点）
    #  ② 与 pydantic-settings 自动的环境变量读取机制重复
    llm_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    llm_api_key: str = ""                              # 缺失时由 LLMConfigError 明确报错
    llm_model: str = "GLM-5.3-Flash"

    # Agent 行为参数（改这里的默认值做实验，观察对 agent 行为的影响）
    temperature: float = 0.3          # 工具调用场景建议低温：决策要稳定
    max_iterations: int = 15          # 单次任务最多循环轮数（防死循环）
    max_context_tokens: int = 16000   # 上下文 token 预算（超过触发裁剪）
    shell_timeout: float = 10.0       # run_shell 超时秒数
    file_read_limit: int = 2000       # read_file 最多读取的字符数
    # LLM 重试次数不在 config 里——它是 llm_client.gotcha 的 retries 参数（默认 2），
    # 与 max_iterations（agent 循环轮数）是两个完全不同的概念，勿混淆


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
