import { useState, useEffect, useMemo } from 'react'
import { Link } from 'react-router-dom'
import { estoqueAPI, receitasAPI } from '../api'
import { fmtQty } from '../utils/format'
import { fmtBRL } from './EstoqueValor'

function statusInfo(qty, min) {
  if (min <= 0) return { label: '🟢 OK', cls: 'badge-green' }
  if (qty < min) return { label: '🔴 Crítico', cls: 'badge-red' }
  if (qty < min * 1.5) return { label: '🟡 Baixo', cls: 'badge-warning' }
  return { label: '🟢 OK', cls: 'badge-green' }
}

export default function EstoqueLista() {
  const [view, setView]           = useState('ingredientes')
  const [ingItems, setIngItems]   = useState([])
  const [recItems, setRecItems]   = useState([])
  const [valor, setValor]         = useState(null)
  const [loading, setLoading]     = useState(true)
  const [error, setError]         = useState('')
  const [success, setSuccess]     = useState('')
  const [search, setSearch]       = useState('')
  const [adjust, setAdjust]       = useState(null) // { type: 'ingrediente'|'receita', id, label, unit }
  const [adjQty, setAdjQty]       = useState('')
  const [adjUnit, setAdjUnit]     = useState('')
  const [adjMin, setAdjMin]       = useState('')
  const [adjNotes, setAdjNotes]   = useState('')
  const [adjusting, setAdjusting] = useState(false)

  async function load() {
    try {
      setLoading(true)
      const [{ data: ings }, { data: recs }] = await Promise.all([
        estoqueAPI.listar(),
        estoqueAPI.listarReceitas(),
      ])
      setIngItems(ings)
      setRecItems(recs)
      // o valor é um extra: se falhar, a lista continua funcionando
      estoqueAPI.valor().then(r => setValor(r.data)).catch(() => setValor(null))
    } catch {
      setError('Erro ao carregar estoque.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  function openAdjustIngrediente(item) {
    setAdjust({ type: 'ingrediente', id: item.ingredient_id, label: item.ingredient_name, unit: item.unit })
    setAdjQty(String(item.quantity))
    setAdjNotes('')
    setError('')
  }

  function openAdjustReceita(item) {
    setAdjust({ type: 'receita', id: item.recipe_id, label: item.recipe_name, unit: item.unit, min: item.min_stock ?? 0 })
    setAdjQty(String(item.quantity))
    setAdjUnit(item.unit)
    setAdjMin(String(item.min_stock ?? 0))
    setAdjNotes('')
    setError('')
  }

  async function handleAdjust(e) {
    e.preventDefault()
    const qty = Number(adjQty)
    if (isNaN(qty) || qty < 0) return setError('Quantidade inválida.')
    if (adjust.type === 'receita' && !adjUnit.trim()) return setError('Unidade não pode ser vazia.')
    const minVal = Number(adjMin)
    if (adjust.type === 'receita' && (adjMin === '' || isNaN(minVal) || minVal < 0)) return setError('Estoque mínimo inválido.')
    try {
      setAdjusting(true)
      if (adjust.type === 'ingrediente') {
        await estoqueAPI.ajustar(adjust.id, { quantity: qty, notes: adjNotes || null })
      } else {
        if (adjUnit.trim() !== adjust.unit) {
          await receitasAPI.atualizarUnidadeEstoque(adjust.id, adjUnit.trim())
        }
        if (minVal !== adjust.min) {
          await receitasAPI.atualizarEstoqueMinimo(adjust.id, minVal)
        }
        await estoqueAPI.ajustarReceita(adjust.id, { quantity: qty, notes: adjNotes || null })
      }
      setSuccess('Estoque ajustado com sucesso.')
      setTimeout(() => setSuccess(''), 3500)
      setAdjust(null)
      await load()
    } catch (err) {
      setError(err.response?.data?.detail || 'Erro ao ajustar estoque.')
      setTimeout(() => setError(''), 4000)
    } finally {
      setAdjusting(false)
    }
  }

  const items = view === 'ingredientes' ? ingItems : recItems
  const lowRecipes     = recItems.filter(r => (r.min_stock ?? 0) > 0 && r.quantity < r.min_stock)
  const lowIngredients = ingItems.filter(i => (i.min_stock ?? 0) > 0 && i.quantity < i.min_stock)

  const filtered = useMemo(() =>
    items.filter(i => {
      const name = view === 'ingredientes' ? i.ingredient_name : i.recipe_name
      return !search || name.toLowerCase().includes(search.toLowerCase())
    }),
    [items, search, view]
  )

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">📦 Estoque</h1>
          <p className="page-subtitle">
            {ingItems.length} ingrediente{ingItems.length !== 1 ? 's' : ''} · {recItems.length} receita{recItems.length !== 1 ? 's' : ''}
          </p>
        </div>
        <Link to="/estoque/inventario" className="btn btn-primary">📋 Inventário</Link>
      </div>

      {valor && (
        <Link to="/estoque/valor" className="card" style={{
          display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '.5rem',
          marginBottom: '1rem', padding: '1rem 1.25rem', textDecoration: 'none', color: 'inherit',
        }}>
          <span>
            <span style={{ display: 'block', color: 'var(--muted)', fontSize: '.85rem' }}>💰 Valor do estoque</span>
            <strong style={{ fontSize: '1.6rem' }}>{fmtBRL(valor.total)}</strong>
            {valor.never_counted > 0 && (
              <span style={{ display: 'block', color: '#e74c3c', fontSize: '.85rem' }}>
                Acima do real: {valor.never_counted} item(ns) nunca contados
              </span>
            )}
          </span>
          <span style={{ color: 'var(--orange)', fontWeight: 700 }}>Ver por item →</span>
        </Link>
      )}

      {error   && <div className="alert alert-error">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}

      {!loading && (lowRecipes.length > 0 || lowIngredients.length > 0) && (
        <div className="alert alert-error">
          ⚠️ <strong>Abaixo do estoque mínimo:</strong>{' '}
          {[
            ...lowRecipes.map(r => `${r.recipe_name} (${fmtQty(r.quantity)} de ${fmtQty(r.min_stock)} ${r.unit})`),
            ...lowIngredients.map(i => `${i.ingredient_name} (${fmtQty(i.quantity)} de ${fmtQty(i.min_stock)} ${i.unit})`),
          ].join(' · ')}
        </div>
      )}

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '.5rem', marginBottom: '1rem' }}>
        <button
          type="button"
          className={`btn btn-sm ${view === 'ingredientes' ? 'btn-primary' : 'btn-outline'}`}
          onClick={() => setView('ingredientes')}
        >
          🥬 Ingredientes ({ingItems.length})
        </button>
        <button
          type="button"
          className={`btn btn-sm ${view === 'receitas' ? 'btn-primary' : 'btn-outline'}`}
          onClick={() => setView('receitas')}
        >
          🍳 Receitas ({recItems.length})
        </button>
      </div>

      {adjust && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,.45)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
        }}>
          <div className="form-card" style={{ maxWidth: '420px', width: '100%', margin: '1rem' }}>
            <h2 style={{ marginBottom: '1rem', fontSize: '1.1rem' }}>
              Ajustar Estoque — {adjust.label}
            </h2>
            <form onSubmit={handleAdjust}>
              {adjust.type === 'receita' && (
                <div className="form-group">
                  <label>Unidade de estoque</label>
                  <input
                    type="text"
                    value={adjUnit}
                    onChange={e => setAdjUnit(e.target.value)}
                    placeholder="Ex: porção, unidade, bandeja"
                  />
                </div>
              )}
              {adjust.type === 'receita' && (
                <div className="form-group">
                  <label>Estoque mínimo ({adjUnit || adjust.unit})</label>
                  <input
                    type="number"
                    step="0.001"
                    min="0"
                    value={adjMin}
                    onChange={e => setAdjMin(e.target.value)}
                    placeholder="0 = não avisar"
                  />
                </div>
              )}
              <div className="form-group">
                <label>Nova quantidade ({adjUnit || adjust.unit})</label>
                <input
                  type="number"
                  step="0.001"
                  min="0"
                  value={adjQty}
                  onChange={e => setAdjQty(e.target.value)}
                  autoFocus
                />
              </div>
              <div className="form-group">
                <label>Observação</label>
                <input
                  type="text"
                  value={adjNotes}
                  onChange={e => setAdjNotes(e.target.value)}
                  placeholder="Motivo do ajuste…"
                />
              </div>
              <div className="form-actions">
                <button type="submit" className="btn btn-primary" disabled={adjusting}>
                  {adjusting ? '⏳ Salvando…' : '✓ Salvar'}
                </button>
                <button type="button" className="btn btn-ghost" onClick={() => setAdjust(null)}>
                  Cancelar
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {!loading && items.length > 0 && (
        <div className="toolbar">
          <div className="search-wrapper">
            <span className="search-icon">🔍</span>
            <input
              className="search-input"
              type="search"
              placeholder={view === 'ingredientes' ? 'Buscar ingrediente...' : 'Buscar receita...'}
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
          </div>
          {search && (
            <span style={{ fontSize: '.84rem', color: 'var(--muted)', whiteSpace: 'nowrap' }}>
              {filtered.length} resultado{filtered.length !== 1 ? 's' : ''}
            </span>
          )}
        </div>
      )}

      {loading ? (
        <div className="loading">Carregando estoque…</div>
      ) : items.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <span className="empty-icon">📦</span>
            <p className="empty-text">
              {view === 'ingredientes' ? 'Nenhum ingrediente em estoque' : 'Nenhuma receita cadastrada'}
            </p>
            <p className="empty-sub">
              {view === 'ingredientes'
                ? 'Registre uma compra para inicializar o estoque.'
                : 'Cadastre receitas para poder contar o estoque de produtos prontos.'}
            </p>
          </div>
        </div>
      ) : filtered.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <span className="empty-icon">🔍</span>
            <p className="empty-text">Nenhum resultado</p>
            <p className="empty-sub">Tente outro termo de busca.</p>
          </div>
        </div>
      ) : view === 'ingredientes' ? (
        <div className="card" style={{ padding: 0, overflow: 'auto' }}>
          <table className="ing-table" style={{ margin: 0 }}>
            <thead>
              <tr>
                <th>Ingrediente</th>
                <th>Unidade</th>
                <th>Estoque Atual</th>
                <th>Estoque Mín.</th>
                <th>Status</th>
                <th>Ação</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map(item => {
                const { label, cls } = statusInfo(item.quantity, item.min_stock)
                return (
                  <tr key={item.ingredient_id}>
                    <td style={{ fontWeight: 600 }}>{item.ingredient_name}</td>
                    <td>{item.unit}</td>
                    <td style={{ fontWeight: 700 }}>{fmtQty(item.quantity)}</td>
                    <td style={{ color: 'var(--muted)' }}>{fmtQty(item.min_stock)}</td>
                    <td><span className={`badge ${cls}`}>{label}</span></td>
                    <td>
                      <button className="btn btn-sm btn-outline" onClick={() => openAdjustIngrediente(item)}>
                        Ajustar
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="card" style={{ padding: 0, overflow: 'auto' }}>
          <table className="ing-table" style={{ margin: 0 }}>
            <thead>
              <tr>
                <th>Receita</th>
                <th>Unidade</th>
                <th>Estoque Atual</th>
                <th>Estoque Mín.</th>
                <th>Status</th>
                <th>Ação</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map(item => {
                const { label, cls } = statusInfo(item.quantity, item.min_stock ?? 0)
                return (
                  <tr key={item.recipe_id}>
                    <td style={{ fontWeight: 600 }}>{item.recipe_name}</td>
                    <td>{item.unit}</td>
                    <td style={{ fontWeight: 700 }}>{fmtQty(item.quantity)}</td>
                    <td style={{ color: 'var(--muted)' }}>{fmtQty(item.min_stock ?? 0)}</td>
                    <td><span className={`badge ${cls}`}>{label}</span></td>
                    <td>
                      <button className="btn btn-sm btn-outline" onClick={() => openAdjustReceita(item)}>
                        Ajustar
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
