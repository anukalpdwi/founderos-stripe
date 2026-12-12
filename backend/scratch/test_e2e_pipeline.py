import httpx
import asyncio
import json

async def test():
    async with httpx.AsyncClient(timeout=180) as client:
        async with client.stream('POST', 'http://127.0.0.1:8000/api/v1/jarvis/chat', json={
            'message': 'Find the top 5 AI Startups in India who recently raised funding',
            'user_id': 'test_user'
        }) as resp:
            print(f'Status: {resp.status_code}')
            async for chunk in resp.aiter_text():
                for line in chunk.strip().split('\n'):
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                        msg_type = data.get('type', '')
                        if msg_type == 'status':
                            print(f'  STEP: {data["message"]}')
                        elif msg_type == 'result':
                            resp_text = data.get('response', '')
                            print(f'  RESULT: {resp_text[:300]}...')
                            meta = data.get('metadata', {})
                            if meta:
                                print(f'  META: artifact_type={meta.get("artifact_type")}, task_id={meta.get("task_id")}')
                                stats = meta.get('stats', {})
                                if stats:
                                    print(f'  STATS: found={stats.get("total_found")}, verified={stats.get("verified_count")}, outreach={stats.get("outreach_ready")}')
                        elif msg_type == 'error':
                            print(f'  ERROR: {data.get("message")}')
                    except json.JSONDecodeError:
                        pass

asyncio.run(test())
