"""Script to generate test sample diagrams for the Vision Agent."""

import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter


def draw_arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    fill: str = "#333333",
    width: int = 2,
    label: str = "",
    font=None,
    label_color: str = "#000000",
):
    x0, y0 = start
    x1, y1 = end
    draw.line([x0, y0, x1, y1], fill=fill, width=width)

    # Arrow head
    angle = math.atan2(y1 - y0, x1 - x0)
    arrow_len = 12
    arrow_angle = math.pi / 6

    p1 = (
        x1 - arrow_len * math.cos(angle - arrow_angle),
        y1 - arrow_len * math.sin(angle - arrow_angle),
    )
    p2 = (
        x1 - arrow_len * math.cos(angle + arrow_angle),
        y1 - arrow_len * math.sin(angle + arrow_angle),
    )
    draw.polygon([end, p1, p2], fill=fill)

    if label:
        mid_x = (x0 + x1) / 2
        mid_y = (y0 + y1) / 2 - 14
        bbox = draw.textbbox((mid_x, mid_y), label, font=font)
        # Background badge for label
        padding = 3
        draw.rectangle(
            [bbox[0] - padding, bbox[1] - padding, bbox[2] + padding, bbox[3] + padding],
            fill="#FFFFFF",
            outline="#E0E0E0",
        )
        draw.text((mid_x, mid_y), label, fill=label_color, font=font)


def draw_box(
    draw: ImageDraw.ImageDraw,
    rect: tuple[int, int, int, int],
    title: str,
    subtitle: str = "",
    fill: str = "#F8FAFC",
    outline: str = "#0F172A",
    font=None,
    sub_font=None,
):
    x0, y0, x1, y1 = rect
    draw.rounded_rectangle([x0, y0, x1, y1], radius=8, fill=fill, outline=outline, width=2)
    center_x = (x0 + x1) / 2

    if title:
        t_box = draw.textbbox((0, 0), title, font=font)
        t_w = t_box[2] - t_box[0]
        y_pos = y0 + 12 if subtitle else (y0 + y1) / 2 - (t_box[3] - t_box[1]) / 2
        draw.text((center_x - t_w / 2, y_pos), title, fill="#0F172A", font=font)

    if subtitle:
        s_box = draw.textbbox((0, 0), subtitle, font=sub_font)
        s_w = s_box[2] - s_box[0]
        draw.text((center_x - s_w / 2, y0 + 32), subtitle, fill="#64748B", font=sub_font)


def generate_sample1(output_path: Path):
    """Sample 1: Simple Web Architecture (Client -> LB -> API -> DB)."""
    img = Image.new("RGB", (1100, 450), color="#FFFFFF")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    # Draw Title
    draw.text((30, 25), "Sample 1: Basic 3-Tier Web Architecture", fill="#1E293B", font=font)

    # Component coordinates
    client_box = (60, 160, 220, 250)
    lb_box = (320, 160, 480, 250)
    api_box = (580, 160, 760, 250)
    db_box = (860, 160, 1040, 250)

    draw_box(draw, client_box, "Client App", "(Web / Mobile)", fill="#EFF6FF", outline="#2563EB", font=font, sub_font=font)
    draw_box(draw, lb_box, "Load Balancer", "(NGINX)", fill="#F0FDF4", outline="#16A34A", font=font, sub_font=font)
    draw_box(draw, api_box, "API Server", "(FastAPI App)", fill="#FAF5FF", outline="#9333EA", font=font, sub_font=font)
    draw_box(draw, db_box, "Primary Database", "(PostgreSQL)", fill="#FEF2F2", outline="#DC2626", font=font, sub_font=font)

    # Connections
    draw_arrow(draw, (220, 205), (320, 205), fill="#2563EB", width=2, label="HTTPS (443)", font=font)
    draw_arrow(draw, (480, 205), (580, 205), fill="#16A34A", width=2, label="HTTP (8000)", font=font)
    draw_arrow(draw, (760, 205), (860, 205), fill="#9333EA", width=2, label="SQL / TCP (5432)", font=font)

    img.save(output_path)
    print(f"Generated {output_path}")


def generate_sample2(output_path: Path):
    """Sample 2: Rich Microservices Architecture with Queue, Cache, CDN, Workers, Blob Storage."""
    img = Image.new("RGB", (1400, 950), color="#F8FAFC")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    draw.text((40, 25), "Sample 2: Modern Microservices Architecture (E-Commerce Platform)", fill="#0F172A", font=font)

    # Components
    client = (50, 200, 190, 280)
    cdn = (260, 200, 400, 280)
    apigw = (470, 200, 630, 280)

    auth_svc = (720, 80, 880, 160)
    user_svc = (720, 200, 880, 280)
    order_svc = (720, 360, 890, 440)

    cache = (970, 140, 1120, 220)
    user_db = (970, 240, 1120, 320)

    mq = (970, 360, 1130, 440)
    worker = (1190, 360, 1350, 440)
    blob_store = (1190, 230, 1350, 310)
    search_eng = (1190, 490, 1350, 570)

    draw_box(draw, client, "Web / Mobile Client", "End Users", fill="#EFF6FF", outline="#3B82F6", font=font, sub_font=font)
    draw_box(draw, cdn, "CDN Edge", "Cloudflare", fill="#F0FDF4", outline="#22C55E", font=font, sub_font=font)
    draw_box(draw, apigw, "API Gateway", "Kong / Envoy", fill="#FEF3C7", outline="#F59E0B", font=font, sub_font=font)

    draw_box(draw, auth_svc, "Auth Service", "OAuth2 / JWT", fill="#EDE9FE", outline="#8B5CF6", font=font, sub_font=font)
    draw_box(draw, user_svc, "User Service", "User Profiles", fill="#EDE9FE", outline="#8B5CF6", font=font, sub_font=font)
    draw_box(draw, order_svc, "Order Service", "Checkout & Cart", fill="#EDE9FE", outline="#8B5CF6", font=font, sub_font=font)

    draw_box(draw, cache, "Cache Layer", "Redis Cluster", fill="#FEE2E2", outline="#EF4444", font=font, sub_font=font)
    draw_box(draw, user_db, "User Database", "PostgreSQL", fill="#FEE2E2", outline="#EF4444", font=font, sub_font=font)

    draw_box(draw, mq, "Message Queue", "Apache Kafka", fill="#FDF4FF", outline="#D946EF", font=font, sub_font=font)
    draw_box(draw, worker, "Background Worker", "Celery / Go", fill="#F1F5F9", outline="#64748B", font=font, sub_font=font)
    draw_box(draw, blob_store, "Object Storage", "Amazon S3", fill="#E0F2FE", outline="#0284C7", font=font, sub_font=font)
    draw_box(draw, search_eng, "Search Engine", "Elasticsearch", fill="#FFFBEB", outline="#D97706", font=font, sub_font=font)

    # Connections
    draw_arrow(draw, (190, 240), (260, 240), fill="#3B82F6", width=2, label="HTTPS", font=font)
    draw_arrow(draw, (400, 240), (470, 240), fill="#22C55E", width=2, label="HTTPS Proxy", font=font)

    draw_arrow(draw, (630, 220), (720, 120), fill="#F59E0B", width=2, label="gRPC", font=font)
    draw_arrow(draw, (630, 240), (720, 240), fill="#F59E0B", width=2, label="HTTP/REST", font=font)
    draw_arrow(draw, (630, 260), (720, 400), fill="#F59E0B", width=2, label="HTTP/REST", font=font)

    draw_arrow(draw, (880, 220), (970, 180), fill="#8B5CF6", width=2, label="Redis RESP", font=font)
    draw_arrow(draw, (880, 260), (970, 280), fill="#8B5CF6", width=2, label="SQL (JDBC)", font=font)

    draw_arrow(draw, (890, 400), (970, 400), fill="#8B5CF6", width=2, label="Kafka Producer", font=font)
    draw_arrow(draw, (1130, 400), (1190, 400), fill="#D946EF", width=2, label="Consumer", font=font)

    draw_arrow(draw, (1270, 360), (1270, 310), fill="#64748B", width=2, label="S3 PutObject", font=font)
    draw_arrow(draw, (1270, 440), (1270, 490), fill="#64748B", width=2, label="Index Docs", font=font)

    img.save(output_path)
    print(f"Generated {output_path}")


def generate_sample3(output_path: Path):
    """Sample 3: Deliberately messy or low-quality, hand-drawn whiteboard style."""
    random.seed(42)
    w, h = 1100, 750
    img = Image.new("RGB", (w, h), color="#FAF7F2")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    # Add whiteboard marker streaks / smudges
    for _ in range(15):
        sx = random.randint(50, w - 100)
        sy = random.randint(50, h - 100)
        draw.arc([sx, sy, sx + 80, sy + 30], start=0, end=180, fill="#E6DFD5", width=2)

    def draw_wobbly_box(x0, y0, x1, y1, stroke="#2B2D42"):
        # Draw uneven rectangle with slight jitter
        points = [
            (x0 + random.randint(-2, 2), y0 + random.randint(-2, 2)),
            (x1 + random.randint(-2, 2), y0 + random.randint(-3, 1)),
            (x1 + random.randint(-1, 3), y1 + random.randint(-2, 2)),
            (x0 + random.randint(-3, 1), y1 + random.randint(-1, 3)),
            (x0 + random.randint(-2, 2), y0 + random.randint(-2, 2)),
        ]
        draw.line(points, fill=stroke, width=3, joint="curve")

    def draw_wobbly_arrow(start, end, stroke="#1D3557"):
        x0, y0 = start
        x1, y1 = end
        mid = ((x0 + x1) / 2 + random.randint(-10, 10), (y0 + y1) / 2 + random.randint(-8, 8))
        draw.line([start, mid, end], fill=stroke, width=3)
        # Arrowhead
        draw.line([end, (end[0] - 12, end[1] - 8)], fill=stroke, width=3)
        draw.line([end, (end[0] - 12, end[1] + 8)], fill=stroke, width=3)

    # Top whiteboard text
    draw.text((50, 40), "Whiteboard Draft - System v2 (rough!)", fill="#4A4E69", font=font)

    # Boxes (whiteboard style)
    draw_wobbly_box(80, 250, 230, 360, stroke="#1E3A8A")
    draw.text((110, 290), "User (Browser)", fill="#1E3A8A", font=font)
    draw.text((120, 315), "Mobile app?", fill="#64748B", font=font)

    draw_wobbly_box(350, 240, 500, 370, stroke="#065F46")
    draw.text((385, 290), "Load Balancer", fill="#065F46", font=font)
    draw.text((395, 315), "(nginx?)", fill="#065F46", font=font)

    draw_wobbly_box(620, 230, 780, 380, stroke="#7C2D12")
    draw.text((650, 280), "Core Web API", fill="#7C2D12", font=font)
    draw.text((645, 305), "Django / Celery", fill="#7C2D12", font=font)

    draw_wobbly_box(900, 130, 1040, 240, stroke="#991B1B")
    draw.text((930, 175), "Postgres DB", fill="#991B1B", font=font)

    draw_wobbly_box(900, 380, 1040, 490, stroke="#831843")
    draw.text((935, 425), "Redis Cache", fill="#831843", font=font)

    # Illegible / messy element in corner
    draw_wobbly_box(630, 520, 770, 630, stroke="#6B7280")
    # Scribble lines
    for i in range(5):
        draw.line(
            [(645, 550 + i * 12), (750 + random.randint(-15, 10), 552 + i * 12 + random.randint(-4, 4))],
            fill="#9CA3AF",
            width=2,
        )
    draw.text((645, 600), "??? (unclear service)", fill="#EF4444", font=font)

    # Arrows
    draw_wobbly_arrow((230, 300), (350, 300), stroke="#1E3A8A")
    draw.text((260, 280), "HTTPS", fill="#1E3A8A", font=font)

    draw_wobbly_arrow((500, 300), (620, 300), stroke="#065F46")
    draw.text((530, 280), "HTTP/2", fill="#065F46", font=font)

    draw_wobbly_arrow((780, 280), (900, 190), stroke="#7C2D12")
    draw.text((820, 220), "rw sql?", fill="#7C2D12", font=font)

    draw_wobbly_arrow((780, 330), (900, 430), stroke="#7C2D12")
    draw.text((820, 385), "cache lookups", fill="#7C2D12", font=font)

    # Messy dashed connection to unclear element
    for step in range(530, 610, 15):
        draw.line([(700, step), (700, step + 8)], fill="#9CA3AF", width=2)

    # Slight blur to mimic camera photo of whiteboard
    blurred = img.filter(ImageFilter.GaussianBlur(radius=0.4))
    blurred.save(output_path)
    print(f"Generated {output_path}")


def generate_sample4(output_path: Path):
    """Sample 4: Non-diagram image (scenic landscape with sunset and mountains)."""
    w, h = 900, 600
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)

    # Sky gradient (sunset)
    for y in range(h):
        r = int(255 - (y / h) * 100)
        g = int(120 + (y / h) * 40)
        b = int(60 + (y / h) * 120)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Sun
    sun_center = (450, 260)
    draw.ellipse([sun_center[0] - 60, sun_center[1] - 60, sun_center[0] + 60, sun_center[1] + 60], fill="#FFF3B0")

    # Mountains (back)
    draw.polygon([(0, 450), (250, 280), (500, 450)], fill="#4A3B52")
    draw.polygon([(350, 450), (650, 250), (900, 450)], fill="#3B2E42")

    # Mountains (front)
    draw.polygon([(100, 550), (400, 340), (700, 550)], fill="#292030")
    draw.polygon([(550, 550), (780, 360), (900, 520), (900, 550)], fill="#1D1524")

    # Ground / water
    draw.rectangle([0, 500, w, h], fill="#140E1A")

    img.save(output_path)
    print(f"Generated {output_path}")


def main():
    samples_dir = Path("samples")
    samples_dir.mkdir(parents=True, exist_ok=True)

    generate_sample1(samples_dir / "sample1_simple_web.png")
    generate_sample2(samples_dir / "sample2_microservices_rich.png")
    generate_sample3(samples_dir / "sample3_messy_handdrawn.png")
    generate_sample4(samples_dir / "sample4_non_diagram.png")
    print("All 4 samples created successfully!")


if __name__ == "__main__":
    main()
