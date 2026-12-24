import { useState, useEffect, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { App as AntApp, Alert, ConfigProvider, Button, Drawer } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import {
  BookOpen,
  ChevronRight,
  ChartNoAxesCombined,
  ClipboardList,
  FlaskConical,
  PanelLeftOpen,
  LibraryBig,
} from 'lucide-react'
import { Meta, Pending, api } from './common'
import { Library, ItemView, Setup } from './Library'
import { RunView, RunList, Blind } from './Runs'
import './style.css'
const Calibration = lazy(() => import('./Calibration'))
const Solve = lazy(() => import('./Solve'))

const pages = [
  ['library', '题库管理', LibraryBig],
  ['history', '增强记录', ClipboardList],
  ['compare', '对比实验', FlaskConical],
  ['calibrate', '作答标定', ChartNoAxesCombined],
] as const

function useBankMeta(version: number) {
  const [state, set] = useState<{ data?: Meta; error?: string }>({})
  useEffect(() => {
    let request: AbortController | undefined
    async function read() {
      request?.abort()
      request = new AbortController()
      const { signal } = request
      try {
        const data = await api<Meta>('meta', undefined, undefined, signal)
        if (!signal.aborted) set({ data })
      } catch {
        if (signal.aborted) return
        // Keep the editor mounted on a temporary disconnect, but never show stale status.
        set(({ data }) => ({
          data: data && { ...data, model: { ...data.model, available: false } },
          error: '暂时无法连接题库，请稍后刷新。',
        }))
      }
    }
    const resume = () => {
      if (!document.hidden) void read()
    }
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) resume()
    }
    void read()
    window.addEventListener('focus', resume)
    window.addEventListener('pageshow', restore)
    document.addEventListener('visibilitychange', resume)
    return () => {
      request?.abort()
      window.removeEventListener('focus', resume)
      window.removeEventListener('pageshow', restore)
      document.removeEventListener('visibilitychange', resume)
    }
  }, [version])
  return state
}

const entry = new URL(import.meta.url).pathname
function UpdateNotice() {
  return (
    <Alert
      type="info"
      title="页面已更新，请保存当前编辑后刷新。"
      action={
        <Button size="small" onClick={() => location.reload()}>
          加载新版
        </Button>
      }
    />
  )
}

function currentPath() {
  return location.hash.slice(1) || 'library'
}

function BankApp() {
  const [path, setPath] = useState(currentPath)
  const [drawer, setDrawer] = useState(false)
  const [version, bump] = useState(0)
  const refresh = () => bump((v) => v + 1)
  const { data: m, error } = useBankMeta(version)
  const [expanded, expand] = useState<string[]>([])
  const [base, id, back] = path.split('/')
  const [section, query] = base.split('?')
  const params = new URLSearchParams(query)
  const skill = params.get('skill') || ''
  const nav = (route: string) => {
    setDrawer(false)
    location.hash = route
  }
  const openItem = (id: string) => nav('item/' + id)
  useEffect(() => {
    const hash = () => {
      setPath(currentPath())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', hash)
    return () => window.removeEventListener('hashchange', hash)
  }, [])
  useEffect(() => {
    if (path === 'environment') {
      history.replaceState(null, '', location.pathname + '#library')
      setPath('library')
    }
  }, [path])
  useEffect(() => {
    if (m && skill) {
      const t = m.tree.find((t) => t.children.some((c) => c.name === skill))
      if (t) expand((old) => (old.includes(t.name) ? old : [...old, t.name]))
    }
  }, [m, skill])
  if (!m) return <Pending error={error} />
  if (section === 'solve' && id)
    return (
      <Suspense fallback={<Pending />}>
        <Solve key={id} id={id} nav={nav} refresh={refresh} />
      </Suspense>
    )
  const updated = entry.startsWith('/assets/') && m.web_entry && m.web_entry !== entry
  const here = ['item', 'setup'].includes(section)
    ? 'library'
    : section === 'run'
      ? back || 'history'
      : section === 'blind'
        ? 'compare'
        : section
  const sidebar = (
    <>
      <nav>
        {pages.map(([key, label, Icon]) => (
          <button key={key} className={here === key ? 'current' : ''} onClick={() => nav(key)}>
            <Icon size={18} />
            {label}
          </button>
        ))}
      </nav>
      <div className="directory">
        <div className="nav-caption">
          <BookOpen size={15} />
          知识点目录
        </div>
        <div className="scroll-tree">
          {m.tree.map((t) => (
            <div key={t.name}>
              <button
                className="branch"
                aria-expanded={expanded.includes(t.name)}
                onClick={() =>
                  expand((v) =>
                    v.includes(t.name) ? v.filter((n) => n !== t.name) : [...v, t.name],
                  )
                }
              >
                <ChevronRight size={14} />
                {t.name}
                <span>{t.count}</span>
              </button>
              {expanded.includes(t.name) &&
                t.children.map((c) => (
                  <button
                    className={skill === c.name ? 'leaf selected' : 'leaf'}
                    key={c.name}
                    onClick={() => nav('library?skill=' + encodeURIComponent(c.name))}
                  >
                    {c.name}
                    <span>{c.count}</span>
                  </button>
                ))}
            </div>
          ))}
        </div>
      </div>
    </>
  )
  const props = { nav, meta: m, refresh, version }
  return (
    <div className="shell">
      <aside className="side">{sidebar}</aside>
      <Drawer
        open={drawer}
        onClose={() => setDrawer(false)}
        placement="left"
        size={255}
        closable={false}
        styles={{ body: { padding: 0 } }}
      >
        <div className="side mobile-side">{sidebar}</div>
      </Drawer>
      <main>
        {updated && <UpdateNotice />}
        <button
          className="nav-toggle"
          onClick={() => setDrawer(true)}
          aria-label="打开导航"
          aria-expanded={drawer}
        >
          <PanelLeftOpen size={21} />
        </button>
        <Suspense fallback={<Pending />}>
          {section === 'calibrate' ? (
            <Calibration refresh={refresh} openItem={openItem} />
          ) : section === 'item' ? (
            <ItemView key={path} id={id} grading={back === 'grading'} {...props} />
          ) : section === 'setup' ? (
            <Setup key={path} id={id} compare={back === 'compare'} {...props} />
          ) : section === 'history' || section === 'compare' ? (
            <RunList key={section} compare={section === 'compare'} nav={nav} />
          ) : section === 'run' ? (
            <RunView key={id} id={id} {...props} />
          ) : section === 'blind' ? (
            <Blind nav={nav} />
          ) : (
            <Library {...props} query={query || ''} />
          )}
        </Suspense>
      </main>
    </div>
  )
}
createRoot(document.getElementById('root')!).render(
  <ConfigProvider
    locale={zhCN}
    theme={{
      token: {
        colorPrimary: '#345bd6',
        colorText: '#1b293f',
        colorTextSecondary: '#63738a',
        colorBorder: '#d6dce6',
        colorBgLayout: '#f7f8fb',
        colorLink: '#345bd6',
        borderRadius: 4,
        controlHeight: 36,
        fontSize: 14,
        fontFamily: 'Inter, "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif',
      },
      components: {
        Button: { primaryShadow: 'none', defaultShadow: 'none' },
        Modal: { borderRadiusLG: 8 },
      },
    }}
  >
    <AntApp>
      <BankApp />
    </AntApp>
  </ConfigProvider>,
)
