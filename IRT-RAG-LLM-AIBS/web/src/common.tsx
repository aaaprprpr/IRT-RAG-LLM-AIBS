import { useEffect, useState } from 'react'
import Markdown from 'react-markdown'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import { Alert, Button, Spin } from 'antd'
import { ArrowLeft } from 'lucide-react'
import 'katex/dist/katex.min.css'

export const modes: Record<string, string> = { none: '无 RAG', naive: '朴素 RAG', multi: '多路 RAG' }
export const routes: Record<string, string> = {
  parent: '母题',
  solution: '解法',
  pitfall: '易错点',
  constraints: '数值约束',
}
export const ops: Record<string, string> = {
  scale: '数据规模',
  constraint: '附加约束',
  state: '状态空间',
  boundary: '边界条件',
}
export const origins: Record<string, string> = {
  virtual: '虚拟标定',
  observed: '真实作答',
  predicted: '特征预测',
  solver: '模型估计',
}
export const types: Record<string, string> = { program: '编程题', calculation: '计算题' }
export type IRT = {
  a: number
  b: number
  n: number
  origin: string
  prior_delta?: number
  text_delta?: number
}
export type Item = {
  revision?: number
  id: string
  title: string
  statement: string
  skills: string[]
  difficulty: string
  irt: IRT
  cluster: string
  source: string
  submits: number
  passes: number
  kind?: string
  incomplete?: boolean
  gradable?: boolean
  code?: string
  tests?: Test[]
  solution?: string
  pitfall?: string
  constraints?: string
  change?: string
  run_id?: string
  skill_source?: string
}
export type Test = { input: string; output: string }
export type Evidence = Record<string, Array<{ id: string; title: string; score: number; text: string }>>
export type Detail = {
  item: Item
  similar: Array<Item & { score: number }>
  related: Array<{ name: string; via: string; count: number; score: number }>
  evidence: Evidence
}
export type Topic = { name: string; count: number; children: { name: string; count: number }[] }
export type Meta = {
  counts: Record<string, number>
  tree: Topic[]
  clusters: string[]
  difficulties: string[]
  web_entry?: string | null
  model: { available: boolean }
  judge: { available: boolean }
}
export type Nav = (path: string) => void
export const fmt = (v?: number | null, d = 2) => (v == null ? '—' : v.toFixed(d))
export const pct = (v?: number | null) => (v == null ? '—' : fmt(v * 100, 1) + '%')
export const sign = (n: number) => (n > 0 ? '+' + fmt(n) : fmt(n))
export const simple = (title: string) => title.replace(/^\[[^\]]+\]\s*/, '') || title
export const active = (status: string) => ['queued', 'running', 'cancelling'].includes(status)

export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
  signal?: AbortSignal,
): Promise<T> {
  const r = await fetch('/api/' + path, {
    cache: 'no-store',
    method: method || (body === undefined ? 'GET' : 'POST'),
    signal,
    headers: { 'Content-Type': 'application/json', 'X-Bank-Request': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await r.json().catch(() => null)
  if (!r.ok) throw new Error(data?.detail || '请求失败，请检查本地服务')
  return data as T
}

export function useData<T>(path: string, version = 0, poll = 0) {
  const [res, set] = useState<{ path: string; data?: T; error?: string }>({ path: '' })
  useEffect(() => {
    if (!path) return
    const ctrl = new AbortController()
    let timer = 0
    const fetchNow = async () => {
      try {
        const data = await api<T>(path, undefined, undefined, ctrl.signal)
        if (!ctrl.signal.aborted) set({ path, data })
      } catch (e) {
        if (!ctrl.signal.aborted) set({ path, error: (e as Error).message })
      }
      if (poll && !ctrl.signal.aborted) timer = window.setTimeout(fetchNow, poll)
    }
    fetchNow()
    return () => {
      ctrl.abort()
      clearTimeout(timer)
    }
  }, [path, version, poll])
  return res.path === path ? res : { path }
}

export function Pending({ error }: { error?: string }) {
  return error ? (
    <Alert type="error" showIcon title={error} />
  ) : (
    <div className="loading">
      <Spin size="large" />
    </div>
  )
}
export function Back({ onClick, children }: { onClick: () => void; children: string }) {
  return (
    <Button type="text" className="back" icon={<ArrowLeft size={16} />} onClick={onClick}>
      {children}
    </Button>
  )
}
export function Statement({ text }: { text: string }) {
  return (
    <article className="statement">
      <Markdown
        remarkPlugins={[remarkMath]}
        rehypePlugins={[
          [
            rehypeKatex,
            { throwOnError: false, strict: false, trust: false, maxExpand: 500, maxSize: 8 },
          ],
        ]}
        components={{
          img: ({ alt }) => <span className="hint">[原题外链图片 {alt}]</span>,
          a: ({ children }) => <span>{children}</span>,
        }}
      >
        {text.replace(/^# [^\n]*\n/, '')}
      </Markdown>
    </article>
  )
}
export function Materials({ evidence }: { evidence: Evidence }) {
  return Object.keys(evidence).length ? (
    <div className="materials">
      {Object.entries(evidence).map(([key, docs]) => (
        <section key={key}>
          <h3>
            {routes[key]} <small>{docs.length} 条</small>
          </h3>
          {!docs.length && <span className="hint">未检索到相关材料</span>}
          {docs.map((d, i) => (
            <details key={i} open={i === 0}>
              <summary>
                <span>{d.title}</span>
                <small>
                  {d.id.startsWith('note:') ? '课程笔记' : d.id} · {fmt(d.score, 3)}
                </small>
              </summary>
              <p>{d.text}</p>
            </details>
          ))}
        </section>
      ))}
    </div>
  ) : (
    <div className="hint">本轮未使用检索材料</div>
  )
}
