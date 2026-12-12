"""Disposable CI application. No production data or credentials."""
import os

if os.environ["APP_KIND"] == "flask":
    from flask import Flask
    service = Flask(__name__)

    @service.get("/health")
    def health():
        return "flask"

    service.run(host="0.0.0.0", port=8080, use_reloader=False)
else:
    import uvicorn
    from fastapi import FastAPI

    service = FastAPI()

    @service.api_route("/health", methods=["GET", "HEAD"])
    def health():
        return {"kind": "fastapi"}

    uvicorn.run(service, host="0.0.0.0", port=8080)
