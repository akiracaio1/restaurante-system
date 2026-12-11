"""Conector MCP (HTTP, sem sessão) para o agente que lê as fotos das notas.

Autentica pela chave de acesso (cabeçalho X-API-Key). Não existe ferramenta que lance compra,
cadastre ou apague: o agente só vê as notas, consulta o cadastro e grava a proposta.
"""
import base64
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from routers import assistant, notes
from routers.assistant import AssistantContext, get_assistant_context
import schemas

router = APIRouter()

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")


def _inline(schema: dict) -> dict:
    """Troca os $ref pelo próprio conteúdo: nem todo cliente MCP resolve referências."""
    defs = schema.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def _object(properties: dict, required: list) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


_NOTE_ID = {"nota_id": {"type": "integer", "description": "Número da nota em listar_notas"}}

TOOLS = [
    {
        "name": "listar_notas",
        "description": "Fotos de notas do restaurante. Sem argumento devolve só as que ainda não foram lidas "
                       "(situacao 'nova'). Use 'proposta' para rever as que esperam aprovação.",
        "inputSchema": _object({"situacao": {"type": "string", "enum": ["nova", "proposta"]}}, []),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "ver_nota",
        "description": "Abre a foto de uma nota para leitura.",
        "inputSchema": _object(_NOTE_ID, ["nota_id"]),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "contexto_de_compras",
        "description": "Cadastro para montar propostas: ingredientes (id, unidade de estoque, custo atual), "
                       "fornecedores, vínculos já aprendidos (texto da nota -> ingrediente e fator de conversão) "
                       "e compras recentes (para não repetir nota já lançada). Chame uma vez por rodada.",
        "inputSchema": _object({}, []),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "salvar_proposta",
        "description": "Grava a proposta de compra de uma nota. Nada é lançado: o dono confere e aprova na tela. "
                       "Em cada item: note_text é o texto impresso; ingredient_id OU new_name; quantity e unit já "
                       "convertidos para a unidade de estoque; total_price em reais; note_quantity e note_unit "
                       "como impressos. Frete e imposto vão em freight e tax; note_total é o total impresso; "
                       "left_out lista o que não entra no estoque; doubts é o que precisa de resposta humana.",
        "inputSchema": _object(
            {**_NOTE_ID, "proposta": _inline(schemas.Proposal.model_json_schema())}, ["nota_id", "proposta"]
        ),
    },
    {
        "name": "marcar_sem_compra",
        "description": "Tira da fila uma foto que não é compra de mercadoria: conversa, comprovante de pagamento, "
                       "conta de consumo, foto repetida ou nota já lançada. O dono pode reabrir.",
        "inputSchema": _object(
            {**_NOTE_ID, "motivo": {"type": "string", "minLength": 1, "maxLength": 500}}, ["nota_id", "motivo"]
        ),
    },
]


def _text(data: Any) -> dict:
    body = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, default=str)
    return {"type": "text", "text": body}


def _brief(n: schemas.NoteResponse) -> dict:
    return {
        "nota_id": n.id, "situacao": n.status, "recebida_em_utc": n.received_at.isoformat(),
        "legenda": n.caption, "tipo": n.content_type, "ja_lancada": n.already_posted,
    }


async def _run(name: str, args: dict, ctx: AssistantContext) -> list:
    if name == "listar_notas":
        wanted = args.get("situacao") or "nova"
        if wanted not in ("nova", "proposta"):
            raise HTTPException(422, "situacao deve ser 'nova' ou 'proposta'")
        found = await notes._list(ctx.db, ctx.account_id, wanted, 50)
        rows = [_brief(n) for n in reversed(found)]  # mais antigas primeiro
        return [_text({"total": len(rows), "notas": rows})]

    if name == "ver_nota":
        file = await notes._file(ctx.db, ctx.account_id, int(args["nota_id"]))
        data, mime = base64.b64encode(file.body).decode(), file.media_type
        if mime.startswith("image/"):
            return [{"type": "image", "data": data, "mimeType": mime}]
        return [{"type": "resource", "resource": {
            "uri": f"nota://{int(args['nota_id'])}", "mimeType": mime, "blob": data,
        }}]

    if name == "contexto_de_compras":
        ingredients = await assistant.list_ingredients(ctx)
        suppliers = await assistant.list_suppliers(ctx)
        aliases = await assistant.list_aliases(None, ctx)
        purchases = await assistant.recent_purchases(60, ctx)
        return [_text({
            "ingredientes": [i.model_dump(mode="json") for i in ingredients],
            "fornecedores": [s.model_dump(mode="json", exclude={"created"}) for s in suppliers],
            "vinculos": [a.model_dump(mode="json", exclude={"id", "ingredient_name"}) for a in aliases],
            "compras_recentes": [p.model_dump(mode="json") for p in purchases],
        })]

    if name == "salvar_proposta":
        proposal = schemas.Proposal.model_validate(args["proposta"])
        saved = await notes.save_proposal(int(args["nota_id"]), proposal, ctx)
        return [_text(_brief(saved))]

    if name == "marcar_sem_compra":
        reason = schemas.ReasonInput(reason=args["motivo"])
        saved = await notes.mark_not_a_purchase(int(args["nota_id"]), reason, ctx)
        return [_text(_brief(saved))]

    raise HTTPException(404, f"Ferramenta desconhecida: {name}")


async def _call_tool(params: dict, ctx: AssistantContext) -> dict:
    try:
        return {"content": await _run(params.get("name"), params.get("arguments") or {}, ctx), "isError": False}
    except HTTPException as e:
        message = str(e.detail)
    except ValidationError as e:
        message = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
    except (KeyError, TypeError, ValueError) as e:
        message = f"Argumento faltando ou inválido: {e}"
    await ctx.db.rollback()
    return {"content": [_text(message)], "isError": True}


@router.post("")
async def mcp(request: Request, ctx: AssistantContext = Depends(get_assistant_context)):
    try:
        message = await request.json()
        method = message.get("method")
    except (ValueError, AttributeError):
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON inválido"}}, status_code=400
        )
    if "id" not in message or method is None:  # notificação ou resposta do cliente
        return Response(status_code=202)

    params = message.get("params") or {}
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    if method == "initialize":
        asked = params.get("protocolVersion")
        reply["result"] = {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "restaurantepro-notas", "version": "1.0.0"},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        reply["result"] = await _call_tool(params, ctx)
    else:
        reply["error"] = {"code": -32601, "message": f"Método não suportado: {method}"}
    return JSONResponse(reply)
