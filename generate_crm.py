"""
metricFlow — Gerador de dados CRM / Vendas
==========================================
Tabelas geradas (schema: raw_crm):
  - customers        : cadastro de clientes
  - sellers          : vendedores / representantes
  - opportunities    : oportunidades no funil de vendas
  - orders           : pedidos fechados
  - order_items      : itens de cada pedido
  - products         : catálogo de produtos

Uso:
    pip install faker pandas google-cloud-bigquery
    export GOOGLE_APPLICATION_CREDENTIALS="/path/to/key.json"
    python generate_crm.py --project SEU_PROJECT --dataset raw_crm --rows 5000
"""

import argparse
import random
import uuid
from datetime import datetime, timedelta

import pandas as pd
from faker import Faker
from google.cloud import bigquery

fake = Faker("pt_BR")
random.seed(42)
Faker.seed(42)

# ── Configurações de volume ──────────────────────────────────────────────────
N_CUSTOMERS   = 800
N_SELLERS     = 20
N_PRODUCTS    = 60
N_ORDERS      = 3000   # ~3 anos de histórico
START_DATE    = datetime(2022, 1, 1)
END_DATE      = datetime(2024, 12, 31)

# ── Enums de domínio ─────────────────────────────────────────────────────────
SEGMENTS      = ["SMB", "Mid-Market", "Enterprise"]
STAGES        = ["Prospecting", "Qualification", "Proposal", "Negotiation", "Closed Won", "Closed Lost"]
STAGE_WEIGHTS = [0.25, 0.20, 0.18, 0.12, 0.15, 0.10]
CHANNELS      = ["Inbound", "Outbound", "Referral", "Partner", "Event"]
CATEGORIES    = ["Software", "Hardware", "Services", "Support", "Training"]
STATUSES      = ["pending", "processing", "shipped", "delivered", "cancelled", "returned"]
STATUS_W      = [0.05, 0.08, 0.07, 0.70, 0.07, 0.03]
STATES_BR     = ["SP", "RJ", "MG", "RS", "PR", "SC", "BA", "CE", "PE", "GO"]


def rand_date(start: datetime, end: datetime) -> datetime:
    delta = (end - start).days
    return start + timedelta(days=random.randint(0, delta))


# ─────────────────────────────────────────────────────────────────────────────
# Geradores de tabelas
# ─────────────────────────────────────────────────────────────────────────────

def gen_sellers() -> pd.DataFrame:
    rows = []
    for _ in range(N_SELLERS):
        rows.append({
            "seller_id":   str(uuid.uuid4()),
            "name":        fake.name(),
            "email":       fake.email(),
            "region":      random.choice(STATES_BR[:5]),
            "team":        random.choice(["SMB Team", "Enterprise Team", "Partner Team"]),
            "hire_date":   rand_date(datetime(2019, 1, 1), datetime(2023, 6, 1)).date().isoformat(),
            "is_active":   random.random() > 0.1,
            "quota_brl":   round(random.uniform(80_000, 400_000), 2),
            "created_at":  datetime.utcnow().isoformat(),
        })
    return pd.DataFrame(rows)


def gen_customers() -> pd.DataFrame:
    rows = []
    for _ in range(N_CUSTOMERS):
        segment = random.choice(SEGMENTS)
        rows.append({
            "customer_id":   str(uuid.uuid4()),
            "company_name":  fake.company(),
            "segment":       segment,
            "industry":      fake.bs().split(" ")[-1].title(),
            "state":         random.choice(STATES_BR),
            "city":          fake.city(),
            "email":         fake.company_email(),
            "phone":         fake.phone_number(),
            "annual_revenue_brl": round(random.uniform(
                100_000 if segment == "SMB" else
                1_000_000 if segment == "Mid-Market" else 10_000_000,
                500_000 if segment == "SMB" else
                10_000_000 if segment == "Mid-Market" else 500_000_000
            ), 2),
            "employees_count": random.randint(
                1 if segment == "SMB" else
                50 if segment == "Mid-Market" else 500,
                49 if segment == "SMB" else
                499 if segment == "Mid-Market" else 10_000
            ),
            "channel":      random.choice(CHANNELS),
            "created_at":   rand_date(START_DATE, END_DATE).isoformat(),
            "is_active":    random.random() > 0.08,
        })
    return pd.DataFrame(rows)


def gen_products() -> pd.DataFrame:
    rows = []
    for _ in range(N_PRODUCTS):
        category = random.choice(CATEGORIES)
        price    = round(random.uniform(99, 49_999), 2)
        rows.append({
            "product_id":   str(uuid.uuid4()),
            "sku":          fake.bothify("??-####-??").upper(),
            "name":         fake.catch_phrase(),
            "category":     category,
            "unit_price_brl": price,
            "cost_brl":     round(price * random.uniform(0.3, 0.65), 2),
            "is_active":    random.random() > 0.12,
            "created_at":   rand_date(START_DATE, datetime(2022, 6, 1)).isoformat(),
        })
    return pd.DataFrame(rows)


def gen_opportunities(customers: pd.DataFrame, sellers: pd.DataFrame) -> pd.DataFrame:
    customer_ids = customers["customer_id"].tolist()
    seller_ids   = sellers["seller_id"].tolist()
    rows = []
    for _ in range(int(N_ORDERS * 1.4)):   # mais opps do que pedidos (conversão ~70%)
        created = rand_date(START_DATE, END_DATE)
        stage   = random.choices(STAGES, weights=STAGE_WEIGHTS)[0]
        closed  = created + timedelta(days=random.randint(7, 120)) if "Closed" in stage else None
        rows.append({
            "opportunity_id":   str(uuid.uuid4()),
            "customer_id":      random.choice(customer_ids),
            "seller_id":        random.choice(seller_ids),
            "name":             fake.catch_phrase(),
            "stage":            stage,
            "amount_brl":       round(random.uniform(1_000, 250_000), 2),
            "probability_pct":  {
                "Prospecting": 10, "Qualification": 20, "Proposal": 40,
                "Negotiation": 60, "Closed Won": 100, "Closed Lost": 0
            }[stage],
            "channel":          random.choice(CHANNELS),
            "created_at":       created.isoformat(),
            "closed_at":        closed.isoformat() if closed else None,
            "expected_close_date": (created + timedelta(days=random.randint(30, 180))).date().isoformat(),
        })
    return pd.DataFrame(rows)


def gen_orders(customers: pd.DataFrame, sellers: pd.DataFrame) -> pd.DataFrame:
    customer_ids = customers["customer_id"].tolist()
    seller_ids   = sellers["seller_id"].tolist()
    rows = []
    for _ in range(N_ORDERS):
        order_date = rand_date(START_DATE, END_DATE)
        rows.append({
            "order_id":        str(uuid.uuid4()),
            "customer_id":     random.choice(customer_ids),
            "seller_id":       random.choice(seller_ids),
            "status":          random.choices(STATUSES, weights=STATUS_W)[0],
            "order_date":      order_date.date().isoformat(),
            "delivery_date":   (order_date + timedelta(days=random.randint(1, 30))).date().isoformat(),
            "discount_pct":    round(random.uniform(0, 0.30), 4),
            "payment_method":  random.choice(["boleto", "cartao_credito", "pix", "transferencia"]),
            "shipping_brl":    round(random.uniform(0, 350), 2),
            "created_at":      order_date.isoformat(),
        })
    return pd.DataFrame(rows)


def gen_order_items(orders: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    order_ids   = orders["order_id"].tolist()
    product_ids = products["product_id"].tolist()
    price_map   = dict(zip(products["product_id"], products["unit_price_brl"]))
    rows = []
    for order_id in order_ids:
        n_items = random.randint(1, 5)
        chosen  = random.sample(product_ids, min(n_items, len(product_ids)))
        for prod_id in chosen:
            qty       = random.randint(1, 10)
            unit_price = price_map[prod_id]
            discount   = round(random.uniform(0, 0.25), 4)
            rows.append({
                "item_id":       str(uuid.uuid4()),
                "order_id":      order_id,
                "product_id":    prod_id,
                "quantity":      qty,
                "unit_price_brl": unit_price,
                "discount_pct":  discount,
                "total_brl":     round(qty * unit_price * (1 - discount), 2),
                "created_at":    datetime.utcnow().isoformat(),
            })
    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# BigQuery helpers
# ─────────────────────────────────────────────────────────────────────────────

BQ_SCHEMAS = {
    "sellers": [
        bigquery.SchemaField("seller_id",    "STRING"),
        bigquery.SchemaField("name",         "STRING"),
        bigquery.SchemaField("email",        "STRING"),
        bigquery.SchemaField("region",       "STRING"),
        bigquery.SchemaField("team",         "STRING"),
        bigquery.SchemaField("hire_date",    "DATE"),
        bigquery.SchemaField("is_active",    "BOOL"),
        bigquery.SchemaField("quota_brl",    "FLOAT64"),
        bigquery.SchemaField("created_at",   "TIMESTAMP"),
    ],
    "customers": [
        bigquery.SchemaField("customer_id",          "STRING"),
        bigquery.SchemaField("company_name",         "STRING"),
        bigquery.SchemaField("segment",              "STRING"),
        bigquery.SchemaField("industry",             "STRING"),
        bigquery.SchemaField("state",                "STRING"),
        bigquery.SchemaField("city",                 "STRING"),
        bigquery.SchemaField("email",                "STRING"),
        bigquery.SchemaField("phone",                "STRING"),
        bigquery.SchemaField("annual_revenue_brl",   "FLOAT64"),
        bigquery.SchemaField("employees_count",      "INT64"),
        bigquery.SchemaField("channel",              "STRING"),
        bigquery.SchemaField("created_at",           "TIMESTAMP"),
        bigquery.SchemaField("is_active",            "BOOL"),
    ],
    "products": [
        bigquery.SchemaField("product_id",      "STRING"),
        bigquery.SchemaField("sku",             "STRING"),
        bigquery.SchemaField("name",            "STRING"),
        bigquery.SchemaField("category",        "STRING"),
        bigquery.SchemaField("unit_price_brl",  "FLOAT64"),
        bigquery.SchemaField("cost_brl",        "FLOAT64"),
        bigquery.SchemaField("is_active",       "BOOL"),
        bigquery.SchemaField("created_at",      "TIMESTAMP"),
    ],
    "opportunities": [
        bigquery.SchemaField("opportunity_id",      "STRING"),
        bigquery.SchemaField("customer_id",         "STRING"),
        bigquery.SchemaField("seller_id",           "STRING"),
        bigquery.SchemaField("name",                "STRING"),
        bigquery.SchemaField("stage",               "STRING"),
        bigquery.SchemaField("amount_brl",          "FLOAT64"),
        bigquery.SchemaField("probability_pct",     "INT64"),
        bigquery.SchemaField("channel",             "STRING"),
        bigquery.SchemaField("created_at",          "TIMESTAMP"),
        bigquery.SchemaField("closed_at",           "TIMESTAMP"),
        bigquery.SchemaField("expected_close_date", "DATE"),
    ],
    "orders": [
        bigquery.SchemaField("order_id",       "STRING"),
        bigquery.SchemaField("customer_id",    "STRING"),
        bigquery.SchemaField("seller_id",      "STRING"),
        bigquery.SchemaField("status",         "STRING"),
        bigquery.SchemaField("order_date",     "DATE"),
        bigquery.SchemaField("delivery_date",  "DATE"),
        bigquery.SchemaField("discount_pct",   "FLOAT64"),
        bigquery.SchemaField("payment_method", "STRING"),
        bigquery.SchemaField("shipping_brl",   "FLOAT64"),
        bigquery.SchemaField("created_at",     "TIMESTAMP"),
    ],
    "order_items": [
        bigquery.SchemaField("item_id",        "STRING"),
        bigquery.SchemaField("order_id",       "STRING"),
        bigquery.SchemaField("product_id",     "STRING"),
        bigquery.SchemaField("quantity",       "INT64"),
        bigquery.SchemaField("unit_price_brl", "FLOAT64"),
        bigquery.SchemaField("discount_pct",   "FLOAT64"),
        bigquery.SchemaField("total_brl",      "FLOAT64"),
        bigquery.SchemaField("created_at",     "TIMESTAMP"),
    ],
}


def load_to_bq(client: bigquery.Client, project: str, dataset: str,
               table_name: str, df: pd.DataFrame) -> None:
    table_ref = f"{project}.{dataset}.{table_name}"

    # Converter TODAS as colunas para tipos apropriados
    df = df.copy()
    for field in BQ_SCHEMAS[table_name]:
        col = field.name
        if col not in df.columns:
            continue

        if field.field_type in ("TIMESTAMP", "DATE"):
            # Converter strings ISO para datetime, mantendo NaT para None
            df[col] = df[col].apply(
                lambda x: pd.Timestamp(x, tz='UTC') if x is not None and isinstance(x, str) else (pd.NaT if x is None else x)
            )
        elif field.field_type == "INT64":
            # Converter para int, mantendo dados válidos
            df[col] = df[col].apply(
                lambda x: int(x) if x is not None and isinstance(x, (int, str)) and str(x).strip() else 0
            )
        elif field.field_type == "FLOAT64":
            # Converter para float
            df[col] = pd.to_numeric(df[col], errors='coerce')
        elif field.field_type == "BOOL":
            # Converter para bool
            df[col] = df[col].astype(bool)

    job_config = bigquery.LoadJobConfig(
        schema=BQ_SCHEMAS[table_name],
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    job = client.load_table_from_dataframe(df, table_ref, job_config=job_config)
    job.result()
    print(f"  ✓ {table_name:20s} → {len(df):>6,} linhas carregadas")


# ─────────────────────────────────────────────────────────────────────────────
# Entrypoint
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="metricFlow — CRM seed")
    parser.add_argument("--project", required=True,  help="GCP project ID")
    parser.add_argument("--dataset", default="raw_crm", help="BigQuery dataset")
    parser.add_argument("--rows",    type=int, default=N_ORDERS, help="Qtd base de pedidos")
    args = parser.parse_args()

    client = bigquery.Client(project=args.project)

    # Cria dataset se não existir
    ds_ref = bigquery.Dataset(f"{args.project}.{args.dataset}")
    ds_ref.location = "US"
    client.create_dataset(ds_ref, exists_ok=True)
    print(f"\n📦 Dataset `{args.dataset}` pronto. Gerando dados...\n")

    sellers      = gen_sellers()
    customers    = gen_customers()
    products     = gen_products()
    opportunities= gen_opportunities(customers, sellers)
    orders       = gen_orders(customers, sellers)
    order_items  = gen_order_items(orders, products)

    print("⬆️  Carregando no BigQuery...\n")
    for name, df in [
        ("sellers",       sellers),
        ("customers",     customers),
        ("products",      products),
        ("opportunities", opportunities),
        ("orders",        orders),
        ("order_items",   order_items),
    ]:
        load_to_bq(client, args.project, args.dataset, name, df)

    total = sum(len(d) for d in [sellers, customers, products, opportunities, orders, order_items])
    print(f"\n✅ CRM concluído — {total:,} registros totais inseridos em `{args.dataset}`")


if __name__ == "__main__":
    main()
