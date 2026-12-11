import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import { notasAPI, ingredientesAPI } from '../api'
import { fmtMoney as fmt, fmtDate, fmtUnitCost } from '../utils/format'

const UNITS = ['kg', 'g', 'L', 'ml', 'unidade', 'pacote']
const NOVO = 'novo'
const ALERTA = 30 // % de variação (para cima ou para baixo) que pede conferência
const ABAS = [
  { id: 'pendentes', nome: 'A aprovar', status: 'proposta,nova' },
  { id: 'aprovadas', nome: 'Aprovadas', status: 'aprovada' },
  { id: 'descartadas', nome: 'Descartadas', status: 'sem_compra,recusada' },
]

const num = (v) => Number(String(v).replace(',', '.'))
const recebida = (iso) => new Date(`${iso}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
const erroDe = (err, padrao) => {
  const d = err.response?.data?.detail
  return typeof d === 'string' ? d : padrao
}

function Foto({ nota }) {
  const [url, setUrl] = useState('')
  const [falhou, setFalhou] = useState(false)

  useEffect(() => {
    let criada = ''
    let vivo = true
    setUrl(''); setFalhou(false)
    notasAPI.arquivo(nota.id)
      .then(({ data }) => { if (vivo) { criada = URL.createObjectURL(data); setUrl(criada) } })
      .catch(() => vivo && setFalhou(true))
    return () => { vivo = false; if (criada) URL.revokeObjectURL(criada) }
  }, [nota.id])

  if (falhou) return <div className="alert alert-error">Não consegui abrir a foto.</div>
  if (!url) return <div className="loading">Carregando foto…</div>
  if (nota.content_type === 'application/pdf') {
    return <a href={url} target="_blank" rel="noreferrer" className="btn btn-outline">Abrir PDF da nota</a>
  }
  return (
    <a href={url} target="_blank" rel="noreferrer" title="Abrir em tamanho real">
      <img src={url} alt="Foto da nota" style={{ width: '100%', borderRadius: '8px', display: 'block' }} />
    </a>
  )
}

const suspeito = (l) => l?.change_percent != null && Math.abs(l.change_percent) >= ALERTA
const pct = (v) => `${v > 0 ? '+' : ''}${v.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`

// O que a prévia precisa: só linhas já preenchidas o bastante para calcular um preço
function paraPrevia(form) {
  return {
    date: form.date,
    freight: num(form.freight) || 0,
    tax: num(form.tax) || 0,
    items: form.items
      .filter(i => i.escolha && num(i.quantity) > 0 && num(i.total_price) >= 0)
      .map(i => ({
        key: i.chave,
        ingredient_id: i.escolha === NOVO ? null : Number(i.escolha),
        new_name: i.escolha === NOVO ? i.new_name : null,
        quantity: num(i.quantity),
        unit: i.unit,
        total_price: num(i.total_price),
      })),
  }
}

function Preco({ linha }) {
  if (!linha) return null
  if (linha.problem) return <p style={{ margin: '.6rem 0 0', color: '#c0392b', fontSize: '.84rem' }}>{linha.problem}</p>
  const custo = (v) => fmtUnitCost(v, linha.unit, { suffix: true })
  const alerta = suspeito(linha)
  const diferenca = linha.previous_unit_cost != null ? linha.new_unit_cost - linha.previous_unit_cost : null
  return (
    <div style={{
      marginTop: '.6rem', padding: '.5rem .7rem', borderRadius: '8px', fontSize: '.86rem',
      background: alerta ? '#fdecea' : 'var(--bg)', border: `1px solid ${alerta ? '#e74c3c' : 'transparent'}`,
    }}>
      {diferenca == null ? (
        <>Preço: <strong>{custo(linha.new_unit_cost)}</strong> · sem preço anterior para comparar</>
      ) : (
        <>
          Antes <strong>{custo(linha.previous_unit_cost)}</strong> → agora <strong>{custo(linha.new_unit_cost)}</strong>
          {linha.change_percent === 0 ? (
            <span style={{ marginLeft: '.5rem', color: 'var(--muted)' }}>mesmo preço</span>
          ) : (
            <span style={{ marginLeft: '.5rem', fontWeight: 700, color: diferenca > 0 ? '#c0392b' : '#1e7e4f' }}>
              {pct(linha.change_percent)} ({diferenca > 0 ? '+' : '−'}{custo(Math.abs(diferenca))})
            </span>
          )}
        </>
      )}
      {alerta && <div style={{ color: '#c0392b', fontWeight: 700 }}>⚠️ Muito diferente do anterior: confira quantidade, unidade e valor.</div>}
      {linha.newer_purchase_date && (
        <div style={{ color: 'var(--muted)' }}>
          Há compra mais nova ({fmtDate(linha.newer_purchase_date)}): o custo atual não muda.
        </div>
      )}
    </div>
  )
}

function Impacto({ receitas }) {
  const [todas, setTodas] = useState(false)
  if (!receitas.length) return null
  return (
    <div className="card" style={{ padding: '.8rem', marginTop: '.8rem', fontSize: '.84rem' }}>
      <strong>Impacto no custo por porção · {receitas.length} receita(s)</strong>
      {(todas ? receitas : receitas.slice(0, 5)).map(r => (
        <div key={r.id} style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '.4rem', marginTop: '.4rem' }}>
          <span>{r.name}</span>
          <span>
            {fmt(r.cost_before)} → <strong>{fmt(r.cost_after)}</strong>
            {r.cmv_after != null && <span style={{ color: 'var(--muted)' }}> · CMV {Math.round(r.cmv_before)}% → {Math.round(r.cmv_after)}%</span>}
          </span>
        </div>
      ))}
      {!todas && receitas.length > 5 && (
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setTodas(true)}>Ver todas</button>
      )}
    </div>
  )
}

function paraFormulario(p) {
  return {
    date: p.date,
    supplier_name: p.supplier_name,
    supplier_cnpj: p.supplier_cnpj || '',
    document: p.document || '',
    freight: String(p.freight || 0),
    tax: String(p.tax || 0),
    items: p.items.map((i, n) => ({
      ...i, chave: n,
      escolha: i.ingredient_id ? String(i.ingredient_id) : (i.new_name ? NOVO : ''),
      new_name: i.new_name || '',
      quantity: String(i.quantity),
      total_price: String(i.total_price),
    })),
  }
}

function Detalhe({ nota, ingredientes, onClose, onDone }) {
  const proposta = nota.proposal
  const aberta = nota.status === 'proposta' || nota.status === 'nova'
  const [form, setForm] = useState(() => (proposta ? paraFormulario(proposta) : null))
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)
  const [previa, setPrevia] = useState(null)
  const [semPrevia, setSemPrevia] = useState(false)

  // Recalcula a cada correção, com uma pequena espera para não chamar a cada tecla
  const pedido = aberta && form?.date ? JSON.stringify(paraPrevia(form)) : ''
  useEffect(() => {
    setPrevia(null); setSemPrevia(false)
    if (!pedido) return
    let vivo = true
    const espera = setTimeout(() => {
      notasAPI.previa(JSON.parse(pedido))
        .then(({ data }) => vivo && setPrevia(data))
        .catch(() => vivo && setSemPrevia(true))
    }, 400)
    return () => { vivo = false; clearTimeout(espera) }
  }, [pedido])
  const linhaDe = (chave) => previa?.items.find(l => l.key === chave)

  const campo = (k) => ({ value: form[k], disabled: !aberta, onChange: (e) => setForm({ ...form, [k]: e.target.value }) })
  const mudarItem = (chave, mudanca) =>
    setForm(f => ({ ...f, items: f.items.map(i => (i.chave === chave ? { ...i, ...mudanca } : i)) }))

  const soma = form
    ? form.items.reduce((t, i) => t + (num(i.total_price) || 0), 0) + (num(form.freight) || 0) + (num(form.tax) || 0)
    : 0
  const diferenca = proposta?.note_total != null ? proposta.note_total - soma : 0

  async function executar(acao, padrao) {
    setErro(''); setSalvando(true)
    try {
      await acao()
      onDone()
    } catch (err) {
      setErro(erroDe(err, padrao))
      setSalvando(false)
    }
  }

  function aprovar() {
    if (!form.items.length) return setErro('Deixe pelo menos um item, ou recuse a nota.')
    for (const i of form.items) {
      if (!i.escolha) return setErro(`Escolha o ingrediente de "${i.note_text}".`)
      if (i.escolha === NOVO && !i.new_name.trim()) return setErro(`Dê um nome ao ingrediente novo de "${i.note_text}".`)
      if (!(num(i.quantity) > 0) || !(num(i.total_price) >= 0)) return setErro(`Confira quantidade e valor de "${i.note_text}".`)
    }
    const corpo = {
      date: form.date,
      supplier_name: form.supplier_name,
      supplier_cnpj: form.supplier_cnpj || null,
      document: form.document || null,
      freight: num(form.freight) || 0,
      tax: num(form.tax) || 0,
      note_total: proposta.note_total,
      left_out: proposta.left_out,
      doubts: proposta.doubts,
      items: form.items.map(i => ({
        note_text: i.note_text,
        ingredient_id: i.escolha === NOVO ? null : Number(i.escolha),
        new_name: i.escolha === NOVO ? i.new_name : null,
        quantity: num(i.quantity),
        unit: i.unit,
        total_price: num(i.total_price),
        note_quantity: i.note_quantity,
        note_unit: i.note_unit,
        comment: i.comment,
      })),
    }
    const estranhos = form.items.filter(i => suspeito(linhaDe(i.chave)))
    const aviso = estranhos.length
      ? ['⚠️ Preço muito diferente do anterior em:',
        ...estranhos.map(i => `• ${i.note_text} (${pct(linhaDe(i.chave).change_percent)})`),
        '', ''].join(String.fromCharCode(10))
      : ''
    if (!window.confirm(`${aviso}Lançar a compra de ${fmt(soma)}? O custo e o estoque mudam na hora.`)) return
    executar(() => notasAPI.aprovar(nota.id, corpo), 'Não consegui lançar. Confira os campos.')
  }

  function recusar() {
    const motivo = window.prompt('Por que recusar esta nota?')
    if (motivo?.trim()) executar(() => notasAPI.recusar(nota.id, motivo.trim()), 'Não consegui recusar.')
  }

  return (
    <div>
      <button type="button" className="btn btn-ghost" onClick={onClose}>← Voltar</button>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1.2rem', alignItems: 'flex-start', marginTop: '.8rem' }}>
        <div className="card" style={{ flex: '1 1 260px', maxWidth: '420px', padding: '.8rem' }}>
          <Foto nota={nota} />
          <p style={{ fontSize: '.8rem', color: 'var(--muted)', margin: '.6rem 0 0' }}>
            Recebida em {recebida(nota.received_at)}{nota.caption ? ` · ${nota.caption}` : ''}
          </p>
        </div>

        <div className="form-card" style={{ flex: '2 1 380px', minWidth: 0, margin: 0 }}>
          {erro && <div className="alert alert-error">{erro}</div>}
          {nota.already_posted && (
            <div className="alert alert-error">Já existe uma compra com este número de nota neste fornecedor.</div>
          )}
          {nota.reason && <div className="alert alert-error">Descartada: {nota.reason}</div>}
          {proposta?.doubts && (
            <p className="badge badge-warning" style={{ display: 'block', whiteSpace: 'pre-wrap', padding: '.6rem' }}>
              Dúvida: {proposta.doubts}
            </p>
          )}

          {!form ? (
            <p>Esta foto ainda não foi lida pelo agente.</p>
          ) : (
            <>
              <div className="form-grid">
                <div className="form-group full">
                  <label htmlFor="fornecedor">Fornecedor</label>
                  <input id="fornecedor" {...campo('supplier_name')} />
                </div>
                <div className="form-group">
                  <label htmlFor="data">Data da compra</label>
                  <input id="data" type="date" {...campo('date')} />
                </div>
                <div className="form-group">
                  <label htmlFor="numero">Número da nota</label>
                  <input id="numero" {...campo('document')} />
                </div>
                <div className="form-group">
                  <label htmlFor="frete">Frete (R$)</label>
                  <input id="frete" inputMode="decimal" {...campo('freight')} />
                </div>
                <div className="form-group">
                  <label htmlFor="imposto">Imposto (R$)</label>
                  <input id="imposto" inputMode="decimal" {...campo('tax')} />
                </div>
              </div>

              {form.items.map(i => (
                <div key={i.chave} className="card" style={{ padding: '.8rem', marginTop: '.8rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '.5rem' }}>
                    <strong style={{ fontSize: '.86rem' }}>{i.note_text}</strong>
                    {aberta && (
                      <button type="button" className="btn btn-sm btn-danger btn-icon-only" title="Não lançar este item"
                        onClick={() => setForm({ ...form, items: form.items.filter(x => x.chave !== i.chave) })}>✕</button>
                    )}
                  </div>
                  {(i.note_quantity || i.comment) && (
                    <p style={{ fontSize: '.76rem', color: 'var(--muted)', margin: '.2rem 0 .5rem' }}>
                      {[i.note_quantity && `Na nota: ${i.note_quantity} ${i.note_unit || ''}`, i.comment].filter(Boolean).join(' · ')}
                    </p>
                  )}
                  <div className="form-grid">
                    <div className="form-group full">
                      <label>Ingrediente</label>
                      <select value={i.escolha} disabled={!aberta}
                        onChange={e => {
                          const achado = ingredientes.find(x => String(x.id) === e.target.value)
                          mudarItem(i.chave, { escolha: e.target.value, ...(achado ? { unit: achado.unit } : {}) })
                        }}>
                        <option value="">Escolha…</option>
                        <option value={NOVO}>➕ Cadastrar ingrediente novo</option>
                        {ingredientes.map(x => <option key={x.id} value={x.id}>{x.name} ({x.unit})</option>)}
                      </select>
                      {i.escolha === NOVO && (
                        <input placeholder="Nome do ingrediente novo" value={i.new_name} disabled={!aberta}
                          onChange={e => mudarItem(i.chave, { new_name: e.target.value })} />
                      )}
                    </div>
                    <div className="form-group">
                      <label>Quantidade</label>
                      <div style={{ display: 'flex', gap: '.4rem' }}>
                        <input inputMode="decimal" value={i.quantity} disabled={!aberta} style={{ minWidth: 0, width: '100%', flex: '1 1 0' }}
                          onChange={e => mudarItem(i.chave, { quantity: e.target.value })} />
                        <select value={i.unit} disabled={!aberta} style={{ width: '7rem', flex: '0 0 7rem' }} onChange={e => mudarItem(i.chave, { unit: e.target.value })}>
                          {UNITS.map(u => <option key={u} value={u}>{u}</option>)}
                        </select>
                      </div>
                    </div>
                    <div className="form-group">
                      <label>Valor (R$)</label>
                      <input inputMode="decimal" value={i.total_price} disabled={!aberta}
                        onChange={e => mudarItem(i.chave, { total_price: e.target.value })} />
                    </div>
                  </div>
                  <Preco linha={linhaDe(i.chave)} />
                </div>
              ))}

              {semPrevia && <p style={{ fontSize: '.82rem', color: '#c0392b' }}>Não consegui comparar os preços agora.</p>}
              {previa && <Impacto receitas={previa.recipes} />}

              <p style={{ textAlign: 'right', fontSize: '1.05rem' }}>
                Total a lançar: <strong style={{ color: 'var(--orange)' }}>{fmt(soma)}</strong>
                {proposta.note_total != null && <> · na nota: <strong>{fmt(proposta.note_total)}</strong></>}
                {Math.abs(diferenca) >= 0.01 && (
                  <span style={{ display: 'block', fontSize: '.82rem', color: '#c0392b' }}>
                    Diferença de {fmt(Math.abs(diferenca))}
                  </span>
                )}
              </p>
              {proposta.left_out && (
                <p style={{ fontSize: '.82rem', color: 'var(--muted)' }}>Fora do estoque: {proposta.left_out}</p>
              )}
            </>
          )}

          <div className="form-actions">
            {aberta && form && (
              <button type="button" className="btn btn-primary" disabled={salvando} onClick={aprovar}>
                {salvando ? '⏳ Enviando…' : '✓ Aprovar e lançar'}
              </button>
            )}
            {aberta && (
              <button type="button" className="btn btn-danger" disabled={salvando} onClick={recusar}>Recusar</button>
            )}
            {(nota.status === 'recusada' || nota.status === 'sem_compra') && (
              <button type="button" className="btn btn-outline" disabled={salvando}
                onClick={() => executar(() => notasAPI.reabrir(nota.id), 'Não consegui reabrir.')}>Reabrir</button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default function NotasAprovar() {
  const [aba, setAba] = useState(ABAS[0])
  const [notas, setNotas] = useState([])
  const [ingredientes, setIngredientes] = useState([])
  const [aberta, setAberta] = useState(null)
  const [loading, setLoading] = useState(true)
  const [erro, setErro] = useState('')

  const carregar = useCallback(async () => {
    setLoading(true); setErro('')
    try {
      const [n, i] = await Promise.all([notasAPI.listar(aba.status), ingredientesAPI.listar()])
      // pendentes em ordem de data da compra: o custo vale o da última lançada
      const lista = aba.id === 'pendentes'
        ? [...n.data].sort((a, b) => (a.proposal?.date || '9999').localeCompare(b.proposal?.date || '9999'))
        : n.data
      setNotas(lista)
      setIngredientes([...i.data].sort((a, b) => a.name.localeCompare(b.name)))
    } catch (err) {
      setErro(erroDe(err, 'Erro ao carregar as notas.'))
    } finally {
      setLoading(false)
    }
  }, [aba])

  useEffect(() => { carregar() }, [carregar])

  if (aberta) {
    return (
      <Detalhe nota={aberta} ingredientes={ingredientes} onClose={() => setAberta(null)}
        onDone={() => { setAberta(null); carregar() }} />
    )
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">🧾 Notas a aprovar</h1>
          <p className="page-subtitle">Nada entra no estoque sem a sua aprovação. Aprove na ordem da lista.</p>
        </div>
        <Link to="/compras" className="btn btn-outline">🛒 Compras</Link>
      </div>

      <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
        {ABAS.map(a => (
          <button key={a.id} type="button" className={`btn btn-sm ${a.id === aba.id ? 'btn-primary' : 'btn-ghost'}`}
            onClick={() => setAba(a)}>{a.nome}</button>
        ))}
      </div>

      {erro && <div className="alert alert-error">{erro}</div>}

      {loading ? (
        <div className="loading">Carregando notas…</div>
      ) : notas.length === 0 ? (
        <div className="card"><div className="empty-state">
          <span className="empty-icon">✅</span>
          <p className="empty-text">Nenhuma nota aqui</p>
        </div></div>
      ) : (
        <div className="cards-grid">
          {notas.map(n => (
            <div key={n.id} className="ing-card" style={{ cursor: 'pointer' }} onClick={() => setAberta(n)}>
              <div className="ing-card-header">
                <span className="ing-card-name">{n.proposal ? fmtDate(n.proposal.date) : recebida(n.received_at)}</span>
                {n.proposal && <span className="badge badge-unit">{n.proposal.supplier_name}</span>}
              </div>
              <div className="ing-card-body">
                {n.proposal ? (
                  <div className="ing-card-row">
                    <span className="ing-card-label">{n.proposal.items.length} item(ns)</span>
                    <span className="ing-card-value highlight">
                      {fmt(n.proposal.items.reduce((t, i) => t + i.total_price, 0) + n.proposal.freight + n.proposal.tax)}
                    </span>
                  </div>
                ) : (
                  <p style={{ margin: 0, color: 'var(--muted)' }}>{n.reason || 'Aguardando leitura'}</p>
                )}
                {n.proposal?.doubts && <span className="badge badge-warning">tem dúvida</span>}
                {n.already_posted && <span className="badge badge-red">nota já lançada</span>}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
