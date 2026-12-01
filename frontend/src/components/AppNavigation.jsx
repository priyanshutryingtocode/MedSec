import { NAV_ITEMS, NavIcon, ThemeToggle } from './ClinicComponents.jsx'

function Brand({ onNavigate }) {
  return <a className="wordmark sidebar-brand" href="#overview" onClick={(event) => onNavigate(event, 'overview')} aria-label="MedSec AI overview"><span className="wordmark-symbol" aria-hidden="true"><i /><i /><i /></span><span>MedSec <b>AI</b></span></a>
}

export function Sidebar({ activeView, onNavigate, isCalling, dataState, statusLabel }) {
  return (
    <aside className="sidebar">
      <Brand onNavigate={onNavigate} />
      <div className="workspace-switcher"><span className="workspace-mark">MS</span><span><strong>Your Dashboard</strong></span><span className="switcher-chevron" aria-hidden="true"></span></div>
      <p className="sidebar-label">WORKSPACE</p>
      <nav className="side-nav" aria-label="Main navigation">{NAV_ITEMS.map((item) => (
        <a key={item.id} href={`#${item.id}`} onClick={(event) => onNavigate(event, item.id)} className={activeView === item.id ? 'is-active' : ''} aria-current={activeView === item.id ? 'page' : undefined}>
          <NavIcon name={item.icon} /><span>{item.label}</span>{item.id === 'voice' && isCalling && <i className="nav-live-dot" aria-label="Call in progress" />}
        </a>
      ))}</nav>
      <div className="sidebar-bottom">
        <div className={`sidebar-status ${dataState}`}><i /><span><small>{dataState === 'ready' ? 'Backend connected' : dataState === 'error' ? 'Check your connection' : 'Syncing clinic data'}</small></span></div>
        <p>MedSec AI <span>v0.1</span></p>
      </div>
    </aside>
  )
}

export function AppToolbar({ formattedToday, dataState, statusLabel, onRefresh, onStartCall, isCalling, callStatus, theme, onToggleTheme }) {
  return (
    <header className="app-toolbar">
      <span className="toolbar-date">{formattedToday}</span>
      <div className="toolbar-actions">
        <button className="toolbar-refresh" type="button" onClick={onRefresh} aria-label="Refresh clinic data" title="Refresh clinic data"><NavIcon name="refresh" /></button>
        <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        <button className="toolbar-call" type="button" onClick={onStartCall} disabled={isCalling || dataState !== 'ready'}><NavIcon name="voice" /><span>{isCalling ? callStatus : 'Start a call'}</span></button>
      </div>
    </header>
  )
}

export function MobileNavigation({ activeView, onNavigate }) {
  return <nav className="mobile-nav" aria-label="Main navigation">{NAV_ITEMS.map((item) => (
    <a key={item.id} href={`#${item.id}`} onClick={(event) => onNavigate(event, item.id)} className={activeView === item.id ? 'is-active' : ''} aria-current={activeView === item.id ? 'page' : undefined}>
      <NavIcon name={item.icon} /><span>{item.label}</span>
    </a>
  ))}</nav>
}
