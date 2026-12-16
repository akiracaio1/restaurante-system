import json
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from database import engine, Base
from rbac_db import apply_rbac_migrations
from routers import ingredients, recipes
from routers import auth as auth_router
from routers import purchases as purchases_router
from routers import stock as stock_router
from routers import channels as channels_router
from routers import categories as categories_router
from routers import suppliers as suppliers_router
from routers import users as users_router
from routers import api_keys as api_keys_router
from routers import assistant as assistant_router
from routers import notes as notes_router
from routers import mcp as mcp_router
from routers import mcp_costs as mcp_costs_router
import models  # noqa: F401 — registers all models before create_all

logging.basicConfig(level=logging.INFO)

_NEW_COLUMNS = [
    "ALTER TABLE ingredients ADD COLUMN purchase_unit VARCHAR(50)",
    "ALTER TABLE ingredients ADD COLUMN purchase_quantity FLOAT",
    "ALTER TABLE ingredients ADD COLUMN purchase_cost FLOAT",
    "ALTER TABLE ingredients ADD COLUMN yield_percentage FLOAT DEFAULT 100.0",
    "ALTER TABLE ingredients ADD COLUMN reduction_stages TEXT",
    "ALTER TABLE ingredients ADD COLUMN prep_state VARCHAR(20)",
    "ALTER TABLE ingredients ADD COLUMN processing_cost_per_unit FLOAT",
    "ALTER TABLE ingredients ADD COLUMN processing_cost_per_batch FLOAT",
    "ALTER TABLE ingredients ADD COLUMN processing_batch_size FLOAT",
    "ALTER TABLE recipes ADD COLUMN stock_unit VARCHAR(30) DEFAULT 'porção'",
    "ALTER TABLE recipes ADD COLUMN min_stock FLOAT NOT NULL DEFAULT 0",
    "ALTER TABLE purchases ADD COLUMN document VARCHAR(60)",
    "ALTER TABLE api_keys ADD COLUMN scope VARCHAR(20) NOT NULL DEFAULT 'total'",
    "ALTER TABLE purchases ADD COLUMN tax FLOAT DEFAULT 0.0",
    "ALTER TABLE purchases ADD COLUMN freight FLOAT DEFAULT 0.0",
    "ALTER TABLE purchase_items ADD COLUMN allocated_extra FLOAT DEFAULT 0.0",
    "ALTER TABLE recipes ADD COLUMN is_proportional BOOLEAN DEFAULT FALSE",
    "ALTER TABLE recipes ADD COLUMN proportion_base_ingredient_id INTEGER REFERENCES ingredients(id)",
]

_NEW_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS suppliers (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name VARCHAR(200) NOT NULL,
        cnpj VARCHAR(30),
        phone VARCHAR(30),
        email VARCHAR(200),
        contact_name VARCHAR(200),
        address TEXT,
        notes TEXT,
        CONSTRAINT uq_supplier_user_name UNIQUE (user_id, name)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_suppliers_user_id ON suppliers (user_id)",
    """
    CREATE TABLE IF NOT EXISTS sales_channels (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name VARCHAR(120) NOT NULL,
        fee_percent FLOAT,
        fixed_cost FLOAT,
        CONSTRAINT uq_channel_user_name UNIQUE (user_id, name)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_sales_channels_user_id ON sales_channels (user_id)",
    """
    CREATE TABLE IF NOT EXISTS recipe_channel_prices (
        id SERIAL PRIMARY KEY,
        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
        channel_id INTEGER NOT NULL REFERENCES sales_channels(id) ON DELETE CASCADE,
        sale_price FLOAT NOT NULL,
        CONSTRAINT uq_recipe_channel UNIQUE (recipe_id, channel_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_recipe_channel_prices_recipe_id ON recipe_channel_prices (recipe_id)",
    "CREATE INDEX IF NOT EXISTS ix_recipe_channel_prices_channel_id ON recipe_channel_prices (channel_id)",
    """
    CREATE TABLE IF NOT EXISTS recipe_channel_ingredients (
        id SERIAL PRIMARY KEY,
        recipe_channel_price_id INTEGER NOT NULL REFERENCES recipe_channel_prices(id) ON DELETE CASCADE,
        ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
        quantity FLOAT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS categories (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name VARCHAR(100) NOT NULL,
        CONSTRAINT uq_category_user_name UNIQUE (user_id, name)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_categories_user_id ON categories (user_id)",
    """
    CREATE TABLE IF NOT EXISTS recipe_stock (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
        quantity FLOAT NOT NULL DEFAULT 0.0,
        updated_at TIMESTAMP,
        CONSTRAINT uq_recipe_stock_user_recipe UNIQUE (user_id, recipe_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_recipe_stock_user_id ON recipe_stock (user_id)",
    """
    CREATE TABLE IF NOT EXISTS recipe_stock_movements (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
        type VARCHAR(20) NOT NULL,
        quantity FLOAT NOT NULL,
        reason VARCHAR(30) NOT NULL,
        notes TEXT,
        created_at TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_recipe_stock_movements_user_id ON recipe_stock_movements (user_id)",
    # depende da tabela suppliers criada acima nesta mesma lista
    "ALTER TABLE purchases ADD COLUMN supplier_id INTEGER REFERENCES suppliers(id) ON DELETE SET NULL",
    "CREATE INDEX IF NOT EXISTS ix_purchases_supplier_id ON purchases (supplier_id)",
    # mesma nota do mesmo fornecedor não pode ser lançada duas vezes
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_purchase_document ON purchases (user_id, COALESCE(supplier_id, 0), document) WHERE document IS NOT NULL",
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Each statement below runs in its own transaction: in Postgres, one
    # failed statement (e.g. "column already exists") aborts the whole
    # transaction, silently skipping every statement that follows it if
    # they all shared a single connection/transaction.
    for stmt in _NEW_COLUMNS:
        try:
            async with engine.begin() as conn:
                await conn.execute(text(stmt))
        except Exception:
            pass  # column already exists

    for stmt in _NEW_TABLES:
        try:
            async with engine.begin() as conn:
                await conn.execute(text(stmt))
        except Exception:
            pass  # table/index already exists

    # Normalize reduction_stages: re-encode rows stored as raw TEXT string
    # before the column was treated as JSON at the ORM level.
    try:
        async with engine.begin() as conn:
            rows = (await conn.execute(
                text("SELECT id, reduction_stages FROM ingredients WHERE reduction_stages IS NOT NULL")
            )).fetchall()
        for row_id, val in rows:
            if isinstance(val, str):
                try:
                    parsed = json.loads(val)
                    async with engine.begin() as conn:
                        await conn.execute(
                            text("UPDATE ingredients SET reduction_stages = :v WHERE id = :id"),
                            {"v": json.dumps(parsed), "id": row_id},
                        )
                except Exception:
                    pass
    except Exception:
        pass

    # Perfis de acesso (Master / Operação): colunas, RLS e papel restrito do banco.
    await apply_rbac_migrations(engine)
    yield


app = FastAPI(title="Gestão de Restaurante", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router, prefix="/api/auth", tags=["Auth"])
app.include_router(ingredients.router, prefix="/api/ingredientes", tags=["Ingredientes"])
app.include_router(recipes.router, prefix="/api/receitas", tags=["Receitas"])
app.include_router(purchases_router.router, prefix="/api/compras", tags=["Compras"])
app.include_router(stock_router.router, prefix="/api/estoque", tags=["Estoque"])
app.include_router(channels_router.router, prefix="/api/canais", tags=["Canais de Venda"])
app.include_router(categories_router.router, prefix="/api/categorias", tags=["Categorias"])
app.include_router(suppliers_router.router, prefix="/api/fornecedores", tags=["Fornecedores"])
app.include_router(users_router.router, prefix="/api/usuarios", tags=["Usuários"])
app.include_router(api_keys_router.router, prefix="/api/chaves", tags=["Chaves de acesso"])
app.include_router(assistant_router.router, prefix="/api/assistente", tags=["Assistente de compras"])
app.include_router(notes_router.assistant, prefix="/api/assistente/notas", tags=["Assistente de compras"])
app.include_router(notes_router.master, prefix="/api/notas", tags=["Notas a aprovar"])
app.include_router(mcp_router.router, prefix="/api/mcp", tags=["Conector MCP"])
app.include_router(mcp_costs_router.router, prefix="/api/mcp/custos", tags=["Conector MCP de custos"])


@app.get("/api/saude")
def health():
    # Sem tocar no banco: é o que a hospedagem usa para saber se o app subiu.
    return {"status": "ok"}


@app.get("/api/saude/banco")
async def health_db():
    # Consulta o banco: usado pelo aviso automático que mantém app e banco acordados.
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Banco de dados indisponível")
    return {"status": "ok", "banco": "ok"}


@app.get("/")
def root():
    return {"message": "API - Sistema de Gestão de Restaurante v2.0"}
