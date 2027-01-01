from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.core.security import require_strong_password
from app.schemas.ranking import RankingWeights

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
# The upper bound limits the cost of hashing attacker-supplied input.
NewPassword = Annotated[
    str, Field(min_length=8, max_length=128), AfterValidator(require_strong_password)
]
Password = Annotated[str, Field(min_length=1, max_length=128)]


class RegisterRequest(BaseModel):
    name: Name
    email: EmailStr
    password: NewPassword


class LoginRequest(BaseModel):
    email: EmailStr
    password: Password


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    is_admin: bool
    email_verified: bool
    has_password: bool
    google_connected: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str = Field(description="For API clients; browsers use the HTTP-only cookie")
    token_type: str = "bearer"  # noqa: S105
    user: UserResponse


Token = Annotated[str, Field(min_length=20, max_length=200)]


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: Token
    new_password: NewPassword


class VerifyEmailRequest(BaseModel):
    token: Token


class MessageResponse(BaseModel):
    detail: str
    local_outbox: bool = Field(
        default=False,
        description="This development server has no email provider and stored the message locally",
    )


class AccountUpdate(BaseModel):
    name: Name
    email: EmailStr
    current_password: str = Field(default="", max_length=128, description="Needed to change email")


class PasswordChange(BaseModel):
    current_password: Password
    new_password: NewPassword


class AccountDelete(BaseModel):
    password: str = Field(
        default="", max_length=128, description="Accounts without one need a recent sign-in"
    )


class SignInOptions(BaseModel):
    google: bool = Field(description="Whether sign-in with Google is set up")
    google_setup_hint: bool = Field(
        description="It is not, and this is a development server, whose operator can be told"
    )
    email: bool = Field(description="Whether account emails, such as reset links, can be sent")


class GoogleLinkRequest(BaseModel):
    password: Password


class GoogleLinkResponse(BaseModel):
    user: UserResponse
    next: str | None


class SettingsUpdate(BaseModel):
    ai_explanations_enabled: bool
    ranking_weights: RankingWeights | None = Field(description="null restores the defaults")
