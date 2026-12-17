"""Writes docs/diagrams/architecture.drawio (9 pages). Run: python scripts/generate_diagrams.py
Export: draw.io -x -f png -p <page, from 1> -o docs/diagrams/<n>.png docs/diagrams/architecture.drawio
"""

import pathlib
from xml.sax.saxutils import escape

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "diagrams" / "architecture.drawio"

# One color meaning on every page
OURS = "#1971C2"  # built in this repo
EXT = "#E8590C"  # outside systems and people's tools
DATA = "#2B8A3E"  # data stores, queues, caches
INFRA = "#495057"  # hosting, CI, network
RED = "#C92A2A"  # failure path
GREY = "#868E96"
FILL = {OURS: "#E7F5FF", EXT: "#FFF4E6", DATA: "#EBFBEE", INFRA: "#F1F3F5", RED: "#FFF5F5"}

# AWS architecture icon colors (official categories)
AWS_COMPUTE = "#ED7100"
AWS_DB = "#C925D1"
AWS_STORAGE = "#7AA116"
AWS_NET = "#8C4FFF"
AWS_SEC = "#DD344C"
AWS_MGMT = "#E7157B"
AWS_APP = "#E7157B"


class Page:
    def __init__(self, key, name, w=1500, h=900):
        self.key, self.name, self.w, self.h = key, name, w, h
        self.cells, self.n = [], 1

    def id(self):
        self.n += 1
        return f"{self.key}{self.n}"

    def add(self, style, value="", x=0, y=0, w=120, h=60, parent="1", edge=False, src=None, tgt=None, points=None):
        cid = self.id()
        a = f'id="{cid}" value="{escape(value, {chr(34): "&quot;"})}" style="{style}" parent="{parent}"'
        if edge:
            a += ' edge="1"' + (f' source="{src}"' if src else "") + (f' target="{tgt}"' if tgt else "")
            pts = ""
            if points:
                pts = '<Array as="points">' + "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points) + "</Array>"
            geo = f'<mxGeometry relative="1" as="geometry">{pts}</mxGeometry>'
        else:
            a += ' vertex="1"'
            geo = f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
        self.cells.append(f"<mxCell {a}>{geo}</mxCell>")
        return cid

    def title(self, text, sub=""):
        self.add("text;html=1;fontSize=20;fontStyle=1;align=left;verticalAlign=middle;", text, 40, 16, 1000, 32)
        if sub:
            self.add(
                "text;html=1;fontSize=12;fontColor=#495057;align=left;verticalAlign=middle;", sub, 40, 46, 1300, 22
            )

    def box(self, label, x, y, w, h, color, bold=False, size=12):
        return self.add(
            f"rounded=1;arcSize=8;html=1;whiteSpace=wrap;fillColor={FILL.get(color, '#FFFFFF')};strokeColor={color};"
            f"strokeWidth=1.5;fontSize={size};{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def db(self, label, x, y, w=120, h=74, color=DATA):
        return self.add(
            f"shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=10;html=1;whiteSpace=wrap;fillColor={FILL[color]};"
            f"strokeColor={color};strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def queue(self, label, x, y, w=150, h=48):
        return self.add(
            f"shape=mxgraph.basic.layered_rect;dx=8;html=1;whiteSpace=wrap;fillColor={FILL[DATA]};strokeColor={DATA};"
            "strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def redis(self, label, x, y, size=54):
        # Official Redis logo shape from the draw.io "mscae" / "cisco" set is not stable; use the AWS ElastiCache icon.
        return self.aws("elasticache_for_redis", label, x, y, AWS_DB, size)

    def group(self, label, x, y, w, h, color, dashed=True):
        return self.add(
            f"rounded=1;arcSize=3;html=1;fillColor=none;{'dashed=1;' if dashed else ''}strokeColor={color};strokeWidth=2;"
            f"verticalAlign=top;align=left;spacingLeft=10;spacingTop=4;fontStyle=1;fontColor={color};fontSize=12;",
            label,
            x,
            y,
            w,
            h,
        )

    def aws_group(self, kind, label, x, y, w, h, stroke, dashed=False):
        icons = {
            "cloud": "group_aws_cloud_alt",
            "region": "group_region",
            "vpc": "group_vpc2",
            "public": "group_security_group",
            "private": "group_security_group",
            "az": None,
        }
        icon = icons.get(kind)
        style = (
            f"points=[];outlineConnect=0;html=1;whiteSpace=wrap;fontSize=12;fontStyle=1;container=1;collapsible=0;"
            f"recursiveResize=0;shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.{icon};strokeColor={stroke};fillColor=none;"
            f"verticalAlign=top;align=left;spacingLeft=30;fontColor={stroke};{'dashed=1;' if dashed else 'dashed=0;'}"
            if icon
            else f"rounded=0;html=1;fillColor=none;dashed=1;strokeColor={stroke};verticalAlign=top;align=center;fontColor={stroke};fontSize=12;fontStyle=1;"
        )
        return self.add(style, label, x, y, w, h)

    def aws(self, res, label, x, y, color, size=54):
        return self.add(
            f"sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;fillColor={color};strokeColor=#ffffff;dashed=0;"
            f"verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;"
            f"shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{res};labelBackgroundColor=#FFFFFF;",
            label,
            x,
            y,
            size,
            size,
        )

    def person(self, label, x, y):
        return self.add(
            "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;outlineConnect=0;fontSize=12;"
            "strokeColor=#343A40;fillColor=#FFFFFF;",
            label,
            x,
            y,
            30,
            56,
        )

    def arrow(self, s, t, label="", color=GREY, dashed=False, points=None, both=False):
        return self.add(
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;strokeColor={color};strokeWidth=1.5;"
            f"fontSize=10;labelBackgroundColor=#FFFFFF;{'dashed=1;' if dashed else ''}{'startArrow=block;startFill=1;' if both else ''}",
            label,
            edge=True,
            src=s,
            tgt=t,
            points=points,
        )

    def line(self, s, t, label=""):
        return self.add(
            f"endArrow=none;html=1;strokeColor={GREY};fontSize=10;labelBackgroundColor=#FFFFFF;",
            label,
            edge=True,
            src=s,
            tgt=t,
        )

    def text(self, label, x, y, w=300, h=24, size=11, bold=False, color="#212529", align="left"):
        return self.add(
            f"text;html=1;whiteSpace=wrap;align={align};verticalAlign=middle;fontSize={size};fontColor={color};"
            f"{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def legend(self, x, y):
        self.text("Legend", x, y, 120, 20, 12, True)
        for i, (c, t) in enumerate(
            [
                (OURS, "Built in this repo"),
                (EXT, "Outside system / user tool"),
                (DATA, "Data store / queue / cache"),
                (INFRA, "Hosting / CI / network"),
                (RED, "Failure path"),
            ]
        ):
            self.add(
                f"rounded=1;html=1;fillColor={FILL[c]};strokeColor={c};strokeWidth=1.5;", "", x, y + 26 + i * 22, 16, 14
            )
            self.text(t, x + 24, y + 21 + i * 22, 190, 22, 11)

    def table(self, title, fields, x, y, color=DATA, w=240):
        h = 26 + 16 * len(fields)
        cid = self.add(
            f"swimlane;fontStyle=1;startSize=26;fillColor={FILL.get(color, '#fff')};strokeColor={color};html=1;fontSize=12;",
            title,
            x,
            y,
            w,
            h,
        )
        self.add(
            "text;html=1;align=left;verticalAlign=top;spacingLeft=6;fontSize=10;whiteSpace=wrap;",
            "<br>".join(fields),
            0,
            26,
            w,
            h - 26,
            parent=cid,
        )
        return cid

    def az(self, path, label, x, y, size=50):
        return self.add(
            f"image;aspect=fixed;html=1;points=[];align=center;fontSize=11;image=img/lib/azure2/{path}.svg;"
            "verticalLabelPosition=bottom;verticalAlign=top;labelBackgroundColor=#FFFFFF;",
            label,
            x,
            y,
            size,
            size,
        )

    def phone(self, label, x, y, color=OURS):
        return self.add(
            f"shape=mxgraph.android.phone2;strokeWidth=2;html=1;fillColor={FILL[color]};strokeColor={color};"
            "verticalLabelPosition=bottom;verticalAlign=top;fontSize=11;whiteSpace=wrap;",
            label,
            x,
            y,
            50,
            90,
        )

    def state(self, label, x, y, color=OURS, w=150, h=50):
        return self.add(
            f"rounded=1;arcSize=30;html=1;whiteSpace=wrap;fillColor={FILL[color]};strokeColor={color};fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def dot(self, x, y):
        return self.add("ellipse;html=1;fillColor=#212529;strokeColor=none;", "", x, y, 20, 20)

    def xml(self):
        edges = [c for c in self.cells if 'edge="1"' in c]
        others = [c for c in self.cells if 'edge="1"' not in c]
        body = '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(edges + others)
        return (
            f'<diagram id="{self.key}" name="{escape(self.name)}"><mxGraphModel dx="{self.w}" dy="{self.h}" grid="1" gridSize="10" '
            f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.w}" '
            f'pageHeight="{self.h}" math="0" shadow="0"><root>{body}</root></mxGraphModel></diagram>'
        )


pages = []


def msg(p, xs, a, b, label, y, color="#212529"):
    p.add(
        f"endArrow=block;endFill=1;html=1;strokeColor={color};fontSize=10;labelBackgroundColor=#FFFFFF;verticalAlign=bottom;fontColor={color};",
        label,
        edge=True,
    )
    p.cells[-1] = p.cells[-1].replace(
        '<mxGeometry relative="1" as="geometry"></mxGeometry>',
        f'<mxGeometry relative="1" as="geometry"><mxPoint x="{xs[a]}" y="{y}" as="sourcePoint"/><mxPoint x="{xs[b]}" y="{y}" as="targetPoint"/></mxGeometry>'
        if a != b
        # A call to itself: a short loop to the right of the lifeline.
        else f'<mxGeometry relative="1" as="geometry"><mxPoint x="{xs[a]}" y="{y - 8}" as="sourcePoint"/><mxPoint x="{xs[a]}" y="{y + 8}" as="targetPoint"/>'
        f'<Array as="points"><mxPoint x="{xs[a] + 40}" y="{y - 8}"/><mxPoint x="{xs[a] + 40}" y="{y + 8}"/></Array></mxGeometry>',
    )


def lifelines(p, cols, top=90, gap=270, x0=60, height=780):
    xs = []
    for i, (n, c) in enumerate(cols):
        x = x0 + i * gap
        xs.append(x + 90)
        p.box(f"<b>{n}</b>", x, top, 180, 40, c)
        p.add(
            f"line;strokeWidth=1;direction=south;html=1;dashed=1;strokeColor={GREY};", "", x + 89, top + 40, 2, height
        )
    return xs



# 1 Context
p = Page("ctx", "1 System context", 1400, 620)
p.title("System context", "eShopOnWeb modernized in place: same URLs for every client")
sh = p.person("Shopper", 80, 120)
adm = p.person("Admin", 80, 360)
sys_ = p.box("<b>eShop platform</b><br>gateway, monolith,<br>extracted catalog service", 520, 220, 280, 100, OURS, size=13)
ops = p.person("Platform team", 1100, 120)
p.arrow(sh, sys_, "browse, buy")
p.arrow(adm, sys_, "edit catalog")
p.arrow(ops, sys_, "flip flags, watch parity", dashed=True)
pages.append(p)

# 2 Containers
p = Page("cont", "2 Containers", 1700, 860)
p.title("Containers", "Strangler fig: the gateway decides per request; CDC keeps the new store in sync")
gw = p.box("<b>Gateway</b> (YARP, .NET 8)<br>routes, flag check,<br>shadow compare", 60, 300, 230, 100, OURS)
fl = p.box("<b>flagd</b><br>catalog-read %<br>catalog-shadow", 60, 700, 200, 80, INFRA)
web = p.box("<b>Web MVC + Blazor admin</b><br>(monolith)", 430, 120, 230, 70, EXT)
api = p.box("<b>PublicApi</b> (monolith)<br>catalog reads + all writes", 430, 300, 230, 80, EXT)
sql = p.db("SQL Server 2022<br>(CDC on 3 tables)", 780, 290, 170, 100)
dbz = p.box("<b>Debezium</b><br>Kafka Connect", 1050, 300, 170, 70, INFRA)
rp = p.box("<b>Redpanda</b><br>(Kafka API)", 1050, 480, 170, 70, INFRA)
cat = p.box("<b>catalog</b> (Rust)<br>axum + projector<br>+ cache", 430, 560, 230, 90, OURS)
pg = p.db("Postgres<br>read model", 780, 560, 150, 90)
p.arrow(gw, web, "pages", points=[(175, 155)])
p.arrow(gw, api, "flag = monolith")
p.arrow(gw, cat, "flag = catalog", points=[(250, 605)])
p.arrow(fl, gw, "", dashed=True)
p.arrow(web, sql, "")
p.arrow(api, sql, "")
p.arrow(sql, dbz, "transaction log", color=DATA)
p.arrow(dbz, rp, "row changes", color=DATA)
p.arrow(rp, cat, "consume (pattern)", color=DATA, points=[(1135, 700), (545, 700)])
p.arrow(cat, pg, "")
pages.append(p)

# 3 Deployment
p = Page("dep", "3 Deployment", 1500, 680)
p.title("Deployment (Azure target)", "Local: Docker Compose; Azure: Container Apps + managed data services")
p.group("Azure Container Apps environment", 40, 100, 760, 440, INFRA)
for i, t in enumerate(["gateway (2+)", "web", "publicapi", "catalog (2+)", "flagd"]):
    p.box(t, 80 + (i % 3) * 230, 160 + (i // 3) * 120, 200, 60, OURS if t.startswith(("gateway", "catalog", "flagd")) else EXT)
p.box("Debezium on Container Apps<br>(or Event Hubs Kafka + Connect)", 80, 420, 300, 60, INFRA)
p.db("Azure SQL MI<br>(CDC)", 900, 140, 150, 90)
p.db("Azure Database<br>for PostgreSQL", 900, 300, 150, 90)
p.box("Event Hubs<br>(Kafka endpoint)", 900, 460, 170, 60, INFRA)
pages.append(p)

# 4 Data flow
p = Page("df", "4 Data flow", 1700, 420)
p.title("Data flow: an admin price change reaching the new service")
prev = None
for i, (t, c) in enumerate([("Admin PUT<br>/api/catalog-items", EXT), ("Monolith<br>EF Core UPDATE", EXT), ("SQL Server log<br>+ CDC tables", INFRA), ("Debezium<br>change event", INFRA),
                            ("Redpanda topic<br>dbo.Catalog", INFRA), ("Projector: upsert<br>if LSN newer", OURS), ("Postgres row", OURS), ("Cache generation +1", OURS)]):
    b = p.box(t, 20 + i * 205, 170, 180, 70, c)
    if prev:
        p.arrow(prev, b, "")
    prev = b
pages.append(p)

# 5 Sequence
p = Page("seq", "5 Sequence", 1700, 800)
p.title("Sequence: a catalog read during cutover, with failure paths")
xs = lifelines(p, [("Client", EXT), ("Gateway", OURS), ("flagd", INFRA), ("catalog (Rust)", OURS), ("Monolith API", EXT)], gap=300, height=660)
y = 160
for a, b, label in [(0, 1, "GET /api/catalog-items?..."), (1, 2, "evaluate catalog-read (user key)"), (2, 1, "variant = catalog (x%)"),
                    (1, 3, "proxy"), (3, 1, "200 JSON (same contract)"), (1, 0, "200 + X-Served-By"),
                    (1, 4, "variant = monolith: proxy, shadow copy to catalog")]:
    msg(p, xs, a, b, label, y)
    y += 48
y += 10
p.text("<b>Failure paths</b>", 60, y, 300, 24, color=RED)
for a, b, label in [(2, 1, "flagd down -> default variant: monolith"), (1, 3, "catalog unhealthy -> health check removes it, flag to 0%"),
                    (3, 3, "Kafka down -> serves last data, lag metric grows")]:
    y += 42
    msg(p, xs, a, b, label, y, RED)
pages.append(p)

# 6 Use cases
p = Page("uc", "6 Use cases", 1200, 560)
p.title("Use cases")
sh = p.person("Shopper", 80, 140)
ad = p.person("Admin", 80, 340)
pt = p.person("Platform team", 1050, 240)
p.group("eShop platform", 300, 90, 600, 440, OURS)
uc = {}
for i, (k, label) in enumerate([("browse", "Browse catalog"), ("buy", "Basket and checkout"), ("edit", "Edit catalog items"),
                                ("shift", "Shift traffic by flag"), ("parity", "Check parity (shadow)"), ("roll", "Roll back in seconds")]):
    uc[k] = p.add("ellipse;whiteSpace=wrap;html=1;fillColor=#E7F5FF;strokeColor=#1971C2;fontSize=12;", label, 380 + (i % 2) * 260, 120 + (i // 2) * 120, 220, 56)
for k in ("browse", "buy"):
    p.line(sh, uc[k])
p.line(ad, uc["edit"])
for k in ("shift", "parity", "roll"):
    p.line(pt, uc[k])
pages.append(p)

# 7 Modules
p = Page("mod", "7 Modules", 1400, 520)
p.title("Modules")
m = {}
for k, label, x, y, c in [("gw", "gateway/Program.cs<br>routing, flag, metrics", 60, 120, OURS), ("sc", "gateway/ShadowComparer.cs<br>JSON diff", 60, 300, OURS),
                          ("main", "catalog-rs/src/main.rs<br>HTTP, cache, consumer", 400, 120, OURS), ("proj", "catalog-rs/src/projector.rs<br>decode, LSN-guarded apply", 400, 300, OURS),
                          ("model", "catalog-rs/src/model.rs<br>DTO contract", 740, 120, OURS), ("cdc", "cdc/*.sql, connector.json", 740, 300, INFRA),
                          ("mono", "monolith/ (eShopOnWeb)", 1080, 120, EXT), ("load", "load/cutover.js, scripts/parity.py", 1080, 300, INFRA)]:
    m[k] = p.box(label, x, y, 260, 60, c)
for a_, b_ in [("gw", "sc"), ("main", "proj"), ("main", "model")]:
    p.arrow(m[a_], m[b_], "")
pages.append(p)

# 8 Data model
p = Page("erd", "8 Data model", 1400, 560)
p.title("Data model", "Source tables (SQL Server) and the read model (Postgres)")
p.table("dbo.Catalog", ["Id (HiLo)", "Name, Description", "Price decimal(18,2)", "PictureUri", "CatalogTypeId, CatalogBrandId"], 60, 100, color=GREY)
p.table("dbo.CatalogBrands / Types", ["Id", "Brand / Type"], 60, 360, color=GREY)
p.table("catalog_item", ["id PK", "name, description", "price numeric(18,2) CHECK >= 0", "picture_uri", "catalog_type_id, catalog_brand_id", "lsn (last applied)", "deleted (tombstone)"], 520, 100)
p.table("catalog_brand / catalog_type", ["id PK", "name", "lsn", "deleted"], 520, 380)
p.table("projector_state", ["topic PK", "last_lsn", "last_source_ms", "applied"], 960, 100, color=DATA)
pages.append(p)

# 9 State machines
p = Page("st", "9 State machines", 1400, 500)
p.title("State machines", "Cutover of a route, and a read-model row")
d = p.dot(40, 165)
s1 = p.state("monolith only", 90, 150)
s2 = p.state("shadow (compare)", 300, 150)
s3 = p.state("canary 10%", 510, 150)
s4 = p.state("50%", 720, 150)
s5 = p.state("100% new", 930, 150, DATA)
for a_, b_, l in [(d, s1, ""), (s1, s2, "parity ok"), (s2, s3, "0 mismatches"), (s3, s4, "0 errors"), (s4, s5, "0 errors")]:
    p.arrow(a_, b_, l)
p.arrow(s5, s1, "rollback (flag 0%)", dashed=True, color=RED, points=[(1005, 250), (165, 250)])
r0 = p.dot(40, 385)
r1 = p.state("absent", 90, 370)
r2 = p.state("live (lsn n)", 340, 370, DATA)
r3 = p.state("tombstone", 600, 370, RED)
p.arrow(r0, r1, "")
p.arrow(r1, r2, "insert / snapshot")
p.arrow(r2, r2, "update if lsn newer", points=[(415, 330), (470, 330)])
p.arrow(r2, r3, "delete")
p.arrow(r3, r2, "re-insert with newer lsn", dashed=True, points=[(675, 460), (415, 460)])
pages.append(p)

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text('<mxfile host="generate_diagrams.py">' + "".join(pg.xml() for pg in pages) + "</mxfile>\n", encoding="utf-8")
print(f"{OUT}: {len(pages)} pages")
