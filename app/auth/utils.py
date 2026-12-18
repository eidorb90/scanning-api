from jose import JWTError, jwt
from datetime import datetime, timedelta
import bcrypt
import os

# TODO Update my secret key


SECRET_KEY = os.getenv("SECRET_KEY", "your_secret_key")
ALGORITHM = os.getenv("ALGORITHM", "HS256")

ACCESS_TOKEN_EXPIRE_MINUTES = 30

WHITE_EMAILS = os.getenv("WHITE_EMAILS", "")    
WHITE_EMAILS = [email.strip() for email in WHITE_EMAILS.split(",") if email.strip()]

WHITE_EMAIL_DOMAINS = os.getenv("WHITE_EMAIL_DOMAINS", "") 
WHITE_EMAIL_DOMAINS = [domain.strip() for domain in WHITE_EMAIL_DOMAINS.split(",") if domain.strip()]



def verify_password(plain_password: str, hashed_password: str):
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))

def get_password_hash(password: str):
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")

def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta

    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

        
def is_allowed_email(email):
    if not email or "@" not in email:
        return False

    email = email.strip().lower()
    domain = email.rsplit("@", 1)[-1]

    return email in WHITE_EMAILS or domain in WHITE_EMAIL_DOMAINS


