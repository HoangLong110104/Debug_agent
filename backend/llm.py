import os
import requests
import time

API_URL = os.getenv("ANALYZE_URL", "https://aiportalapi.stu-platform.live/jpe/chat/completions")
API_KEY = os.getenv("ANALYZE_KEY", "sk-ekRdjAuM4y3GLH-J2XqR9Q")
# Backend: 'remote', 'olama', or 'hf_local'.
# Default to Ollama for local usage.
ANALYZE_BACKEND = os.getenv("ANALYZE_BACKEND", "olama")
OLAMA_URL = os.getenv("OLAMA_URL", "http://localhost:11434")
OLAMA_MODEL = os.getenv("OLAMA_MODEL", "qwen2.5:7b")
OLAMA_KEY = os.getenv("OLAMA_KEY", "")

_hf_generator = None


def analyze(error, candidates):
    context = ""

    for c in candidates:
        context += f"""
File: {c['file']}
Function: {c['function']}

{c['code']}
---
"""

    prompt = f"""
You are a debugging expert.

Error:
{error}

Code:
{context}

Return JSON:
{{
  "file": "",
  "function": "",
  "reason": ""
}}
"""

    last_error = None

    for attempt in range(3):
        try:
            if ANALYZE_BACKEND == "remote":
                res = requests.post(
                    API_URL,
                    headers={
                        "Authorization": f"Bearer {API_KEY}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": "GPT-5-mini",
                        "messages": [{"role": "user", "content": prompt}]
                    },
                    timeout=60
                )
            elif ANALYZE_BACKEND == "olama":
                headers = {"Content-Type": "application/json"}
                if OLAMA_KEY:
                    headers["Authorization"] = f"Bearer {OLAMA_KEY}"

                # Native Ollama endpoint
                url = OLAMA_URL.rstrip("/") + "/api/generate"
                res = requests.post(
                    url,
                    headers=headers,
                    json={
                        "model": OLAMA_MODEL,
                        "prompt": prompt,
                        "stream": False,
                    },
                    timeout=120,
                )
            else:
                # fallback: attempt to use local transformers (hf_local)
                if ANALYZE_BACKEND == "hf_local":
                    try:
                        from transformers import pipeline

                        global _hf_generator
                        if _hf_generator is None:
                            _hf_generator = pipeline("text-generation", model="gpt2")

                        gen = _hf_generator(prompt, max_length=512, do_sample=False)
                        class SimpleResponse:
                            def __init__(self, text):
                                self.status_code = 200
                                self._text = text
                                self.ok = True
                                self.headers = {"content-type": "application/json"}
                            def json(self):
                                return {"choices": [{"message": {"content": self._text}}]}
                            @property
                            def text(self):
                                return self._text

                        res = SimpleResponse(gen[0]["generated_text"])
                    except Exception as exc:
                        raise RuntimeError(f"Local HF generation failed: {exc}") from exc
                else:
                    raise RuntimeError(f"Unknown ANALYZE_BACKEND: {ANALYZE_BACKEND}")
            break
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 2:
                raise RuntimeError(
                    f"Analysis API connection failed after 3 attempts: {exc}"
                ) from exc
            time.sleep(1 + attempt)

    if not res.ok:
        raise RuntimeError(
            f"Analysis API failed with HTTP {res.status_code} at {API_URL}: {res.text[:300]}"
        )

    try:
        payload = res.json()
    except ValueError as exc:
        raise RuntimeError(
            f"Analysis API returned non-JSON response from {API_URL}: {res.text[:300]}"
        ) from exc

    if ANALYZE_BACKEND == "olama":
        response_text = payload.get("response")
        if not response_text:
            raise RuntimeError(f"Ollama response missing 'response' field: {payload}")
        return response_text

    try:
        return payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            f"Analysis API response is missing message content from {API_URL}: {payload}"
        ) from exc