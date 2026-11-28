"""One worker; proxy headers intentionally untrusted; no provider startup call."""

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "text2sql.online.app:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        workers=1,
        proxy_headers=False,
        limit_concurrency=16,
        timeout_keep_alive=5,
        access_log=False,
    )
