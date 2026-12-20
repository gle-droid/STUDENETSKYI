import json

import httpx

from app.integrations.ai_provider import HOSTED_OPENAI_STYLE, AIRequest, OpenAICompatibleProvider


async def test_openai_provider_drops_unsupported_temperature() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        assert request.headers["authorization"] == "Bearer sk-test"
        if "temperature" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature'"}})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        )

    base, param = HOSTED_OPENAI_STYLE["openai"]
    provider = OpenAICompatibleProvider(
        api_key="sk-test", base_url=base, timeout=5, max_retries=1, max_tokens_param=param, transport=httpx.MockTransport(handler)
    )
    response = await provider.complete(
        AIRequest(system="s", messages=[{"role": "user", "content": "hi"}], max_tokens=50, temperature=0.9), model="gpt-5"
    )
    await provider.close()
    assert response.text == "ok"
    assert "max_completion_tokens" in bodies[-1] and "temperature" not in bodies[-1]
