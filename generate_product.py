"""
metricFlow — Gerador de dados Produto / SaaS
============================================
Tabelas geradas (schema: raw_product):
  - accounts        : contas SaaS (empresas assinantes)
  - subscriptions   : assinaturas e histórico de planos
  - users           : usuários dentro de cada conta
  - events          : eventos de uso/engajamento (alta cardinalidade)
  - nps_responses   : respostas de NPS
  - support_tickets : tickets de suporte

Modelo de negócio simulado: SaaS B2B por conta (account-based)
  Planos: Starter · Growth · Pro · Enterprise
  Cobrança: monthly ou annual

Uso:
    pip install faker pandas google-cloud-bigquery
    export GOOGLE_APPLICATION_CREDENTIALS="/path/to/key.json"
    python generate_product.py --project SEU_PROJECT --dataset raw_product
"""

import argparse
import random
import uuid
from datetime import datetime, timedelta

import pandas as pd
from faker import Faker
from google.cloud import bigquery

fake = Faker("pt_BR")
random.seed(99)
Faker.seed(99)

N_ACCOUNTS  = 300
N_USERS_PER_ACCOUNT = (2, 25)
N_EVENTS_DAYS = 90
START_DATE  = datetime(2022, 1, 1)
END_DATE    = datetime(2024, 12, 31)

PLANS = ["Starter", "Growth", "Pro", "Enterprise"]
PLAN_WEIGHTS = [0.35, 0.30, 0.22, 0.13]
PLAN_MRR = {
    "Starter":    (49,   199),
    "Growth":     (200,  799),
    "Pro":        (800,  2_499),
    "Enterprise": (2_500, 15_000),
}
BILLING_CYCLES = ["monthly", "annual"]
BILLING_W      = [0.55, 0.45]
SUB_STATUSES = ["active", "trialing", "past_due", "cancelled", "paused"]
SUB_W        = [0.72, 0.08, 0.05, 0.10, 0.05]
EVENT_TYPES = [
    "login", "login", "login",
    "page_view", "page_view", "page_view",
    "feature_used", "feature_used",
    "report_exported", "dashboard_viewed",
    "api_call", "api_call",
    "invite_sent", "settings_changed",
    "upgrade_clicked", "trial_started",
    "integration_connected", "logout",
]
TICKET_CATEGORIES = ["billing", "bug", "feature_request", "onboarding", "performance", "other"]
TICKET_PRIORITIES = ["low", "medium", "high", "critical"]
TICKET_P_WEIGHTS  = [0.35, 0.40, 0.18, 0.07]
TICKET_STATUSES   = ["open", "in_progress", "resolved", "closed"]


def rand_date(start: datetime, end: datetime) -> datetime:
    delta = (end - start).days
    if delta <= 0:
        return start
    return start + timedelta(days=random.randint(0, delta))


def gen_accounts() -> pd.DataFrame:
    rows = []
    for _ in range(N_ACCOUNTS):
        plan    = random.choices(PLANS, weights=PLAN_WEIGHTS)[0]
        billing = random.choices(BILLING_CYCLES, weights=BILLING_W)[0]
        mrr     = round(random.uniform(*PLAN_MRR[plan]), 2)
        arr     = round(mrr * 12 * (0.85 if billing == "annual" else 1), 2)
        created = rand_date(START_DATE, datetime(2024, 6, 1))
        churned = random.random() < 0.12
        rows.append({
            "account_id":       str(uuid.uuid4()),
            "company_name":     fake.company(),
            "domain":           fake.domain_name(),
            "plan":             plan,
            "billing_cycle":    billing,
            "mrr_brl":          mrr,
            "arr_brl":          arr,
            "status":           random.choices(SUB_STATUSES, weights=SUB_W)[0],
            "trial_started_at": created.isoformat() if random.random() < 0.3 else None,
            "activated_at":     (created + timedelta(days=random.randint(0, 14))).isoformat(),
            "churned_at":       (created + timedelta(days=random.randint(30, 730))).isoformat() if churned else None,
            "country":          "BR",
            "state":            random.choice(["SP", "RJ", "MG", "RS", "PR", "SC", "BA"]),
            "created_at":       created.isoformat(),
        })
    return pd.DataFrame(rows)


def gen_subscriptions(accounts: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, acc in accounts.iterrows():
        n_changes    = random.randint(1, 3)
        plan_history = random.sample(PLANS, min(n_changes, len(PLANS)))
        if acc["plan"] not in plan_history:
            plan_history[-1] = acc["plan"]
        sub_start = datetime.fromisoformat(acc["created_at"])
        for i, plan in enumerate(plan_history):
            is_last = i == len(plan_history) - 1
            sub_end = None if is_last else sub_start + timedelta(days=random.randint(60, 365))
            rows.append({
                "subscription_id": str(uuid.uuid4()),
                "account_id":      acc["account_id"],
                "plan":            plan,
                "billing_cycle":   acc["billing_cycle"],
                "mrr_brl":         round(random.uniform(*PLAN_MRR[plan]), 2),
                "status":          acc["status"] if is_last else "cancelled",
                "started_at":      sub_start.isoformat(),
                "ended_at":        sub_end.isoformat() if sub_end else None,
                "created_at":      sub_start.isoformat(),
            })
            if sub_end:
                sub_start = sub_end
    return pd.DataFrame(rows)


def gen_users(accounts: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, acc in accounts.iterrows():
        n_users     = random.randint(*N_USERS_PER_ACCOUNT)
        acc_created = datetime.fromisoformat(acc["created_at"])
        for j in range(n_users):
            joined = rand_date(acc_created, min(acc_created + timedelta(days=365), END_DATE))
            rows.append({
                "user_id":      str(uuid.uuid4()),
                "account_id":   acc["account_id"],
                "name":         fake.name(),
                "email":        fake.email(),
                "role":         "admin" if j == 0 else random.choice(["member", "viewer", "editor"]),
                "is_active":    random.random() > 0.1,
                "last_login_at": rand_date(joined, END_DATE).isoformat(),
                "created_at":   joined.isoformat(),
            })
    return pd.DataFrame(rows)


def gen_events(users: pd.DataFrame) -> pd.DataFrame:
    active_users = users[users["is_active"]].copy()
    cutoff = END_DATE - timedelta(days=N_EVENTS_DAYS)
    rows = []
    for _, user in active_users.iterrows():
        for _ in range(random.randint(5, 120)):
            event_ts = rand_date(cutoff, END_DATE)
            rows.append({
                "event_id":    str(uuid.uuid4()),
                "account_id":  user["account_id"],
                "user_id":     user["user_id"],
                "event_type":  random.choice(EVENT_TYPES),
                "session_id":  str(uuid.uuid4())[:8],
                "platform":    random.choice(["web", "web", "web", "mobile", "api"]),
                "event_date":  event_ts.date().isoformat(),
                "occurred_at": event_ts.isoformat(),
            })
    return pd.DataFrame(rows)


def gen_nps(accounts: pd.DataFrame) -> pd.DataFrame:
    rows = []
    quarters = pd.date_range(start=START_DATE, end=END_DATE, freq="QS")
    for _, acc in accounts.iterrows():
        for q_start in quarters:
            if random.random() > 0.60:
                continue
            plan = acc["plan"]
            if plan == "Enterprise":
                score = random.choices(range(11), weights=[1,1,1,1,1,1,1,2,2,4,4])[0]
            elif plan in ("Pro", "Growth"):
                score = random.choices(range(11), weights=[1,1,1,1,1,2,2,3,3,4,3])[0]
            else:
                score = random.randint(0, 10)
            rows.append({
                "nps_id":       str(uuid.uuid4()),
                "account_id":   acc["account_id"],
                "score":        score,
                "category":     "promoter" if score >= 9 else "passive" if score >= 7 else "detractor",
                "quarter":      f"{q_start.year}-Q{(q_start.month-1)//3+1}",
                "comment":      fake.sentence() if random.random() < 0.4 else None,
                "responded_at": (q_start + timedelta(days=random.randint(0, 89))).isoformat(),
                "created_at":   q_start.isoformat(),
            })
    return pd.DataFrame(rows)


def gen_tickets(accounts: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    user_map = users.groupby("account_id")["user_id"].apply(list).to_dict()
    rows = []
    for _, acc in accounts.iterrows():
        acc_users = user_map.get(acc["account_id"], [])
        if not acc_users:
            continue
        for _ in range(random.randint(0, 20)):
            created  = rand_date(datetime.fromisoformat(acc["created_at"]), END_DATE)
            priority = random.choices(TICKET_PRIORITIES, weights=TICKET_P_WEIGHTS)[0]
            status   = random.choice(TICKET_STATUSES)
            ttc      = random.randint(1 if priority == "critical" else 2,
                                      3 if priority == "critical" else 30)
            rows.append({
                "ticket_id":           str(uuid.uuid4()),
                "account_id":          acc["account_id"],
                "user_id":             random.choice(acc_users),
                "category":            random.choice(TICKET_CATEGORIES),
                "priority":            priority,
                "status":              status,
                "subject":             fake.sentence(nb_words=6),
                "plan_at_creation":    acc["plan"],
                "time_to_close_hours": ttc * 24 if status in ("resolved", "closed") else None,
                "created_at":          created.isoformat(),
                "resolved_at":         (created + timedelta(days=ttc)).isoformat() if status in ("resolved", "closed") else None,
            })
    return pd.DataFrame(rows)


BQ_SCHEMAS = {
    "accounts": [
        bigquery.SchemaField("account_id",       "STRING"),
        bigquery.SchemaField("company_name",     "STRING"),
        bigquery.SchemaField("domain",           "STRING"),
        bigquery.SchemaField("plan",             "STRING"),
        bigquery.SchemaField("billing_cycle",    "STRING"),
        bigquery.SchemaField("mrr_brl",          "FLOAT64"),
        bigquery.SchemaField("arr_brl",          "FLOAT64"),
        bigquery.SchemaField("status",           "STRING"),
        bigquery.SchemaField("trial_started_at", "TIMESTAMP"),
        bigquery.SchemaField("activated_at",     "TIMESTAMP"),
        bigquery.SchemaField("churned_at",       "TIMESTAMP"),
        bigquery.SchemaField("country",          "STRING"),
        bigquery.SchemaField("state",            "STRING"),
        bigquery.SchemaField("created_at",       "TIMESTAMP"),
    ],
    "subscriptions": [
        bigquery.SchemaField("subscription_id", "STRING"),
        bigquery.SchemaField("account_id",      "STRING"),
        bigquery.SchemaField("plan",            "STRING"),
        bigquery.SchemaField("billing_cycle",   "STRING"),
        bigquery.SchemaField("mrr_brl",         "FLOAT64"),
        bigquery.SchemaField("status",          "STRING"),
        bigquery.SchemaField("started_at",      "TIMESTAMP"),
        bigquery.SchemaField("ended_at",        "TIMESTAMP"),
        bigquery.SchemaField("created_at",      "TIMESTAMP"),
    ],
    "users": [
        bigquery.SchemaField("user_id",       "STRING"),
        bigquery.SchemaField("account_id",    "STRING"),
        bigquery.SchemaField("name",          "STRING"),
        bigquery.SchemaField("email",         "STRING"),
        bigquery.SchemaField("role",          "STRING"),
        bigquery.SchemaField("is_active",     "BOOL"),
        bigquery.SchemaField("last_login_at", "TIMESTAMP"),
        bigquery.SchemaField("created_at",    "TIMESTAMP"),
    ],
    "events": [
        bigquery.SchemaField("event_id",    "STRING"),
        bigquery.SchemaField("account_id",  "STRING"),
        bigquery.SchemaField("user_id",     "STRING"),
        bigquery.SchemaField("event_type",  "STRING"),
        bigquery.SchemaField("session_id",  "STRING"),
        bigquery.SchemaField("platform",    "STRING"),
        bigquery.SchemaField("event_date",  "DATE"),
        bigquery.SchemaField("occurred_at", "TIMESTAMP"),
    ],
    "nps_responses": [
        bigquery.SchemaField("nps_id",       "STRING"),
        bigquery.SchemaField("account_id",   "STRING"),
        bigquery.SchemaField("score",        "INT64"),
        bigquery.SchemaField("category",     "STRING"),
        bigquery.SchemaField("quarter",      "STRING"),
        bigquery.SchemaField("comment",      "STRING"),
        bigquery.SchemaField("responded_at", "TIMESTAMP"),
        bigquery.SchemaField("created_at",   "TIMESTAMP"),
    ],
    "support_tickets": [
        bigquery.SchemaField("ticket_id",           "STRING"),
        bigquery.SchemaField("account_id",          "STRING"),
        bigquery.SchemaField("user_id",             "STRING"),
        bigquery.SchemaField("category",            "STRING"),
        bigquery.SchemaField("priority",            "STRING"),
        bigquery.SchemaField("status",              "STRING"),
        bigquery.SchemaField("subject",             "STRING"),
        bigquery.SchemaField("plan_at_creation",    "STRING"),
        bigquery.SchemaField("time_to_close_hours", "FLOAT64"),
        bigquery.SchemaField("created_at",          "TIMESTAMP"),
        bigquery.SchemaField("resolved_at",         "TIMESTAMP"),
    ],
}


def load_to_bq(client, project, dataset, table_name, df):
    table_ref  = f"{project}.{dataset}.{table_name}"

    # Converter TODAS as colunas de string para tipos apropriados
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
    print(f"  ✓ {table_name:25s} → {len(df):>7,} linhas carregadas")


def main():
    parser = argparse.ArgumentParser(description="metricFlow — Produto/SaaS seed")
    parser.add_argument("--project", required=True)
    parser.add_argument("--dataset", default="raw_product")
    args = parser.parse_args()

    client = bigquery.Client(project=args.project)
    ds_ref = bigquery.Dataset(f"{args.project}.{args.dataset}")
    ds_ref.location = "US"
    client.create_dataset(ds_ref, exists_ok=True)
    print(f"\n📦 Dataset `{args.dataset}` pronto. Gerando dados...\n")

    accounts      = gen_accounts()
    subscriptions = gen_subscriptions(accounts)
    users         = gen_users(accounts)
    events        = gen_events(users)
    nps           = gen_nps(accounts)
    tickets       = gen_tickets(accounts, users)

    print("⬆️  Carregando no BigQuery...\n")
    for name, df in [
        ("accounts",        accounts),
        ("subscriptions",   subscriptions),
        ("users",           users),
        ("events",          events),
        ("nps_responses",   nps),
        ("support_tickets", tickets),
    ]:
        load_to_bq(client, args.project, args.dataset, name, df)

    total = sum(len(d) for d in [accounts, subscriptions, users, events, nps, tickets])
    print(f"\n✅ Produto/SaaS concluído — {total:,} registros totais em `{args.dataset}`")


if __name__ == "__main__":
    main()
