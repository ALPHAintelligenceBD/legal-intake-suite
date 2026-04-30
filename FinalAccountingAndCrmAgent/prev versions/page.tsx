'use client'

import { useState, useEffect } from 'react'
import Sidebar from '@/components/layout/Sidebar'
import ContextPanel from '@/components/layout/ContextPanel'
import AIAssistantView from '@/components/views/AIAssistantView'
import SemanticSearchView from '@/components/views/SemanticSearchView'
import DocSimilarityView from '@/components/views/DocSimilarityView'
import BillableHoursView from '@/components/views/BillableHoursView'
import { useTheme } from '@/lib/hooks/useTheme'
import { AuthProvider } from '@/lib/hooks/useAuth'
import MenuIcon from '@mui/icons-material/Menu'
import DescriptionIcon from '@mui/icons-material/Description'

type View = 'ai-assistant' | 'semantic-search' | 'doc-similarity' | 'billable-hours'

export default function LexAIPage() {
  const { isDark, setTheme } = useTheme()
  const [activeView, setActiveView] = useState<View>('ai-assistant')
  const [isMounted, setIsMounted] = useState(false)
  const [contextPanelOpen, setContextPanelOpen] = useState(true)

  // Mobile-specific state
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [mobileContextOpen, setMobileContextOpen] = useState(false)

  // Initialize theme from localStorage
  useEffect(() => {
    setIsMounted(true)
    const savedDarkMode = localStorage.getItem('lexai-theme')
    if (savedDarkMode) {
      const parsed = JSON.parse(savedDarkMode)
      setTheme(parsed.state.isDark)
    }
  }, [setTheme])

  // Update document class when theme changes
  useEffect(() => {
    if (isDark) {
      document.documentElement.classList.add('dark')
    } else {
      document.documentElement.classList.remove('dark')
    }
  }, [isDark])

  // Close mobile panels when view changes
  const handleViewChange = (view: View) => {
    setActiveView(view)
    setMobileMenuOpen(false)
  }

  // Prevent hydration mismatch
  if (!isMounted) {
    return null
  }

  const renderView = () => {
    switch (activeView) {
      case 'ai-assistant':
        return <AIAssistantView />
      case 'semantic-search':
        return <SemanticSearchView />
      case 'doc-similarity':
        return <DocSimilarityView />
      case 'billable-hours':
        return <BillableHoursView />
      default:
        return <AIAssistantView />
    }
  }

  return (
    <AuthProvider>
      <div
        className="flex h-screen overflow-hidden transition-colors duration-500"
        style={{ backgroundColor: isDark ? '#0F1419' : '#F8F9FA' }}
      >
        {/* Mobile Header - only visible on mobile */}
        <div
          className="fixed top-0 left-0 right-0 h-14 flex md:hidden items-center justify-between px-4 z-40 border-b"
          style={{
            backgroundColor: isDark ? '#1A1825' : '#2D2A54',
            borderColor: isDark ? '#374151' : 'rgba(255,255,255,0.1)'
          }}
        >
          <button
            onClick={() => setMobileMenuOpen(true)}
            className="p-2 rounded-lg"
            style={{ color: '#FFFFFF' }}
          >
            <MenuIcon style={{ fontSize: 24 }} />
          </button>
          <span className="text-white font-serif font-semibold text-lg">LexAI</span>
          <button
            onClick={() => setMobileContextOpen(true)}
            className="p-2 rounded-lg"
            style={{ color: '#FFFFFF' }}
          >
            <DescriptionIcon style={{ fontSize: 24 }} />
          </button>
        </div>

        {/* Mobile Overlay Backdrop */}
        {(mobileMenuOpen || mobileContextOpen) && (
          <div
            className="fixed inset-0 bg-black/50 z-40 md:hidden"
            onClick={() => { setMobileMenuOpen(false); setMobileContextOpen(false); }}
          />
        )}

        {/* Left Sidebar - hidden on mobile unless menu open */}
        <div className={`
        ${mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'}
        md:translate-x-0 fixed md:relative z-50 md:z-auto
        transition-transform duration-300 ease-in-out
        h-full
      `}>
          <Sidebar
            activeView={activeView}
            onViewChange={handleViewChange}
            onMobileClose={() => setMobileMenuOpen(false)}
            isMobileOpen={mobileMenuOpen}
          />
        </div>

        {/* Main Content - add top padding on mobile for header */}
        <main className="flex-1 flex flex-col min-w-0 transition-colors duration-500 pt-14 md:pt-0">
          {renderView()}
        </main>

        {/* Right Context Panel - hidden on mobile unless context open */}
        <div className={`
        ${mobileContextOpen ? 'translate-x-0' : 'translate-x-full'}
        md:translate-x-0 fixed md:relative right-0 z-50 md:z-auto
        transition-transform duration-300 ease-in-out
        h-full
      `}>
          <ContextPanel
            isOpen={contextPanelOpen}
            onToggle={() => setContextPanelOpen(!contextPanelOpen)}
            onMobileClose={() => setMobileContextOpen(false)}
            isMobileOpen={mobileContextOpen}
          />
        </div>
      </div>
    </AuthProvider>
  )
}

