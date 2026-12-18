from .models import UserRoles, User
from app.auth.dependencies import get_current_user
from fastapi import Depends, HTTPException

def require_role(*allowed_roles: UserRoles):
    def checker(user: User = Depends(get_current_user)):
        if user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficent permissions")
        return user
    return checker 
