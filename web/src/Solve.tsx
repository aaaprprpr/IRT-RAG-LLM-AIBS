import { lazy, memo, Suspense, useEffect, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { Alert, App, Button, Input, Modal, Popconfirm, Spin, Tooltip } from 'antd'
import {
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CircleX,
  FileText,
  History,
  Maximize2,
  Minimize2,
  Play,
  RotateCcw,
  Send,
  Terminal,
  UserRound,
} from 'lucide-react'
import { api, fmt, Pending, Statement, useData } from './common'
import type { Nav, Test } from './common'
import './solve.css'

const CodeEditor = lazy(() => import('./CodeEditor'))
const labels = { python: 'Python', java: 'Java', c: 'C', cpp: 'C++' }
type Language = keyof typeof labels
const languageIds = Object.keys(labels) as Language[]
const templates: Record<Language, string> = {
  python: `import sys


def solve():
    data = sys.stdin.buffer.read().split()
    # 处理输入并输出结果


if __name__ == "__main__":
    solve()
`,
  java: `import java.io.*;
import java.util.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
        // 处理输入并输出结果
    }
}
`,
  c: `#include <stdio.h>

int main(void) {
    // 处理输入并输出结果
    return 0;
}
`,
  cpp: `#include <algorithm>
#include <iostream>
#include <vector>
using namespace std;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    // 处理输入并输出结果
    return 0;
}
`,
}

type Question = {
  id: string
  title: string
  statement: string
  version: string
  kind: 'program' | 'calculation'
  difficulty: string
  skills: string[]
  samples: Test[]
  gradable: boolean
  reason: string
  languages?: { id: Language; name: string; version: string }[]
  judge_engine?: 'go-judge' | 'judge0' | 'wasi' | 'unavailable'
  judge_message?: string
}

type Run = {
  actual: string
  verdict: string
  error: string
  ms: number
  expected?: string
}

type Submission = {
  id: number
  student: string
  item_id: string
  code: string
  verdict: string
  passed: number
  total: number
  ms: number
  created_at: string
  counted: boolean
  language?: Language
  language_version?: string
  engine?: string
  compile_output?: string
}

type Replacement = {
  language: Language
  code: string
  saved: string | null
  entry?: Submission
}

type Props = { id: string; nav: Nav; refresh: () => void }
const verdicts: Record<string, string> = {
  AC: '通过',
  WA: '答案错误',
  RE: '运行错误',
  TLE: '超出时间限制',
  MLE: '超出内存限制',
  OLE: '超出输出限制',
  CE: '编译错误',
  OK: '运行完成',
  SYSTEM_ERROR: '判题服务暂不可用',
}
const base = (id: string) => 'oj/items/' + encodeURIComponent(id)

function getStudent() {
  try {
    return sessionStorage.getItem('oj.student') || ''
  } catch {
    return ''
  }
}

function local(key: string) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function store(key: string, text: string) {
  try {
    localStorage.setItem(key, text)
    return true
  } catch {
    return false
  }
}

function preferenceKey(q: Question, student: string) {
  return 'oj.language.' + JSON.stringify([q.id, student])
}

function activeLanguage(q: Question, student: string): Language {
  if (q.kind === 'program') {
    try {
      const last = sessionStorage.getItem(preferenceKey(q, student))
      return languageIds.find((id) => id === last) || 'python'
    } catch {
      return 'python'
    }
  }
  return 'python'
}

function draftKey(q: Question, student: string, language: Language) {
  // Python and calculation drafts keep their original storage keys, including revision history.
  const parts = language === 'python' ? [q.id, student] : [q.id, student, language]
  const prefix = 'oj.draft.' + JSON.stringify(parts) + '.'
  return { key: prefix + q.version, recent: prefix + 'last' }
}

function readDraft(q: Question, student: string, language: Language) {
  const { key, recent } = draftKey(q, student, language)
  const draft = local(key)
  const previous = local(recent)
  return {
    language,
    key,
    recent,
    saved: draft,
    code: draft || '',
    conflict: false,
    failed: false,
    old:
      draft === null &&
      previous &&
      previous !== key &&
      previous.startsWith(key.slice(0, -q.version.length))
        ? local(previous)
        : null,
  }
}

// A stale tab must never silently replace a newer draft from another tab.
function useDraft(q: Question, student: string) {
  const [draft, set] = useState(() => readDraft(q, student, activeLanguage(q, student)))
  const current = useRef(draft)
  useEffect(() => {
    if (q.kind !== 'program') return
    try {
      sessionStorage.setItem(preferenceKey(q, student), draft.language)
    } catch {
      /* A blocked preference must not prevent editing. */
    }
  }, [q, student, draft.language])
  function update(next: typeof draft) {
    current.current = next
    set(next)
  }
  function change(code: string, force = false) {
    const d = current.current
    const other = local(d.key)
    if (!force && other !== d.saved && other !== code) {
      update({ ...d, conflict: true, code })
      return
    }
    const ok = store(d.key, code)
    if (ok) store(d.recent, d.key)
    update({ ...d, saved: ok ? code : d.saved, failed: !ok, conflict: false, code, old: null })
  }
  function select(name: string, language: Language, adopt = false, replace = false) {
    const source = current.current
    const next = readDraft(q, name, language)
    update(next)
    if (adopt && source.code && (!next.code || replace)) {
      change(source.code)
      // A draft written before identifying oneself now belongs to that student.
      if (
        !current.current.failed &&
        !current.current.conflict &&
        local(source.key) === source.code
      ) {
        store(source.key, '')
      }
    }
  }
  useEffect(() => {
    function notice(event: StorageEvent) {
      const d = current.current
      if (event.key === d.key || event.key === null) {
        const stored = local(d.key)
        update({
          ...d,
          saved: stored === d.code ? stored : d.saved,
          conflict: stored !== d.saved && stored !== d.code,
        })
      }
    }
    window.addEventListener('storage', notice)
    return () => window.removeEventListener('storage', notice)
  }, [])
  return { draft, change, select, readCode: () => current.current.code }
}

function Divider({
  rows,
  value,
  change,
}: {
  rows?: boolean
  value: number
  change: (percent: number) => void
}) {
  const min = rows ? 28 : 30
  const max = rows ? 73 : 65
  const adjust = (n: number) => change(Math.min(max, Math.max(min, n)))
  return (
    <div
      className={'oj-divider ' + (rows ? 'oj-resize-row' : 'oj-resize-col')}
      role="separator"
      tabIndex={0}
      aria-label={rows ? '调整编辑器高度' : '调整题目栏宽度'}
      aria-orientation={rows ? 'horizontal' : 'vertical'}
      aria-valuenow={Math.round(value)}
      aria-valuemin={min}
      aria-valuemax={max}
      onPointerDown={(e) => {
        if (e.button !== 0) return
        e.preventDefault()
        e.currentTarget.setPointerCapture(e.pointerId)
      }}
      onPointerMove={(e) => {
        const handle = e.currentTarget
        if (!handle.hasPointerCapture(e.pointerId)) return
        const rect = handle.parentElement!.getBoundingClientRect()
        adjust(
          100 *
            (rows ? (e.clientY - rect.top) / rect.height : (e.clientX - rect.left) / rect.width),
        )
      }}
      onDoubleClick={() => change(rows ? 62 : 43)}
      onKeyDown={(e) => {
        if (e.key === (rows ? 'ArrowUp' : 'ArrowLeft')) adjust(value - 3)
        else if (e.key === (rows ? 'ArrowDown' : 'ArrowRight')) adjust(value + 3)
        else return
        e.preventDefault()
      }}
    />
  )
}

const Problem = memo(function Problem({ q }: { q: Question }) {
  return (
    <div className="oj-problem">
      <h1>
        <span>{q.id}</span>
        {q.title}
      </h1>
      {q.difficulty && q.difficulty !== '未分级' && <small>{q.difficulty}</small>}
      <Statement text={q.statement} />
    </div>
  )
})

function Outcome({ entry }: { entry: Submission }) {
  return (
    <span className={'oj-outcome ' + (entry.verdict === 'AC' ? 'pass' : 'fail')}>
      {entry.verdict === 'AC' ? <CheckCircle2 size={17} /> : <CircleX size={17} />}
      {verdicts[entry.verdict] || '未通过'} · {entry.verdict}
    </span>
  )
}

function Attempts({
  id,
  student,
  program,
  revision,
  load,
  switchStudent,
  busy,
}: {
  id: string
  student: string
  program: boolean
  revision: number
  load: (text: string, language?: Language, entry?: Submission) => void
  switchStudent: () => void
  busy: boolean
}) {
  const [check, bump] = useState(0)
  const { data, error } = useData<Submission[]>(
    student ? base(id) + '/submissions?student=' + encodeURIComponent(student) : '',
    revision + check,
  )
  useEffect(() => {
    const refresh = () => bump((v) => v + 1)
    window.addEventListener('focus', refresh)
    return () => window.removeEventListener('focus', refresh)
  }, [])
  if (!student)
    return (
      <div className="oj-empty">
        <p>填写学生编号后可查看本题提交记录。</p>
        <Button onClick={switchStudent} disabled={busy}>
          填写编号
        </Button>
      </div>
    )
  if (!data) return <Pending error={error} />
  return (
    <div className="oj-history">
      <header>
        <strong>{student}</strong> 的提交记录
        <button className="link" onClick={() => bump((v) => v + 1)}>
          刷新
        </button>
      </header>
      {!data.length && <div className="oj-empty">本题还没有正式提交。</div>}
      {data.map((entry) => (
        <details key={entry.id}>
          <summary>
            <Outcome entry={entry} />
            {program && (
              <span title={entry.language_version}>
                {labels[entry.language || 'python']} · {entry.passed} / {entry.total}
              </span>
            )}
            <time dateTime={entry.created_at}>
              {new Date(entry.created_at).toLocaleString('zh-CN', { hour12: false })}
            </time>
          </summary>
          <div className="oj-record">
            <small>
              {entry.counted ? '已计入作答标定' : '未计入作答标定'}
              {program && ' · ' + fmt(entry.ms, 0) + ' ms'}
            </small>
            {entry.verdict === 'CE' && entry.compile_output && (
              <pre className="oj-runtime-error">{entry.compile_output}</pre>
            )}
            <pre>{entry.code}</pre>
            <Button
              size="small"
              disabled={busy}
              onClick={() =>
                load(entry.code, program ? entry.language || 'python' : 'python', entry)
              }
            >
              {program ? '载入代码' : '载入答案'}
            </Button>
          </div>
        </details>
      ))}
    </div>
  )
}

function RunResult({ result, sample }: { result: Run; sample: number }) {
  const ok = result.verdict === 'OK' || result.verdict === 'AC'
  return (
    <div className="oj-report" role="status">
      <div className="oj-report-line">
        <span className={'oj-outcome ' + (ok ? 'pass' : 'fail')}>
          {ok ? <CheckCircle2 size={17} /> : <CircleX size={17} />}
          {sample >= 0 ? '样例 ' + (sample + 1) : '自定义输入'} ·{' '}
          {verdicts[result.verdict] || result.verdict}
        </span>
        <small>{fmt(result.ms, 0)} ms</small>
      </div>
      {result.error && !['WA', 'SYSTEM_ERROR'].includes(result.verdict) && (
        <pre className="oj-runtime-error">{result.error}</pre>
      )}
      {(ok || result.verdict === 'WA' || result.actual) && (
        <div className="oj-case-grid">
          <div>
            <small>实际输出</small>
            <pre>{result.actual || '（无输出）'}</pre>
          </div>
          {result.expected !== undefined && (
            <div>
              <small>预期输出</small>
              <pre>{result.expected || '（空）'}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function Submitted({
  entry,
  program,
  view,
}: {
  entry: Submission
  program: boolean
  view: () => void
}) {
  return (
    <div className="oj-report" role="status">
      <div className="oj-report-line">
        <Outcome entry={entry} />
        {program && (
          <span>
            通过 {entry.passed} / {entry.total} 个测试点
          </span>
        )}
        {program && <small>{fmt(entry.ms, 0)} ms</small>}
      </div>
      {entry.verdict === 'CE' && entry.compile_output && (
        <pre className="oj-runtime-error">{entry.compile_output}</pre>
      )}
      <p>
        {entry.student} ·{' '}
        {entry.counted ? '本次成绩已计入作答标定。' : '本次提交仅保留记录，已有标定结果不变。'}
      </p>
      <button className="link" onClick={view}>
        查看提交记录
      </button>
    </div>
  )
}

export default function Solve({ id, nav, refresh }: Props) {
  // The hash router already percent-encodes Chinese question IDs.
  const { data, error } = useData<Question>('oj/items/' + id)
  if (!data)
    return (
      <div className="oj-loading">
        <Button onClick={() => nav('library')} icon={<ArrowLeft size={16} />}>
          返回题库
        </Button>
        <Pending error={error} />
      </div>
    )
  return <AnswerEditor key={id + data.version} q={data} nav={nav} refresh={refresh} />
}

function AnswerEditor({ q, nav, refresh }: { q: Question } & Omit<Props, 'id'>) {
  const program = q.kind === 'program'
  const { message } = App.useApp()
  const [student, setStudent] = useState(getStudent)
  const { draft, change, select, readCode } = useDraft(q, student)
  const { language } = draft
  const runtime = q.languages?.find((item) => item.id === language)
  const runnable = !program || (!!runtime && q.judge_engine !== 'unavailable')
  const unavailable = !runnable
    ? q.judge_message ||
      (q.languages?.length
        ? `当前仅支持 ${q.languages.map((item) => labels[item.id]).join('、')} 运行和提交。`
        : '评测暂不可用，仍可编辑并保存草稿。')
    : ''
  const [dialog, setDialog] = useState<'submit' | 'switch' | null>(null)
  const [name, setName] = useState('')
  const [nameError, setNameError] = useState('')
  const [tab, setTab] = useState<'text' | 'history'>('text')
  const [mobileAnswer, setMobileAnswer] = useState(false)
  const [full, setFull] = useState(false)
  const [width, setWidth] = useState(() => Number(local('oj.width')) || 43)
  const [height, setHeight] = useState(() => Number(local('oj.height')) || 62)
  const [collapsed, collapse] = useState(false)
  const [sample, pick] = useState(q.samples.length ? 0 : -1)
  const [custom, setCustom] = useState('')
  const [result, setResult] = useState<Run>()
  const [record, setRecord] = useState<Submission>()
  const [revision, bump] = useState(0)
  const [busy, setBusy] = useState<'run' | 'submit' | null>(null)
  const [error, setError] = useState('')
  const [showReport, report] = useState(false)
  const [restore, setRestore] = useState<Replacement>()
  const request = useRef<AbortController | null>(null)
  const pending = useRef<{
    code: string
    student: string
    language?: Language
    request_id: string
  } | null>(null)
  const current = q.samples[sample]
  const lockDraft = !!busy || draft.conflict || (draft.failed && !!draft.code)
  const notice = unavailable || (!q.gradable ? q.reason : program && q.judge_message)
  const diagnostics =
    result?.verdict === 'CE'
      ? result.error
      : record?.verdict === 'CE'
        ? record.compile_output
        : undefined
  const previous =
    dialog === 'submit' && !student && name.trim() && local(draftKey(q, name.trim(), language).key)

  useEffect(() => () => request.current?.abort(), [])
  useEffect(() => {
    store('oj.width', String(width))
  }, [width])
  useEffect(() => {
    store('oj.height', String(height))
  }, [height])

  function clearReport() {
    setResult(undefined)
    setRecord(undefined)
    setError('')
    report(false)
  }

  function edit(code: string) {
    change(code)
    if (result || record || error) clearReport()
  }

  function switchLanguage(next: Language) {
    if (lockDraft || language === next) return
    select(student, next)
    clearReport()
  }

  function load(code: string, next = language, entry?: Submission) {
    const target = next === language ? draft : readDraft(q, student, next)
    const replacement = { language: next, code, saved: target.saved, entry }
    if (target.code.trim() && target.code !== code) setRestore(replacement)
    else apply(replacement)
  }

  function apply(next: Replacement) {
    setRestore(undefined)
    if (lockDraft) return
    if (local(draftKey(q, student, next.language).key) !== next.saved) {
      message.warning('另一页面已更新草稿，请重新载入。')
      return
    }
    switchLanguage(next.language)
    edit(next.code)
    if (next.entry?.verdict === 'CE') {
      setRecord(next.entry)
      report(true)
      collapse(false)
    }
    setMobileAnswer(true)
    setTab('text')
  }

  function openIdentity(action: 'submit' | 'switch') {
    if (busy || draft.conflict || request.current || dialog || restore !== undefined) return
    if (action === 'submit' && (!runnable || !readCode().trim() || !q.gradable)) return
    setDialog(action)
    setName(student)
    setNameError('')
  }

  function identify(value: string, forSubmission = false) {
    if (value === student) return
    try {
      sessionStorage.setItem('oj.student', value)
    } catch {
      /* in-memory only */
    }
    setStudent(value)
    const adopt = !student && !!value
    select(value, adopt ? language : activeLanguage(q, value), adopt, forSubmission)
    clearReport()
    if (!forSubmission) message.success(value ? '已切换到 ' + value : '已退出当前编号')
  }

  async function execute(action: 'run' | 'submit', identity = student) {
    const code = readCode()
    if (request.current || !runnable || !code.trim()) return
    if (action === 'run' && !program) return
    if (action === 'submit' && (!q.gradable || !identity)) return
    if (new TextEncoder().encode(code).length > 65536) {
      message.warning('作答内容超过 64 KiB，请精简后重试。')
      return
    }
    const controller = new AbortController()
    request.current = controller
    setBusy(action)
    clearReport()
    report(true)
    setMobileAnswer(true)
    collapse(false)
    const selected = program ? language : undefined
    const send = <T,>(body: object) =>
      api<T>(
        base(q.id) + '/' + action,
        { version: q.version, code, language: selected, ...body },
        'POST',
        controller.signal,
      )
    try {
      if (action === 'run') {
        const data = await send<Run>(current ? { sample, input: current.input } : { input: custom })
        if (!controller.signal.aborted) setResult(data)
      } else {
        // A lost response must not cause a retry to append a second submission.
        if (
          pending.current?.code !== code ||
          pending.current.student !== identity ||
          pending.current.language !== selected
        ) {
          pending.current = {
            code,
            student: identity,
            language: selected,
            request_id: crypto.randomUUID(),
          }
        }
        const data = await send<Submission>(pending.current)
        if (!controller.signal.aborted) {
          pending.current = null
          setRecord(data)
          bump((v) => v + 1)
          refresh()
        }
      }
    } catch (e) {
      if (controller.signal.aborted) return
      setError(
        e instanceof Error && !(e instanceof TypeError)
          ? e.message
          : action === 'submit'
            ? '未收到评测结果，请先查看提交记录或重试。'
            : '无法连接判题服务，请重试。',
      )
    } finally {
      if (!controller.signal.aborted) setBusy(null)
      request.current = null
    }
  }

  function confirmIdentity() {
    const value = name.trim()
    if (draft.conflict) {
      setDialog(null)
      return
    }
    if (!value || /[\s\x00-\x1f\x7f]/.test(value) || value.length > 32) {
      setNameError('请输入 1 至 32 个字符，不能包含空格。')
      return
    }
    if (dialog === 'submit' && !student) {
      const latest = local(draftKey(q, value, language).key)
      if (latest && latest !== previous && latest !== draft.code) {
        setNameError('另一页面已更新该编号的草稿。请确认是否覆盖。')
        return
      }
    }
    identify(value, dialog === 'submit')
    setDialog(null)
    if (dialog === 'submit') void execute('submit', value)
  }

  function left(page: 'text' | 'history') {
    setTab(page)
    setMobileAnswer(false)
    setFull(false)
  }

  const submitted = record && (
    <Submitted entry={record} program={program} view={() => left('history')} />
  )
  const waiting = busy && (
    <div className="oj-wait" role="status">
      <Spin size="small" />
      {busy === 'submit' ? '正在评测…' : '正在运行…'}
    </div>
  )
  const failure = error && (
    <Alert
      showIcon
      type="error"
      title={error}
      action={
        error.includes('刷新') && (
          <Button size="small" onClick={() => location.reload()}>
            刷新
          </Button>
        )
      }
    />
  )
  const textTab = (
    <button aria-pressed={tab === 'text'} onClick={() => left('text')}>
      <FileText size={16} />
      题目描述
    </button>
  )
  const historyTab = (
    <button aria-pressed={tab === 'history'} onClick={() => left('history')}>
      <History size={16} />
      提交记录
    </button>
  )
  return (
    <div
      className={'oj-root' + (full ? ' oj-full' : '') + (mobileAnswer ? ' oj-answering' : '')}
      style={{ '--oj-left': width + '%', '--oj-top': height + '%' } as CSSProperties}
      onKeyDownCapture={(event) => {
        if (event.key === 'Escape' && full && !dialog && restore === undefined) setFull(false)
        if (
          event.key !== 'Enter' ||
          !(event.ctrlKey || event.metaKey) ||
          event.nativeEvent.isComposing ||
          dialog ||
          restore !== undefined ||
          busy ||
          !readCode().trim()
        )
          return
        event.preventDefault()
        event.stopPropagation()
        if (event.shiftKey || !program) openIdentity('submit')
        else void execute('run')
      }}
    >
      <header className="oj-head">
        <button
          className="oj-back"
          aria-label="返回题目详情"
          onClick={() => nav('item/' + encodeURIComponent(q.id))}
        >
          <ArrowLeft size={18} />
          <span>题目详情</span>
        </button>
        <span className="oj-head-title">
          {q.id}
          <span>{q.title}</span>
        </span>
        <button
          className="oj-user"
          disabled={!!busy || draft.conflict}
          title={student ? '切换学生编号' : '设置学生编号'}
          aria-label={student ? '学生编号 ' + student : '学生编号'}
          onClick={() => openIdentity('switch')}
        >
          <UserRound size={16} />
          <span>{student || '学生编号'}</span>
          <ChevronDown size={14} />
        </button>
        {program && (
          <Tooltip title={unavailable || '运行当前用例（Ctrl + Enter）'}>
            <Button
              className="oj-run"
              aria-label="运行代码"
              icon={<Play size={15} />}
              loading={busy === 'run'}
              disabled={!!busy || !runnable || !draft.code.trim()}
              onClick={() => void execute('run')}
            >
              <span>
                运行<span className="oj-long">代码</span>
              </span>
            </Button>
          </Tooltip>
        )}
        <Tooltip
          title={unavailable || (q.gradable ? '提交答案（Ctrl + Shift + Enter）' : q.reason)}
        >
          <Button
            type="primary"
            aria-label="提交答案"
            icon={<Send size={15} />}
            loading={busy === 'submit'}
            disabled={!!busy || draft.conflict || !runnable || !draft.code.trim() || !q.gradable}
            onClick={() => openIdentity('submit')}
          >
            <span>
              提交<span className="oj-long">答案</span>
            </span>
          </Button>
        </Tooltip>
      </header>
      <nav className="oj-bar oj-tabs oj-mobile-tabs" aria-label="作答导航">
        <button aria-pressed={!mobileAnswer && tab === 'text'} onClick={() => left('text')}>
          题目描述
        </button>
        <button aria-pressed={mobileAnswer} onClick={() => setMobileAnswer(true)}>
          作答
        </button>
        <button aria-pressed={!mobileAnswer && tab === 'history'} onClick={() => left('history')}>
          提交记录
        </button>
      </nav>
      <div className="oj-work">
        <section className="oj-left" aria-label="题目与记录">
          <nav className="oj-bar oj-tabs">
            {textTab}
            {historyTab}
          </nav>
          <div className="oj-scroll" hidden={tab !== 'text'}>
            <Problem q={q} />
          </div>
          {tab === 'history' && (
            <div className="oj-scroll">
              <Attempts
                id={q.id}
                student={student}
                program={program}
                revision={revision}
                load={load}
                switchStudent={() => openIdentity('switch')}
                busy={lockDraft}
              />
            </div>
          )}
        </section>

        <Divider value={width} change={setWidth} />
        <section
          className={'oj-right' + (program ? '' : ' oj-calc') + (collapsed ? ' oj-fold' : '')}
          aria-label="作答区"
        >
          <div className="oj-source">
            <div className="oj-bar oj-language">
              {program ? (
                <>
                  <label className="oj-picker">
                    <select
                      aria-label="编程语言"
                      value={language}
                      disabled={lockDraft}
                      title={runtime ? [runtime.name, runtime.version].join(' ') : unavailable}
                      onChange={(e) => switchLanguage(e.target.value as Language)}
                    >
                      {languageIds.map((id) => (
                        <option key={id} value={id}>
                          {labels[id]}
                        </option>
                      ))}
                    </select>
                    <ChevronDown size={14} />
                  </label>
                  <button
                    className="oj-template"
                    aria-label="插入代码模板"
                    disabled={lockDraft}
                    onClick={() => load(templates[language])}
                  >
                    代码模板
                  </button>
                </>
              ) : (
                <>
                  <FileText size={16} />
                  我的答案
                </>
              )}
              <small>
                {draft.conflict
                  ? '草稿冲突'
                  : draft.failed
                    ? '草稿未保存'
                    : draft.code && draft.saved === draft.code
                      ? '已保存到本机'
                      : ''}
              </small>
              <Popconfirm
                key={draft.key}
                title={program ? '清空 ' + labels[language] + ' 草稿？' : '清空本题草稿？'}
                okText="清空"
                cancelText="取消"
                onConfirm={() => edit('')}
                disabled={lockDraft || !draft.code}
              >
                <button
                  className="oj-icon"
                  aria-label="清空草稿"
                  title="清空草稿"
                  disabled={lockDraft || !draft.code}
                >
                  <RotateCcw size={16} />
                </button>
              </Popconfirm>
              <button
                className="oj-icon oj-expand"
                aria-label={full ? '显示题目' : '展开作答区'}
                title={full ? '显示题目' : '展开作答区'}
                onClick={() => setFull((v) => !v)}
              >
                {full ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
              </button>
            </div>
            {draft.conflict ? (
              <div className="oj-notice" role="alert">
                另一个页面修改了这份草稿。
                <button
                  className="link"
                  disabled={!!busy}
                  onClick={() => {
                    select(student, language)
                    clearReport()
                  }}
                >
                  载入另一份
                </button>
                <button className="link" disabled={!!busy} onClick={() => change(draft.code, true)}>
                  保留本页
                </button>
              </div>
            ) : draft.failed ? (
              <div className="oj-notice" role="alert">
                无法保存到本机，离开前请复制备份。
              </div>
            ) : draft.old ? (
              <div className="oj-notice">
                题目已更新。
                <button className="link" disabled={!!busy} onClick={() => load(draft.old!)}>
                  载入旧版草稿
                </button>
              </div>
            ) : null}
            {notice && <div className="oj-notice">{notice}</div>}
            {program ? (
              <Suspense
                fallback={
                  <div className="oj-wait">
                    <Spin size="small" />
                    加载编辑器…
                  </div>
                }
              >
                <CodeEditor
                  key={draft.key}
                  language={language}
                  label={labels[language]}
                  diagnostics={diagnostics}
                  value={draft.code}
                  onChange={edit}
                  readOnly={!!busy}
                />
              </Suspense>
            ) : (
              <div className="oj-answer">
                <Input.TextArea
                  aria-label="计算题答案"
                  value={draft.code}
                  onChange={(e) => edit(e.target.value)}
                  placeholder="按题目要求填写最终答案"
                  readOnly={!!busy}
                  rows={5}
                />
                {waiting || failure || submitted}
              </div>
            )}
          </div>
          {program && (
            <>
              {!collapsed && <Divider rows value={height} change={setHeight} />}
              <div className="oj-console">
                <div className="oj-bar oj-tabs">
                  <button
                    aria-pressed={!showReport}
                    onClick={() => {
                      report(false)
                      collapse(false)
                    }}
                  >
                    <Terminal size={16} />
                    测试用例
                  </button>
                  <button
                    aria-pressed={showReport}
                    onClick={() => {
                      report(true)
                      collapse(false)
                    }}
                  >
                    {record || busy === 'submit' ? '提交结果' : '运行结果'}
                  </button>
                  <button
                    className="oj-icon"
                    aria-label={collapsed ? '展开控制台' : '收起控制台'}
                    onClick={() => collapse((v) => !v)}
                  >
                    {collapsed ? <ChevronUp size={17} /> : <ChevronDown size={17} />}
                  </button>
                </div>
                {!collapsed && (
                  <div className="oj-scroll oj-console-body">
                    {showReport ? (
                      waiting ||
                      failure ||
                      submitted ||
                      (result ? (
                        <RunResult result={result} sample={sample} />
                      ) : (
                        <small>选择测试用例后运行代码，即可查看输出。</small>
                      ))
                    ) : (
                      <>
                        <div className="oj-samples">
                          {q.samples.map((_, i) => (
                            <button
                              key={i}
                              aria-pressed={sample === i}
                              disabled={!!busy}
                              onClick={() => {
                                if (i !== sample) {
                                  pick(i)
                                  clearReport()
                                }
                              }}
                            >
                              样例 {i + 1}
                            </button>
                          ))}
                          <button
                            aria-pressed={sample === -1}
                            disabled={!!busy}
                            onClick={() => {
                              if (sample !== -1) {
                                pick(-1)
                                clearReport()
                              }
                            }}
                          >
                            自定义输入
                          </button>
                        </div>
                        {current ? (
                          <div className="oj-case-grid">
                            <div>
                              <small>输入</small>
                              <pre>{current.input || '（空）'}</pre>
                            </div>
                            <div>
                              <small>预期输出</small>
                              <pre>{current.output}</pre>
                            </div>
                          </div>
                        ) : (
                          <Input.TextArea
                            aria-label="自定义输入"
                            rows={4}
                            value={custom}
                            readOnly={!!busy}
                            placeholder="按题目格式输入测试数据"
                            onChange={(e) => {
                              setCustom(e.target.value)
                              clearReport()
                            }}
                          />
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>
            </>
          )}
        </section>
      </div>

      <Modal
        open={!!dialog}
        width={405}
        title={dialog === 'submit' ? '提交答案' : '学生编号'}
        okText={dialog === 'submit' ? '确认提交' : '切换身份'}
        cancelText="取消"
        onOk={confirmIdentity}
        onCancel={() => setDialog(null)}
      >
        <div className="oj-identity">
          {dialog === 'submit' && student ? (
            <p>
              使用学生编号 <strong>{student}</strong> 提交 {q.id} 的答案？
            </p>
          ) : (
            <Input
              maxLength={32}
              aria-label="匿名学生编号"
              placeholder="请输入匿名学生编号"
              value={name}
              status={nameError ? 'error' : undefined}
              onChange={(e) => {
                setName(e.target.value)
                setNameError('')
              }}
              onPressEnter={(e) => {
                if (!e.nativeEvent.isComposing) confirmIdentity()
              }}
            />
          )}
          {nameError && (
            <div className="error" role="alert">
              {nameError}
            </div>
          )}
          {dialog === 'submit' ? (
            <small>
              每个编号在本题的首次正式作答计入标定。再次提交只保存记录，已有导入成绩不变。
            </small>
          ) : (
            <small>同一编号可以查看本题的历次提交。请使用匿名编号，勿填写姓名或手机号。</small>
          )}
          {previous && previous !== draft.code && (
            <div className="error">提交将替换这个编号在本机的另一份草稿。</div>
          )}
          {dialog === 'switch' && student && (
            <button
              className="link"
              onClick={() => {
                identify('')
                setDialog(null)
              }}
            >
              退出当前编号
            </button>
          )}
        </div>
      </Modal>
      <Modal
        title={
          program && restore ? '替换 ' + labels[restore.language] + ' 草稿？' : '替换当前草稿？'
        }
        open={restore !== undefined}
        okText="替换"
        cancelText="取消"
        onCancel={() => setRestore(undefined)}
        onOk={() => apply(restore!)}
      >
        载入后将覆盖{program && restore ? '本题的 ' + labels[restore.language] + ' ' : '当前'}
        草稿，提交记录不受影响。
      </Modal>
    </div>
  )
}
