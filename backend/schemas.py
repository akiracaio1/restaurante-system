from pydantic import BaseModel, EmailStr, Field
from typing import List, Literal, Optional
from datetime import date, datetime


# ── Auth ──────────────────────────────────────────────────────────────────────

class UserCreate(BaseModel):
    email: EmailStr
    password: str


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: Optional[str] = None


class MeResponse(BaseModel):
    id: int
    email: str
    role: str


# ── Usuários (administração, somente Master) ─────────────────────────────────

class UserAdminCreate(BaseModel):
    email: EmailStr
    password: str
    role: str


class UserAdminUpdate(BaseModel):
    role: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = None


class UserAdminResponse(BaseModel):
    id: int
    email: str
    role: str
    is_active: bool
    model_config = {"from_attributes": True}


# ── Ingredients ───────────────────────────────────────────────────────────────

class ReductionStage(BaseModel):
    name: str
    yield_percentage: float


PrepState = Literal["cru", "cozido", "grelhado", "assado", "frito", "hidratado", "limpo", "descascado"]


class IngredientBase(BaseModel):
    name: str
    unit: str
    unit_cost: float
    min_stock: float = 0.0
    purchase_unit: Optional[str] = None
    purchase_quantity: Optional[float] = None
    purchase_cost: Optional[float] = None
    yield_percentage: float = 100.0
    reduction_stages: Optional[List[ReductionStage]] = None
    prep_state: Optional[PrepState] = None
    processing_cost_per_unit: Optional[float] = None
    processing_cost_per_batch: Optional[float] = None
    processing_batch_size: Optional[float] = None


class IngredientCreate(IngredientBase):
    pass


class IngredientUpdate(IngredientBase):
    pass


class IngredientResponse(IngredientBase):
    id: int
    real_unit_cost: float = 0.0
    model_config = {"from_attributes": True}


class IngredientUsageRecipe(BaseModel):
    recipe_id: int
    recipe_name: str
    category: str
    quantity: float
    is_sub_recipe: bool = False


class IngredientUsageExtra(BaseModel):
    recipe_id: int
    recipe_name: str
    channel_name: str
    quantity: float


class IngredientUsageResponse(BaseModel):
    ingredient_id: int
    ingredient_name: str
    unit: str
    recipes: List[IngredientUsageRecipe] = []
    channel_extras: List[IngredientUsageExtra] = []


# ── Recipes ───────────────────────────────────────────────────────────────────

class RecipeIngredientInput(BaseModel):
    ingredient_id: int
    quantity: float


class RecipeIngredientResponse(BaseModel):
    id: int
    ingredient_id: int
    ingredient_name: str
    ingredient_unit: str
    ingredient_unit_cost: float
    quantity: float
    subtotal: float
    prep_state: Optional[str] = None
    yield_percentage: float = 100.0
    model_config = {"from_attributes": True}


class SubRecipeInput(BaseModel):
    sub_recipe_id: int
    portions: float


class SubRecipeResponse(BaseModel):
    id: int
    sub_recipe_id: int
    sub_recipe_name: str
    portions: float
    cost_per_portion: float
    subtotal: float
    model_config = {"from_attributes": True}


class RecipeBase(BaseModel):
    name: str
    description: Optional[str] = None
    category: str
    sale_price: float
    yield_portions: int = 1
    stock_unit: str = "porção"
    min_stock: float = Field(default=0.0, ge=0)
    is_proportional: bool = False
    proportion_base_ingredient_id: Optional[int] = None


class RecipeCreate(RecipeBase):
    ingredients: List[RecipeIngredientInput] = []


class RecipeUpdate(RecipeBase):
    ingredients: List[RecipeIngredientInput] = []


class CategoryBase(BaseModel):
    name: str


class CategoryCreate(CategoryBase):
    pass


class CategoryUpdate(CategoryBase):
    pass


class CategoryResponse(CategoryBase):
    id: int
    model_config = {"from_attributes": True}


class SalesChannelBase(BaseModel):
    name: str
    fee_percent: Optional[float] = None
    fixed_cost: Optional[float] = None


class SalesChannelCreate(SalesChannelBase):
    pass


class SalesChannelUpdate(SalesChannelBase):
    pass


class SalesChannelResponse(SalesChannelBase):
    id: int
    model_config = {"from_attributes": True}


class ChannelExtraIngredientInput(BaseModel):
    ingredient_id: int
    quantity: float


class ChannelExtraIngredientResponse(BaseModel):
    id: int
    ingredient_id: int
    ingredient_name: str
    ingredient_unit: str
    quantity: float
    subtotal: float
    model_config = {"from_attributes": True}


class RecipeChannelPriceInput(BaseModel):
    sale_price: float
    extra_ingredients: List[ChannelExtraIngredientInput] = []


class RecipeChannelPriceResponse(BaseModel):
    id: int
    channel_id: int
    channel_name: str
    fee_percent: Optional[float] = None
    fixed_cost: Optional[float] = None
    sale_price: float
    extra_ingredients: List[ChannelExtraIngredientResponse] = []
    extra_cost: float = 0.0
    total_cost: float = 0.0
    cmv_percent: float = 0.0
    model_config = {"from_attributes": True}


class RecipeResponse(RecipeBase):
    id: int
    ingredients: List[RecipeIngredientResponse] = []
    sub_recipes: List[SubRecipeResponse] = []
    channel_prices: List[RecipeChannelPriceResponse] = []
    total_cost: float = 0.0
    cmv_percent: float = 0.0
    proportion_base_ingredient_name: Optional[str] = None
    model_config = {"from_attributes": True}


class RecipeStockUnitInput(BaseModel):
    stock_unit: str


class RecipeMinStockInput(BaseModel):
    min_stock: float = Field(ge=0)


# ── Calculadora de proporção ─────────────────────────────────────────────────

class ProportionCalculateInput(BaseModel):
    base_quantity: float


class ProportionIngredientResult(BaseModel):
    ingredient_id: int
    ingredient_name: str
    unit: str
    base_quantity: float
    calculated_quantity: float
    prep_state: Optional[str] = None
    yield_percentage: float = 100.0
    model_config = {"from_attributes": True}


class ProportionCalculateResponse(BaseModel):
    recipe_id: int
    recipe_name: str
    base_ingredient_id: int
    base_ingredient_name: str
    base_ingredient_unit: str
    scale_factor: float
    base_yield: float
    calculated_yield: float
    yield_unit: str
    ingredients: List[ProportionIngredientResult] = []


# ── Visão do perfil Operação ──────────────────────────────────────────────────
# Estes modelos NÃO herdam de nenhum schema financeiro e não declaram nenhum
# campo de custo, preço, margem ou compra: o que não existe aqui não é enviado.

class IngredientOperacaoResponse(BaseModel):
    id: int
    name: str
    unit: str
    yield_percentage: float = 100.0
    reduction_stages: List[ReductionStage] = []
    prep_state: Optional[str] = None


class RecipeIngredientOperacaoResponse(BaseModel):
    ingredient_id: int
    ingredient_name: str
    ingredient_unit: str
    quantity: float
    prep_state: Optional[str] = None
    yield_percentage: float = 100.0


class SubRecipeOperacaoResponse(BaseModel):
    id: int
    sub_recipe_id: int
    sub_recipe_name: str
    portions: float


class RecipeOperacaoResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    category: str
    yield_portions: int = 1
    stock_unit: str = "porção"
    is_proportional: bool = False
    proportion_base_ingredient_id: Optional[int] = None
    proportion_base_ingredient_name: Optional[str] = None
    ingredients: List[RecipeIngredientOperacaoResponse] = []
    sub_recipes: List[SubRecipeOperacaoResponse] = []


# ── Suppliers ─────────────────────────────────────────────────────────────────

class SupplierBase(BaseModel):
    name: str
    cnpj: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    contact_name: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None


class SupplierCreate(SupplierBase):
    pass


class SupplierUpdate(SupplierBase):
    pass


class SupplierResponse(SupplierBase):
    id: int
    model_config = {"from_attributes": True}


class SupplierWithStatsResponse(SupplierResponse):
    purchase_count: int = 0
    total_spent: float = 0.0


# ── Purchases ─────────────────────────────────────────────────────────────────

class PurchaseItemInput(BaseModel):
    ingredient_id: int
    quantity: float
    unit: str
    total_price: float
    notes: Optional[str] = None


class PurchaseCreate(BaseModel):
    date: date
    supplier: Optional[str] = None
    supplier_id: Optional[int] = None
    location: Optional[str] = None
    notes: Optional[str] = None
    document: Optional[str] = Field(default=None, max_length=60)
    tax: float = 0.0
    freight: float = 0.0
    items: List[PurchaseItemInput] = []


class PurchaseItemResponse(BaseModel):
    id: int
    ingredient_id: int
    ingredient_name: str
    quantity: float
    unit: str
    total_price: float
    allocated_extra: float = 0.0
    unit_cost: float
    previous_unit_cost: Optional[float] = None
    notes: Optional[str] = None
    model_config = {"from_attributes": True}


class PurchaseItemHistoryResponse(BaseModel):
    id: int
    purchase_id: int
    ingredient_id: int
    ingredient_name: str
    quantity: float
    unit: str
    total_price: float
    allocated_extra: float = 0.0
    unit_cost: float
    previous_unit_cost: Optional[float] = None
    notes: Optional[str] = None
    purchase_date: date
    supplier: Optional[str] = None
    supplier_id: Optional[int] = None
    location: Optional[str] = None
    model_config = {"from_attributes": True}


class PurchaseResponse(BaseModel):
    id: int
    date: date
    supplier: Optional[str] = None
    supplier_id: Optional[int] = None
    location: Optional[str] = None
    notes: Optional[str] = None
    document: Optional[str] = None
    created_at: datetime
    tax: float = 0.0
    freight: float = 0.0
    items: List[PurchaseItemResponse] = []
    subtotal: float = 0.0
    total: float = 0.0
    model_config = {"from_attributes": True}


# ── Stock ─────────────────────────────────────────────────────────────────────

class StockResponse(BaseModel):
    id: Optional[int] = None
    ingredient_id: int
    ingredient_name: str
    unit: str
    quantity: float
    min_stock: float
    updated_at: Optional[datetime] = None
    model_config = {"from_attributes": True}


class StockAdjustInput(BaseModel):
    quantity: float
    notes: Optional[str] = None


class InventoryItemInput(BaseModel):
    type: Literal["ingrediente", "receita"]
    id: int
    quantity: float = Field(ge=0)


class InventoryInput(BaseModel):
    items: List[InventoryItemInput] = Field(min_length=1, max_length=2000)
    notes: Optional[str] = None
    count_date: Optional[date] = None  # vazio = hoje (Manaus)


class InventoryChange(BaseModel):
    type: str
    id: int
    name: str
    unit: str
    before: float
    after: float                   # quantidade contada
    purchased_after: float = 0.0   # comprado na data da contagem ou depois (soma ao contado)


class InventoryResponse(BaseModel):
    updated: int
    unchanged: int
    count_date: date
    changes: List[InventoryChange] = []


class StockValueItem(BaseModel):
    type: str
    id: int
    name: str
    unit: str
    quantity: float
    value: float
    unit_value: float
    oldest_date: Optional[date] = None   # compra mais antiga que ainda está no estoque
    estimated_quantity: float = 0.0      # parte sem compra registrada que a cubra
    last_count_date: Optional[date] = None


class StockValueResponse(BaseModel):
    total: float
    ingredients_total: float
    recipes_total: float
    last_count_date: Optional[date] = None
    never_counted: int
    items: List[StockValueItem] = []


class StockMovementResponse(BaseModel):
    id: int
    type: str
    quantity: float
    reason: str
    notes: Optional[str] = None
    created_at: datetime
    ingredient_name: str
    model_config = {"from_attributes": True}


class RecipeStockResponse(BaseModel):
    id: Optional[int] = None
    recipe_id: int
    recipe_name: str
    unit: str
    quantity: float
    min_stock: float = 0.0
    updated_at: Optional[datetime] = None
    model_config = {"from_attributes": True}


class RecipeStockMovementResponse(BaseModel):
    id: int
    type: str
    quantity: float
    reason: str
    notes: Optional[str] = None
    created_at: datetime
    recipe_name: str
    model_config = {"from_attributes": True}


# ── Chaves de acesso do assistente ────────────────────────────────────────────

class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scope: Literal["total", "propostas", "custos"] = "total"


class ApiKeyResponse(BaseModel):
    id: int
    name: str
    key_prefix: str
    created_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    active: bool = True
    scope: str = "total"


class ApiKeyCreated(ApiKeyResponse):
    key: str  # mostrada uma única vez


# ── Assistente de lançamento de compras (acessado só com a chave) ────────────

class AssistantIngredient(BaseModel):
    id: int
    name: str
    unit: str
    unit_cost: float
    yield_percentage: float = 100.0


class AssistantIngredientInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    unit: Literal["kg", "g", "L", "ml", "unidade", "pacote"]
    unit_cost: float = Field(default=0.0, ge=0)
    min_stock: float = Field(default=0.0, ge=0)


class AssistantIngredientResult(AssistantIngredient):
    created: bool = False


class AssistantSupplierInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    cnpj: Optional[str] = None


class AssistantSupplier(BaseModel):
    id: int
    name: str
    cnpj: Optional[str] = None
    created: bool = False


class AssistantPurchaseSummary(BaseModel):
    id: int
    date: date
    supplier: Optional[str] = None
    document: Optional[str] = None
    total: float = 0.0


class AliasInput(BaseModel):
    supplier_id: int
    note_text: str = Field(min_length=1, max_length=300)
    ingredient_id: int
    factor: float = Field(gt=0)
    note_unit: Optional[str] = Field(default=None, max_length=20)
    comment: Optional[str] = None


class AliasResponse(BaseModel):
    id: int
    supplier_id: int
    note_text: str
    ingredient_id: int
    ingredient_name: str
    ingredient_unit: str
    factor: float
    note_unit: Optional[str] = None
    comment: Optional[str] = None


# ── Notas recebidas e propostas de compra ────────────────────────────────────

Unit = Literal["kg", "g", "L", "ml", "unidade", "pacote"]


class NoteInput(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    content_type: Literal["image/jpeg", "image/png", "image/webp", "application/pdf"]
    content_base64: str = Field(min_length=1, max_length=4_200_000)
    received_at: Optional[datetime] = None
    sender: Optional[str] = Field(default=None, max_length=120)
    caption: Optional[str] = Field(default=None, max_length=2000)


class ProposalItem(BaseModel):
    note_text: str = Field(min_length=1, max_length=300)   # como o item está escrito na nota
    ingredient_id: Optional[int] = None
    new_name: Optional[str] = Field(default=None, max_length=200)  # ingrediente que ainda não existe
    quantity: float = Field(gt=0)                          # já convertida para `unit`
    unit: Unit
    total_price: float = Field(ge=0)
    note_quantity: Optional[float] = Field(default=None, gt=0)    # quantidade como veio na nota
    note_unit: Optional[str] = Field(default=None, max_length=20)
    comment: Optional[str] = Field(default=None, max_length=500)


class Proposal(BaseModel):
    date: date
    supplier_name: str = Field(min_length=1, max_length=200)
    supplier_cnpj: Optional[str] = Field(default=None, max_length=30)
    document: Optional[str] = Field(default=None, max_length=60)
    freight: float = Field(default=0.0, ge=0)
    tax: float = Field(default=0.0, ge=0)
    note_total: Optional[float] = Field(default=None, ge=0)       # total impresso, para conferência
    items: List[ProposalItem] = Field(min_length=1, max_length=100)
    left_out: Optional[str] = Field(default=None, max_length=1000)  # itens da nota que não entram no estoque
    doubts: Optional[str] = Field(default=None, max_length=2000)


class ReasonInput(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


class PreviewItem(BaseModel):
    key: int                                  # só para a tela casar a resposta com a linha
    ingredient_id: Optional[int] = None
    new_name: Optional[str] = Field(default=None, max_length=200)
    quantity: float = Field(gt=0)
    unit: Unit
    total_price: float = Field(ge=0)


class PreviewInput(BaseModel):
    date: date
    freight: float = Field(default=0.0, ge=0)
    tax: float = Field(default=0.0, ge=0)
    items: List[PreviewItem] = Field(max_length=200)


class PreviewLine(BaseModel):
    key: int
    unit: str                                 # unidade do ingrediente (a dos custos)
    previous_unit_cost: Optional[float] = None
    new_unit_cost: Optional[float] = None
    change_percent: Optional[float] = None
    newer_purchase_date: Optional[date] = None  # preenchida: o custo atual não vai mudar
    problem: Optional[str] = None


class PreviewRecipe(BaseModel):
    id: int
    name: str
    cost_before: float
    cost_after: float
    cmv_before: Optional[float] = None
    cmv_after: Optional[float] = None


class PreviewResponse(BaseModel):
    items: List[PreviewLine]
    recipes: List[PreviewRecipe]


class NoteResponse(BaseModel):
    id: int
    source_id: str
    status: str
    received_at: datetime
    sender: Optional[str] = None
    caption: Optional[str] = None
    content_type: str
    proposal: Optional[Proposal] = None
    reason: Optional[str] = None
    purchase_id: Optional[int] = None
    already_posted: bool = False   # já existe compra com este número de nota neste fornecedor
