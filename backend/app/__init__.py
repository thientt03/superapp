import os
from pathlib import Path

# Đọc backend/.env (nếu có) để điền khoá tay khi chạy thử, vd. LLM_API_KEY.
# Biến đã đặt sẵn trong môi trường luôn được ưu tiên. File .env đã nằm trong .gitignore.
_env = Path(__file__).resolve().parent.parent / ".env"
if _env.is_file():
    for _line in _env.read_text(encoding="utf-8").splitlines():
        _k, _sep, _v = _line.strip().partition("=")
        if _sep and _k and not _k.startswith("#"):
            os.environ.setdefault(_k.strip(), _v.strip().strip("'\""))
