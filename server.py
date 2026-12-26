import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_BODY_BYTES = 16_384
MAX_FIELD_LENGTH = 2_000
BASE_URL = os.environ.get(
    "AI_BASE_URL", "https://api.deepseek.com/v1/chat/completions"
)
API_KEY = os.environ.get("AI_API_KEY", "")
MODEL = os.environ.get("AI_MODEL", "deepseek-chat")


def demo_copy(payload):
    product = payload["product"].strip()
    audience = payload.get("audience", "").strip() or "注重品质与实用性的顾客"
    benefits = payload.get("benefits", "").strip() or "做工扎实，日常使用方便"
    platform = payload.get("platform", "通用")
    tone = payload.get("tone", "真诚自然")
    return (
        f"【标题】\n{product}｜给{audience}的实用之选\n\n"
        f"【商品介绍】\n正在寻找一款省心、耐用的{product}？"
        f"它主打{benefits}，适合日常使用。选择前建议结合自己的实际需求和商品详情确认。\n\n"
        f"【卖点】\n- {benefits}\n- 场景清晰，表达简洁\n- 具体规格与售后以商家页面公示为准\n\n"
        f"【发布建议】\n平台：{platform}；语气：{tone}。"
        "发布前请核对价格、规格、资质及所有效果描述，避免无法证实的承诺。"
    )


def generate_copy(payload):
    if not API_KEY:
        return demo_copy(payload), "demo"

    parsed = urlparse(BASE_URL)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("AI_BASE_URL 必须是有效的 HTTPS 地址")

    prompt = (
        "你是服务中国大陆小微商家的商品内容助手。只基于用户提供的信息写作，"
        "不得编造价格、资质、功效、销量、评价或保证；不确定处明确标注待核实。"
        "生成简体中文，包含商品标题、短介绍、3条卖点和发布前核对提醒。"
        "避免绝对化、医疗功效及无法证实的宣传用语。"
    )
    user_content = (
        f"商品：{payload['product']}\n"
        f"目标顾客：{payload.get('audience', '')}\n"
        f"已核实卖点：{payload.get('benefits', '')}\n"
        f"发布渠道：{payload.get('platform', '通用')}\n"
        f"表达语气：{payload.get('tone', '真诚自然')}"
    )
    request_data = json.dumps(
        {
            "model": MODEL,
            "temperature": 0.6,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_content},
            ],
        }
    ).encode("utf-8")
    request = Request(
        BASE_URL,
        data=request_data,
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read(1_000_000))
    except HTTPError as exc:
        raise RuntimeError(f"模型服务返回 HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError("无法连接模型服务，请检查地址、网络和 API 配置") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError("模型服务返回了无效 JSON") from exc

    try:
        text = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("模型服务响应格式不符合兼容接口规范") from exc
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("模型服务返回了空内容")
    return text.strip(), "model"


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/health":
            self.send_json(200, {"ok": True, "mode": "model" if API_KEY else "demo"})
            return
        if self.path == "/" or self.path == "/index.html":
            try:
                with open(os.path.join(ROOT, "static", "index.html"), "rb") as page:
                    body = page.read()
            except OSError:
                self.send_error(500, "网页文件不可用")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        if self.path != "/api/generate":
            self.send_error(404)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json(400, {"error": "请求格式无效"})
            return
        if length <= 0 or length > MAX_BODY_BYTES:
            self.send_json(413, {"error": "请求内容为空或超出大小限制"})
            return

        try:
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
            for name in ("product", "audience", "benefits", "platform", "tone"):
                value = payload.get(name, "")
                if not isinstance(value, str) or len(value) > MAX_FIELD_LENGTH:
                    raise ValueError
            if not payload.get("product", "").strip():
                self.send_json(400, {"error": "请填写商品或服务名称"})
                return
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            self.send_json(400, {"error": "请求内容无效或字段过长"})
            return

        try:
            content, mode = generate_copy(payload)
        except ValueError as exc:
            self.send_json(500, {"error": str(exc)})
            return
        except RuntimeError as exc:
            self.send_json(502, {"error": str(exc)})
            return
        self.send_json(200, {"content": content, "mode": mode})

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    print(f"ShopMate AI listening on http://{host}:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
