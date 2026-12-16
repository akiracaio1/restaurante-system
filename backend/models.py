import json
from datetime import datetime

from sqlalchemy import Column, Integer, String, Float, ForeignKey, Text, UniqueConstraint, CheckConstraint, JSON, Date, DateTime, Boolean, LargeBinary, text
from sqlalchemy.orm import deferred, relationship
from database import Base

ROLE_MASTER = "master"
ROLE_OPERACAO = "operacao"
ROLES = (ROLE_MASTER, ROLE_OPERACAO)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('master', 'operacao')", name="ck_users_role"),)

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)

    # Perfil de acesso. Nunca vem do cliente nem do token: é lido do banco a cada requisição.
    role = Column(String(20), nullable=False, default=ROLE_MASTER, server_default=ROLE_MASTER)
    # Conta-base dona dos dados (id do usuário que criou o restaurante). Usuários
    # Master e Operação do mesmo restaurante compartilham o mesmo account_id.
    account_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))

    ingredients = relationship("Ingredient", back_populates="owner", cascade="all, delete-orphan")
    recipes = relationship("Recipe", back_populates="owner", cascade="all, delete-orphan")
    purchases = relationship("Purchase", back_populates="owner", cascade="all, delete-orphan")


class Ingredient(Base):
    __tablename__ = "ingredients"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_ingredient_user_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    unit = Column(String(20), nullable=False)
    unit_cost = Column(Float, nullable=False)
    min_stock = Column(Float, nullable=False, default=0.0)

    purchase_unit = Column(String(50), nullable=True)
    purchase_quantity = Column(Float, nullable=True)
    purchase_cost = Column(Float, nullable=True)
    yield_percentage = Column(Float, nullable=False, default=100.0)
    reduction_stages = Column(JSON, nullable=True)
    # como é pesado na ficha técnica (cozido, limpo...); só orienta quem lê, não entra no cálculo
    prep_state = Column(String(20), nullable=True)

    processing_cost_per_unit = Column(Float, nullable=True)
    processing_cost_per_batch = Column(Float, nullable=True)
    processing_batch_size = Column(Float, nullable=True)

    owner = relationship("User", back_populates="ingredients")
    recipe_ingredients = relationship("RecipeIngredient", back_populates="ingredient")

    @property
    def yield_total(self) -> float:
        stages = self.reduction_stages
        if isinstance(stages, str):
            stages = json.loads(stages)
        if stages:
            result = 1.0
            for stage in stages:
                if isinstance(stage, str):
                    stage = json.loads(stage)
                result *= stage.get("yield_percentage", 100) / 100.0
            return result * 100.0
        yt = self.yield_percentage
        return yt if yt is not None else 100.0

    @property
    def real_unit_cost(self) -> float:
        yt = self.yield_total
        extra = 0.0
        if self.processing_cost_per_unit is not None:
            extra = self.processing_cost_per_unit
        elif (
            self.processing_cost_per_batch is not None
            and self.processing_batch_size is not None
            and self.processing_batch_size > 0
        ):
            extra = self.processing_cost_per_batch / self.processing_batch_size
        if yt > 0:
            return (self.unit_cost + extra) / (yt / 100.0)
        return self.unit_cost + extra


class Recipe(Base):
    __tablename__ = "recipes"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_recipe_user_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(100), nullable=False)
    sale_price = Column(Float, nullable=False)
    yield_portions = Column(Integer, nullable=False, default=1)
    stock_unit = Column(String(30), nullable=False, default="porção")
    min_stock = Column(Float, nullable=False, default=0.0, server_default="0")

    is_proportional = Column(Boolean, nullable=False, default=False)
    proportion_base_ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=True)

    owner = relationship("User", back_populates="recipes")
    proportion_base_ingredient = relationship("Ingredient", foreign_keys=[proportion_base_ingredient_id])
    recipe_ingredients = relationship(
        "RecipeIngredient", back_populates="recipe", cascade="all, delete-orphan"
    )
    sub_recipes = relationship(
        "RecipeSubRecipe",
        foreign_keys="[RecipeSubRecipe.parent_recipe_id]",
        back_populates="parent_recipe",
        cascade="all, delete-orphan",
    )
    channel_prices = relationship(
        "RecipeChannelPrice", back_populates="recipe", cascade="all, delete-orphan"
    )


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredients"

    id = Column(Integer, primary_key=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    quantity = Column(Float, nullable=False)

    recipe = relationship("Recipe", back_populates="recipe_ingredients")
    ingredient = relationship("Ingredient", back_populates="recipe_ingredients")


class RecipeSubRecipe(Base):
    __tablename__ = "recipe_sub_recipes"

    id = Column(Integer, primary_key=True, index=True)
    parent_recipe_id = Column(Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True)
    sub_recipe_id = Column(Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False)
    portions = Column(Float, nullable=False)

    parent_recipe = relationship("Recipe", foreign_keys="[RecipeSubRecipe.parent_recipe_id]", back_populates="sub_recipes")
    sub_recipe = relationship("Recipe", foreign_keys="[RecipeSubRecipe.sub_recipe_id]")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_category_user_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)

    owner = relationship("User")


class SalesChannel(Base):
    __tablename__ = "sales_channels"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_channel_user_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    fee_percent = Column(Float, nullable=True)
    fixed_cost = Column(Float, nullable=True)

    owner = relationship("User")


class RecipeChannelPrice(Base):
    __tablename__ = "recipe_channel_prices"
    __table_args__ = (UniqueConstraint("recipe_id", "channel_id", name="uq_recipe_channel"),)

    id = Column(Integer, primary_key=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True)
    channel_id = Column(Integer, ForeignKey("sales_channels.id", ondelete="CASCADE"), nullable=False, index=True)
    sale_price = Column(Float, nullable=False)

    recipe = relationship("Recipe", back_populates="channel_prices")
    channel = relationship("SalesChannel")
    extra_ingredients = relationship(
        "RecipeChannelIngredient", back_populates="channel_price", cascade="all, delete-orphan"
    )


class RecipeChannelIngredient(Base):
    __tablename__ = "recipe_channel_ingredients"

    id = Column(Integer, primary_key=True, index=True)
    recipe_channel_price_id = Column(Integer, ForeignKey("recipe_channel_prices.id", ondelete="CASCADE"), nullable=False)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    quantity = Column(Float, nullable=False)

    channel_price = relationship("RecipeChannelPrice", back_populates="extra_ingredients")
    ingredient = relationship("Ingredient")


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_supplier_user_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    cnpj = Column(String(30), nullable=True)
    phone = Column(String(30), nullable=True)
    email = Column(String(200), nullable=True)
    contact_name = Column(String(200), nullable=True)
    address = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    owner = relationship("User")


class Purchase(Base):
    __tablename__ = "purchases"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    supplier = Column(String(200), nullable=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True)
    location = Column(String(200), nullable=True)
    notes = Column(Text, nullable=True)
    tax = Column(Float, nullable=False, default=0.0)
    freight = Column(Float, nullable=False, default=0.0)
    # Número da nota/pedido. Com fornecedor, evita lançar a mesma nota duas vezes.
    document = Column(String(60), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="purchases")
    items = relationship("PurchaseItem", back_populates="purchase", cascade="all, delete-orphan")
    supplier_entity = relationship("Supplier")


class PurchaseItem(Base):
    __tablename__ = "purchase_items"

    id = Column(Integer, primary_key=True, index=True)
    purchase_id = Column(Integer, ForeignKey("purchases.id", ondelete="CASCADE"), nullable=False)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    quantity = Column(Float, nullable=False)
    unit = Column(String(20), nullable=False)
    total_price = Column(Float, nullable=False)
    allocated_extra = Column(Float, nullable=False, default=0.0)
    unit_cost = Column(Float, nullable=False)
    previous_unit_cost = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)

    purchase = relationship("Purchase", back_populates="items")
    ingredient = relationship("Ingredient")
    stock_movements = relationship("StockMovement", back_populates="purchase_item")


class Stock(Base):
    __tablename__ = "stock"
    __table_args__ = (UniqueConstraint("user_id", "ingredient_id", name="uq_stock_user_ingredient"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    quantity = Column(Float, nullable=False, default=0.0)
    updated_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User")
    ingredient = relationship("Ingredient")


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    type = Column(String(20), nullable=False)
    quantity = Column(Float, nullable=False)
    reason = Column(String(30), nullable=False)
    purchase_item_id = Column(Integer, ForeignKey("purchase_items.id"), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User")
    ingredient = relationship("Ingredient")
    purchase_item = relationship("PurchaseItem", back_populates="stock_movements")


class RecipeStock(Base):
    __tablename__ = "recipe_stock"
    __table_args__ = (UniqueConstraint("user_id", "recipe_id", name="uq_recipe_stock_user_recipe"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False)
    quantity = Column(Float, nullable=False, default=0.0)
    updated_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User")
    recipe = relationship("Recipe")


class RecipeStockMovement(Base):
    __tablename__ = "recipe_stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False)
    type = Column(String(20), nullable=False)
    quantity = Column(Float, nullable=False)
    reason = Column(String(30), nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User")
    recipe = relationship("Recipe")


class InventoryCount(Base):
    """Contagem física de um dia. A contagem é feita antes das entregas daquele dia."""
    __tablename__ = "inventory_counts"
    __table_args__ = (UniqueConstraint("user_id", "count_date", name="uq_inventory_count_day"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    count_date = Column(Date, nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class InventoryCountItem(Base):
    """Quantidade contada (ingrediente ou receita), inclusive quando bateu com o sistema."""
    __tablename__ = "inventory_count_items"
    __table_args__ = (
        UniqueConstraint("count_id", "ingredient_id", name="uq_count_ingredient"),
        UniqueConstraint("count_id", "recipe_id", name="uq_count_recipe"),
    )

    id = Column(Integer, primary_key=True, index=True)
    count_id = Column(Integer, ForeignKey("inventory_counts.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=True, index=True)
    quantity = Column(Float, nullable=False)


class ApiKey(Base):
    """Chave de acesso restrita do assistente (lançamento de compras). Só o hash é guardado."""
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)  # conta (restaurante)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(100), nullable=False)
    key_prefix = Column(String(16), nullable=False)
    key_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    # 'total' lança direto; 'propostas' só envia notas e propõe, quem lança é o Master
    scope = Column(String(20), nullable=False, default="total", server_default="total")


class PurchaseAlias(Base):
    """Memória dos vínculos: como um item aparece na nota de um fornecedor -> ingrediente do sistema."""
    __tablename__ = "purchase_aliases"
    __table_args__ = (UniqueConstraint("user_id", "supplier_id", "note_text", name="uq_purchase_alias"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False)
    note_text = Column(String(300), nullable=False)          # texto normalizado (maiúsculas, espaços únicos)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=False)
    factor = Column(Float, nullable=False, default=1.0)       # quantidade na unidade do ingrediente por 1 unidade da nota
    note_unit = Column(String(20), nullable=True)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)

    ingredient = relationship("Ingredient")


class PurchaseNote(Base):
    """Foto de nota recebida e a proposta de compra montada a partir dela. Nada entra no estoque sem aprovação.

    status: nova -> proposta -> aprovada | recusada; ou sem_compra (não era nota de compra).
    """
    __tablename__ = "purchase_notes"
    __table_args__ = (UniqueConstraint("user_id", "source_id", name="uq_purchase_note_source"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id = Column(String(200), nullable=False)          # identificador da mensagem: reenvio não duplica
    status = Column(String(20), nullable=False, default="nova", index=True)
    received_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    sender = Column(String(120), nullable=True)
    caption = Column(Text, nullable=True)
    content_type = Column(String(40), nullable=False)
    content = deferred(Column(LargeBinary, nullable=False))  # a foto só é lida quando pedida
    proposal = Column(JSON, nullable=True)
    reason = Column(Text, nullable=True)                     # por que não é compra ou foi recusada
    purchase_id = Column(Integer, ForeignKey("purchases.id", ondelete="SET NULL"), nullable=True)
    decided_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime, nullable=True)
