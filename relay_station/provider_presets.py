from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderPreset:
    key: str
    label: str
    provider: str
    base_url: str
    supported_models: str
    models: tuple[tuple[str, str, int, float, float], ...]


PROVIDER_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset(
        key="openai",
        label="OpenAI",
        provider="openai",
        base_url="https://api.openai.com/v1",
        supported_models="gpt-4o-mini,gpt-4.1-mini,gpt-4.1",
        models=(
            ("basic", "gpt-4o-mini", 128_000, 0.15, 0.60),
            ("standard", "gpt-4.1-mini", 1_000_000, 0.40, 1.60),
            ("advanced", "gpt-4.1", 1_000_000, 2.00, 8.00),
        ),
    ),
    ProviderPreset(
        key="deepseek",
        label="DeepSeek",
        provider="deepseek",
        base_url="https://api.deepseek.com/v1",
        supported_models="deepseek-chat,deepseek-reasoner",
        models=(
            ("basic", "deepseek-chat", 64_000, 0.14, 0.28),
            ("standard", "deepseek-chat", 64_000, 0.14, 0.28),
            ("advanced", "deepseek-reasoner", 64_000, 0.55, 2.19),
        ),
    ),
    ProviderPreset(
        key="qwen",
        label="Qwen OpenAI Compatible",
        provider="qwen",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        supported_models="qwen-turbo,qwen-plus,qwen-max",
        models=(
            ("basic", "qwen-turbo", 1_000_000, 0.05, 0.20),
            ("standard", "qwen-plus", 1_000_000, 0.40, 1.20),
            ("advanced", "qwen-max", 32_000, 2.40, 9.60),
        ),
    ),
    ProviderPreset(
        key="siliconflow",
        label="SiliconFlow",
        provider="siliconflow",
        base_url="https://api.siliconflow.cn/v1",
        supported_models="Qwen/Qwen2.5-7B-Instruct,deepseek-ai/DeepSeek-V3,deepseek-ai/DeepSeek-R1",
        models=(
            ("basic", "Qwen/Qwen2.5-7B-Instruct", 32_000, 0.00, 0.00),
            ("standard", "deepseek-ai/DeepSeek-V3", 64_000, 0.00, 0.00),
            ("advanced", "deepseek-ai/DeepSeek-R1", 64_000, 0.00, 0.00),
        ),
    ),
)


def provider_presets_for_api() -> list[dict[str, object]]:
    return [
        {
            "key": preset.key,
            "label": preset.label,
            "provider": preset.provider,
            "base_url": preset.base_url,
            "supported_models": preset.supported_models,
            "models": [
                {
                    "model_level": level,
                    "model_name": model_name,
                    "context_length": context_length,
                    "input_price": input_price,
                    "output_price": output_price,
                }
                for level, model_name, context_length, input_price, output_price in preset.models
            ],
        }
        for preset in PROVIDER_PRESETS
    ]


def find_provider_preset(key: str) -> ProviderPreset | None:
    normalized = key.strip().lower()
    for preset in PROVIDER_PRESETS:
        if preset.key == normalized or preset.provider == normalized:
            return preset
    return None
