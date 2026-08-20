import uuid

from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: str

    model_config = {
        "from_attributes": True,
    }


class LoginResponse(BaseModel):
    user: UserResponse
    access_token: str
    token_type: str = "bearer"