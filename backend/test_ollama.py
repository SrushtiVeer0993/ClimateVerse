"""Quick local check for the configured Ollama server and model."""
from app.ollama_client import check_ollama, call_ollama_json, ollama_model


if __name__ == "__main__":
    try:
        check_ollama()
        print(f"Ollama is ready with {ollama_model()}.")
        reply = call_ollama_json(
            'Return JSON with one field named "reply". Set it to "Ollama is working."',
            num_predict=80,
            timeout=30,
        )
        print(reply.get("reply", "Ollama returned a response."))
    except Exception as exc:
        print(f"Ollama check failed: {exc}")
        raise SystemExit(1) from exc
