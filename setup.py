from pathlib import Path
from secrets import token_urlsafe

from cryptography.fernet import Fernet


ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"


def main() -> None:
    if ENV_FILE.exists():
        print(".env already exists; leaving existing secrets unchanged.")
        return

    content = "\n".join(
        [
            "FLASK_APP=app:create_app",
            f"SECRET_KEY={token_urlsafe(48)}",
            f"BIOMETRIC_KEY={Fernet.generate_key().decode('ascii')}",
            "DATABASE_PATH=instance/attendance.sqlite3",
            "FACE_MATCH_THRESHOLD=0.30",
            "COOKIE_SECURE=false",
            "",
        ]
    )
    ENV_FILE.write_text(content, encoding="utf-8")
    (ROOT / "instance").mkdir(exist_ok=True)
    print("Created .env with unique application and biometric encryption keys.")
    print("Keep .env private and back it up securely; losing BIOMETRIC_KEY")
    print("makes existing encrypted face embeddings unrecoverable.")
    print("Next: flask init-db && flask create-admin")


if __name__ == "__main__":
    main()
