import math
from typing import Literal, Self

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class RecommendationSettings(BaseModel):
    """Tham số chấm điểm gợi ý. Đổi bất kỳ tham số nào thì phải đổi `algorithm_version`."""

    algorithm_version: str = Field(default="content-1", min_length=1)
    field_weight: float = Field(default=0.40, ge=0)
    budget_weight: float = Field(default=0.25, ge=0)
    text_weight: float = Field(default=0.20, ge=0)
    recency_weight: float = Field(default=0.15, ge=0)
    recency_half_life_days: float = Field(default=30, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _check(self) -> Self:
        total = self.field_weight + self.budget_weight + self.text_weight + self.recency_weight
        if not math.isclose(total, 1, abs_tol=1e-9):
            raise ValueError("Tổng các trọng số gợi ý phải bằng 1")
        fields = type(self).model_fields
        if self.algorithm_version == fields["algorithm_version"].default and any(
            getattr(self, name) != field.default for name, field in fields.items()
        ):
            raise ValueError("Đổi tham số gợi ý thì phải đổi algorithm_version")
        return self


class Settings(BaseSettings):
    """Cấu hình đọc từ biến môi trường, hoặc file `.env` khi chạy trên máy dev."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
        # Lỗi cấu hình không được in giá trị secret ra log khởi động
        hide_input_in_errors=True,
    )

    internal_token: SecretStr = Field(min_length=1)
    database_url: SecretStr = Field(min_length=1)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    recommendation: RecommendationSettings = RecommendationSettings()
