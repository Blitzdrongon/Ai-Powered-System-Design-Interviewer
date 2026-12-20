# import os
# from typing import Optional
# from dotenv import load_dotenv
# from pydantic import Field
# from pydantic_settings import BaseSettings

# load_dotenv()


# class VisionAgentConfig(BaseSettings):
    
#     nvidia_api_key: Optional[str] = Field(default=None, validation_alias="NVIDIA_API_KEY")
#     vision_model: str = Field(default="meta/llama-3.2-11b-vision-instruct", validation_alias="VISION_MODEL")
#     vision_temperature: float = Field(default=0.1, validation_alias="VISION_TEMPERATURE")
#     max_retries: int = Field(default=2)
#     retry_initial_delay: float = Field(default=1.0)
#     max_image_dimension: int = Field(default=2048)
#     max_image_size_bytes: int = Field(default=15 * 1024 * 1024)

#     model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

#     def get_api_key(self) -> Optional[str]:
#         """Return Gemini API key (legacy fallback)."""
#         return (
#             self.google_api_key
#             or self.gemini_api_key
#             or os.getenv("GOOGLE_API_KEY")
#             or os.getenv("GEMINI_API_KEY")
#         )

#     def get_nvidia_api_key(self) -> Optional[str]:
#         """Return NVIDIA API key."""
#         return self.nvidia_api_key or os.getenv("NVIDIA_API_KEY")


# settings = VisionAgentConfig()


import os
from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings

load_dotenv()


class VisionAgentConfig(BaseSettings):
    request_timeout_s: float = Field(default=35, gt=0, validation_alias="VISION_REQUEST_TIMEOUT_S")
    total_timeout_s: float = Field(default=120, gt=0, validation_alias="VISION_TIMEOUT_S")

    vision_model: str = Field(
        default="gemini-3.1-pro-preview",
        validation_alias="VISION_MODEL",
    )

    google_api_key: str = Field(
        default="",
        validation_alias="GOOGLE_API_KEY",
    )

    gemini_api_key: str = Field(
        default="",
        validation_alias="GEMINI_API_KEY",
    )

    vision_temperature: float = Field(
        default=0.1,
        validation_alias="VISION_TEMPERATURE",
    )

    vision_top_p: float = Field(
        default=0.95,
        validation_alias="VISION_TOP_P",
    )

    max_completion_tokens: int = Field(
        default=20000,
        validation_alias="MAX_COMPLETION_TOKENS",
    )

    max_retries: int = Field(
        default=2,
        validation_alias="MAX_RETRIES",
    )

    retry_initial_delay: float = Field(
        default=1.0,
        validation_alias="RETRY_INITIAL_DELAY",
    )

    max_image_dimension: int = Field(
        default=2048,
        validation_alias="MAX_IMAGE_DIMENSION",
    )

    max_image_size_bytes: int = Field(
        default=15 * 1024 * 1024,
        validation_alias="MAX_IMAGE_SIZE_BYTES",
    )

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    def get_google_api_key(self) -> str:
        """Return Google/Gemini API key, checking both GOOGLE_API_KEY and GEMINI_API_KEY."""
        return self.google_api_key or self.gemini_api_key or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or ""

    def get_vision_model(self) -> str:
        """Return the vision model name, stripping any 'gemini/' prefix."""
        model = self.vision_model
        if model.startswith("gemini/"):
            model = model[len("gemini/"):]
        return model


settings = VisionAgentConfig()
