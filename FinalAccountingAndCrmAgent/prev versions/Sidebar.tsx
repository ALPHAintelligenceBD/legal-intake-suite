'use client'

import { motion } from 'framer-motion'
import { useSidebar } from '@/lib/hooks/useSidebar'
import { useTheme } from '@/lib/hooks/useTheme'
import { useState } from 'react'
import SmartToyIcon from '@mui/icons-material/SmartToy'
import SearchIcon from '@mui/icons-material/Search'
import DifferenceIcon from '@mui/icons-material/Difference'
import PaymentsIcon from '@mui/icons-material/Payments'
import DarkModeIcon from '@mui/icons-material/DarkMode'
import LightModeIcon from '@mui/icons-material/LightMode'
import BalanceIcon from '@mui/icons-material/Balance'
import CloseIcon from '@mui/icons-material/Close'
import LoginIcon from '@mui/icons-material/Login'
import LogoutIcon from '@mui/icons-material/Logout'
import PersonIcon from '@mui/icons-material/Person'
import { useAuth } from '@/lib/hooks/useAuth'
import AuthModal from '@/components/auth/AuthModal'

type View = 'ai-assistant' | 'semantic-search' | 'doc-similarity' | 'billable-hours'

interface SidebarProps {
    activeView: View
    onViewChange: (view: View) => void
    onMobileClose?: () => void
    isMobileOpen?: boolean
}

export default function Sidebar({ activeView, onViewChange, onMobileClose, isMobileOpen }: SidebarProps) {
    const { isExpanded, toggle } = useSidebar()
    const { isDark, toggle: toggleTheme } = useTheme()
    const { user, isAuthenticated, logout, isLoading: authLoading } = useAuth()
    const [showAuthModal, setShowAuthModal] = useState(false)

    const navItems = [
        { id: 'ai-assistant' as View, icon: SmartToyIcon, label: 'AI Assistant' },
        { id: 'semantic-search' as View, icon: SearchIcon, label: 'Law Search' },
        { id: 'doc-similarity' as View, icon: DifferenceIcon, label: 'Doc Similarity' },
        { id: 'billable-hours' as View, icon: PaymentsIcon, label: 'Billable Hours' },
    ]

    return (
        <motion.aside
            animate={{ width: isExpanded ? 280 : 72 }}
            transition={{ duration: 0.3, ease: [0.4, 0, 0.2, 1] }}
            className="h-full flex flex-col border-r"
            style={{
                backgroundColor: isDark ? '#1A1825' : '#2D2A54',
                borderColor: isDark ? '#374151' : 'rgba(255,255,255,0.1)',
            }}
        >
            {/* Logo Section */}
            <div
                className="h-20 flex items-center border-b"
                style={{
                    borderColor: 'rgba(255,255,255,0.05)',
                    backgroundColor: 'rgba(255,255,255,0.05)',
                    backdropFilter: 'blur(10px)',
                }}
            >
                <div className="flex items-center justify-between gap-3 px-4 w-full">
                    <button
                        onClick={toggle}
                        className="flex items-center gap-3 hover:opacity-80 transition-opacity"
                    >
                        <div
                            className="w-9 h-9 rounded-xl flex items-center justify-center shadow-lg"
                            style={{
                                background: 'linear-gradient(135deg, #5B50E8 0%, #7B68EE 100%)',
                                boxShadow: '0 4px 12px rgba(91, 80, 232, 0.3)',
                            }}
                        >
                            <BalanceIcon className="text-white" style={{ fontSize: 20 }} />
                        </div>
                        {isExpanded && (
                            <motion.span
                                initial={{ opacity: 0, x: -10 }}
                                animate={{ opacity: 1, x: 0 }}
                                exit={{ opacity: 0, x: -10 }}
                                className="text-2xl font-serif font-semibold text-white tracking-wide"
                            >
                                LexAI
                            </motion.span>
                        )}
                    </button>

                    {/* Mobile close button - only visible on mobile */}
                    {onMobileClose && (
                        <button
                            onClick={onMobileClose}
                            className="md:hidden p-2 rounded-lg hover:bg-white/10 transition-colors"
                            style={{ color: '#FFFFFF' }}
                        >
                            <CloseIcon style={{ fontSize: 20 }} />
                        </button>
                    )}
                </div>
            </div>

            {/* Navigation Buttons */}
            <div className="flex-1 py-8 flex flex-col gap-1.5 px-3 overflow-y-auto">
                {navItems.map((item) => {
                    const Icon = item.icon
                    const isActive = activeView === item.id

                    return (
                        <button
                            key={item.id}
                            onClick={() => onViewChange(item.id)}
                            className="relative flex items-center gap-4 p-3 rounded-xl transition-all duration-300 group"
                            style={{
                                backgroundColor: isActive ? '#5B50E8' : 'transparent',
                                color: isActive ? '#FFFFFF' : (isDark ? '#6B7280' : '#9CA3AF'),
                            }}
                        >
                            {/* Active background */}
                            {isActive && (
                                <motion.div
                                    layoutId="activeBackground"
                                    className="absolute inset-0 rounded-xl"
                                    style={{ backgroundColor: '#5B50E8' }}
                                    transition={{ duration: 0.3, ease: [0.4, 0, 0.2, 1] }}
                                />
                            )}

                            {/* Icon */}
                            <Icon
                                className="relative z-10 transition-colors"
                                style={{
                                    fontSize: 24,
                                    color: isActive ? '#FFFFFF' : (isDark ? '#6B7280' : '#9CA3AF'),
                                }}
                            />

                            {/* Label */}
                            {isExpanded && (
                                <motion.span
                                    initial={{ opacity: 0 }}
                                    animate={{ opacity: 1 }}
                                    className="relative z-10 text-sm font-medium transition-colors"
                                    style={{
                                        color: isActive ? '#FFFFFF' : (isDark ? '#6B7280' : '#9CA3AF'),
                                    }}
                                >
                                    {item.label}
                                </motion.span>
                            )}
                        </button>
                    )
                })}
            </div>

            {/* Bottom Controls */}
            <div
                className="p-4 border-t"
                style={{
                    backgroundColor: 'rgba(0,0,0,0.2)',
                    borderColor: 'rgba(255,255,255,0.05)',
                    backdropFilter: 'blur(10px)',
                }}
            >
                {/* Night Mode Toggle */}
                <button
                    onClick={toggleTheme}
                    className="flex items-center gap-3 p-2.5 rounded-lg transition-all group w-full mb-4"
                    style={{
                        color: isDark ? '#6B7280' : '#9CA3AF',
                    }}
                >
                    {isDark ? (
                        <LightModeIcon style={{ fontSize: 20 }} className="group-hover:scale-110 transition-transform" />
                    ) : (
                        <DarkModeIcon style={{ fontSize: 20 }} className="group-hover:scale-110 transition-transform" />
                    )}
                    {isExpanded && (
                        <span className="text-xs font-medium tracking-wide">Night Mode</span>
                    )}
                </button>

                {/* User Profile / Auth */}
                {isAuthenticated && user ? (
                    <div className="flex items-center gap-3 p-2 rounded-lg" style={{ backgroundColor: 'rgba(255,255,255,0.05)' }}>
                        <div
                            className="w-9 h-9 rounded-full flex items-center justify-center shrink-0"
                            style={{ backgroundColor: '#5B50E8' }}
                        >
                            <PersonIcon style={{ fontSize: 18, color: '#FFFFFF' }} />
                        </div>
                        {isExpanded && (
                            <div className="flex-1 min-w-0">
                                <p className="text-sm font-medium text-white truncate">
                                    {user.full_name || user.email.split('@')[0]}
                                </p>
                                <p className="text-xs truncate" style={{ color: '#9CA3AF' }}>
                                    {user.email}
                                </p>
                            </div>
                        )}
                        {isExpanded && (
                            <button
                                onClick={logout}
                                className="p-1.5 rounded-lg hover:bg-white/10 transition-colors"
                                title="Logout"
                            >
                                <LogoutIcon style={{ fontSize: 18, color: '#9CA3AF' }} />
                            </button>
                        )}
                    </div>
                ) : (
                    <button
                        onClick={() => setShowAuthModal(true)}
                        className="flex items-center gap-3 p-2.5 rounded-lg transition-all w-full hover:bg-white/10"
                        style={{ color: '#9CA3AF' }}
                    >
                        <LoginIcon style={{ fontSize: 20 }} />
                        {isExpanded && (
                            <span className="text-sm font-medium">Sign In</span>
                        )}
                    </button>
                )}
            </div>

            {/* Auth Modal */}
            <AuthModal isOpen={showAuthModal} onClose={() => setShowAuthModal(false)} />
        </motion.aside>
    )
}
