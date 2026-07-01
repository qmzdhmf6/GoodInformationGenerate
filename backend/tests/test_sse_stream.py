"""
SSE 流式生成测试
"""

import httpx
import json
import asyncio
from pathlib import Path

BACKEND = "http://localhost:8000"
TEST_IMAGE = Path(__file__).resolve().parent.parent.parent / "test" / "ef66ee6043000c1e.jpg!q70.png"


async def test_sse_stream():
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0)) as client:

        # ── 1. 上传测试图片 ──
        print("[1] 上传测试图片...")
        with open(TEST_IMAGE, "rb") as f:
            files = {"files": ("test.jpg", f, "image/jpeg")}
            data = {"view_types": '["main"]'}
            resp = await client.post(f"{BACKEND}/api/v1/uploads/images", files=files, data=data)
        assert resp.status_code == 200, f"Upload failed: {resp.text}"
        uploads = resp.json()
        image_id = uploads[0]["id"]
        print(f"    图片 ID: {image_id}")

        # ── 2. 确保知识库有效据 ──
        print("[2] 检查知识库...")
        kb_stats = await client.get(f"{BACKEND}/api/v1/kb/stats")
        stats = kb_stats.json()
        print(f"    KB: {stats.get('total_sql', 0)} 条")
        if stats.get("total_sql", 0) == 0:
            print("    播种中...")
            resp = await client.post(f"{BACKEND}/api/v1/kb/seed?force=true")
            print(f"    seed: {resp.json()}")

        # ── 3. 测试非流式接口 ──
        print("[3] 测试 POST /smart/generate ...")
        resp = await client.post(
            f"{BACKEND}/api/v1/smart/generate",
            json={
                "image_ids": [image_id],
                "user_notes": "购于京东，用了三个月",
                "condition": "几乎全新",
                "price": "199",
                "free_shipping": True,
            },
        )
        print(f"    状态: {resp.status_code}")
        if resp.status_code == 200:
            result = resp.json()
            print(f"    标题: {result.get('title', 'N/A')[:60]}")
            print(f"    评分: {result.get('scores', {}).get('overall', 'N/A')}")
        else:
            print(f"    错误: {resp.text[:200]}")

        # ── 4. 测试 SSE 流式接口 ──
        print("[4] 测试 POST /smart/generate-stream (SSE)...")
        async with client.stream(
            "POST", f"{BACKEND}/api/v1/smart/generate-stream",
            json={
                "image_ids": [image_id],
                "user_notes": "购于京东，用了三个月",
                "condition": "几乎全新",
                "price": "199",
                "free_shipping": True,
            },
        ) as resp:
            print(f"    状态: {resp.status_code}")
            if resp.status_code != 200:
                body = await resp.aread()
                print(f"    错误: {body.decode()[:300]}")
                return

            token_count = 0
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data = json.loads(line[6:])
                    if data.get("type") == "done":
                        print(f"\n    [DONE] streaming complete!")
                        print(f"    title: {data.get('title', 'N/A')[:60]}")
                        print(f"    score: {data.get('scores', {}).get('overall', 'N/A')}")
                        print(f"    time: {data.get('processing_time_ms', 0)}ms")
                        print(f"    tokens received: {token_count}")
                        break
                    elif data.get("type") == "error":
                        print(f"\n    [ERROR] {data.get('message')}")
                        break
                    elif data.get("token"):
                        print(data["token"], end="", flush=True)
                        token_count += 1


if __name__ == "__main__":
    asyncio.run(test_sse_stream())
