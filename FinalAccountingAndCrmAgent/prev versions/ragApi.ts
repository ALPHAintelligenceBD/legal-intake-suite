import { SearchResponse } from '@/types'

// ============================================================================
// RAG API Service - Core RAG + Long-Term Context Integration
// ============================================================================
//
// This service handles all API calls to the SLSMAIN.py backend.
//
// ENDPOINTS COVERED:
// - /search          - RAG query with LLM response
// - /health          - Backend health check
// - /ingest          - Document ingestion to lawDB
// - /context/*       - Long-Term Context CRUD (Profile, Rules, Facts)
// - /checker/*       - Source Verification (NEW)
//
// ============================================================================

const BASE_URL = process.env.NEXT_PUBLIC_RAG_API_URL || 'http://localhost:8000'

// ============================================================================
// Type Definitions for Context API
// ============================================================================

/** User profile (Tier 1) */
export interface UserProfile {
  user_id: string
  role: string | null
  jurisdiction: string | null
  tone: string | null
  updated_at: string
}

/** Standing order / behavioral rule (Tier 2) */
export interface StandingOrder {
  id: number
  user_id: string
  rule_text: string
  created_at: string
}

/** Global fact chunk (Tier 3) */
export interface GlobalFact {
  id: string
  content: string
  source_type: 'text_input' | 'file'
  source_name: string
  timestamp: string
}

/** Context statistics */
export interface ContextStats {
  profile_configured: boolean
  profile: UserProfile | null
  standing_orders_count: number
  global_facts_chunks: number
}

// ============================================================================
// Type Definitions for Source Verification API
// ============================================================================

/** Context chunk for verification */
export interface ChunkContext {
  text: string
  metadata: Record<string, any>
  distance?: number
}

/** Request to verify sources */
export interface VerifyRequest {
  response_text: string
  contexts: ChunkContext[]
}

/** Chunk to highlight in source document */
export interface ChunkToHighlight {
  celex_id: string
  chunk_text: string
  title?: string
}

/** URL to fetch for verification */
export interface UrlToFetch {
  url: string
  celex_id: string
}

/** Response from /checker/verify */
export interface VerifyResponse {
  urls_to_fetch: UrlToFetch[]
  chunks_to_highlight: ChunkToHighlight[]
  citations_found: number
}

// ============================================================================
// RAG API Service Class
// ============================================================================

class RAGApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = BASE_URL
    console.log('RAG API Base URL:', this.baseUrl)
  }

  // ==========================================================================
  // Core RAG Endpoints
  // ==========================================================================

  /**
   * Search using RAG with optional user context
   * @param query - Search query
   * @param k - Number of results (default 64)
   * @param userId - User ID for context (optional, defaults to 'default_user' on backend)
   */
  async search(query: string, k: number = 64, userId?: string): Promise<SearchResponse> {
    try {
      console.log('Making search request to:', `${this.baseUrl}/search`)

      // Build request body - include user_id if provided
      const body: Record<string, any> = { query, k }
      if (userId) {
        body.user_id = userId
      }

      const response = await fetch(`${this.baseUrl}/search`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
        },
        body: JSON.stringify(body),
        mode: 'cors'
      })

      if (!response.ok) {
        const errorText = await response.text()
        console.error('Search error:', errorText)
        throw new Error(`Search failed: ${response.status}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Search request failed:', error)
      throw error
    }
  }

  async health(): Promise<any> {
    try {
      const response = await fetch(`${this.baseUrl}/health`, {
        method: 'GET',
        headers: { 'Accept': 'application/json' },
        mode: 'cors'
      })

      if (!response.ok) {
        throw new Error(`Health check failed: ${response.status}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Health request failed:', error)
      throw error
    }
  }

  async ingest(files: FileList): Promise<any> {
    try {
      const formData = new FormData()
      Array.from(files).forEach(file => formData.append('files', file))

      const response = await fetch(`${this.baseUrl}/ingest`, {
        method: 'POST',
        body: formData,
        mode: 'cors'
      })

      if (!response.ok) {
        const errorText = await response.text()
        throw new Error(`Ingestion failed: ${response.status} - ${errorText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Ingest request failed:', error)
      throw error
    }
  }

  // ==========================================================================
  // Source Verification Endpoints (NEW)
  // ==========================================================================

  /**
   * Verify source citations in an LLM response
   * Returns URLs to fetch and chunks to highlight
   * @param request - VerifyRequest with response_text and contexts
   */
  async verifySource(request: VerifyRequest): Promise<VerifyResponse> {
    try {
      console.log('[RAG API] Calling /checker/verify')

      const response = await fetch(`${this.baseUrl}/checker/verify`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
        },
        body: JSON.stringify(request),
        mode: 'cors'
      })

      if (!response.ok) {
        const errorText = await response.text()
        console.error('[RAG API] Verify error:', errorText)
        throw new Error(`Verify failed: ${response.status}`)
      }

      const result = await response.json()
      console.log('[RAG API] Verify response:', result)
      return result
    } catch (error) {
      console.error('[RAG API] Verify request failed:', error)
      throw error
    }
  }

  /**
   * Get checker module health
   */
  async checkerHealth(): Promise<any> {
    try {
      const response = await fetch(`${this.baseUrl}/checker/health`, {
        method: 'GET',
        headers: { 'Accept': 'application/json' },
        mode: 'cors'
      })

      if (!response.ok) {
        throw new Error(`Checker health failed: ${response.status}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Checker health failed:', error)
      throw error
    }
  }

  // ==========================================================================
  // ASR (Speech-to-Text) Endpoints
  // ==========================================================================

  /**
   * Transcribe audio to text using Whisper GPU
   * @param audioBlob - Audio blob from MediaRecorder (WebM, WAV, etc.)
   * @returns Transcribed text
   */
  async transcribeAudio(audioBlob: Blob): Promise<{ text: string; elapsed_ms: number }> {
    try {
      const formData = new FormData()
      formData.append('audio', audioBlob, 'recording.webm')

      console.log('Sending audio for transcription:', audioBlob.size, 'bytes')

      const response = await fetch(`${this.baseUrl}/asr/transcribe`, {
        method: 'POST',
        body: formData,
        mode: 'cors'
      })

      if (!response.ok) {
        const errorText = await response.text()
        throw new Error(`Transcription failed: ${response.status} - ${errorText}`)
      }

      const result = await response.json()
      console.log('Transcription result:', result.text)
      return result
    } catch (error) {
      console.error('Transcription request failed:', error)
      throw error
    }
  }

  /**
   * Get ASR service status
   */
  async getASRStatus(): Promise<{ available: boolean; model_loaded: boolean }> {
    try {
      const response = await fetch(`${this.baseUrl}/asr/status`, {
        method: 'GET',
        mode: 'cors'
      })
      return await response.json()
    } catch (error) {
      console.error('ASR status check failed:', error)
      return { available: false, model_loaded: false }
    }
  }

  // ==========================================================================
  // TIER 1: Profile Endpoints
  // ==========================================================================

  /**
   * Get user profile
   * @param userId - User identifier
   * @returns Profile or null if not set
   */
  async getProfile(userId: string): Promise<UserProfile | null> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/profile?user_id=${encodeURIComponent(userId)}`,
        { method: 'GET', mode: 'cors' }
      )

      if (!response.ok) {
        throw new Error(`Get profile failed: ${response.status}`)
      }

      const data = await response.json()
      return data.profile || null
    } catch (error) {
      console.error('Get profile failed:', error)
      throw error
    }
  }

  /**
   * Create or update user profile
   * @param userId - User identifier
   * @param profile - Profile fields to update (partial)
   */
  async upsertProfile(
    userId: string,
    profile: { role?: string; jurisdiction?: string; tone?: string }
  ): Promise<UserProfile> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/profile?user_id=${encodeURIComponent(userId)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(profile),
          mode: 'cors'
        }
      )

      if (!response.ok) {
        throw new Error(`Upsert profile failed: ${response.status}`)
      }

      const data = await response.json()
      return data.profile
    } catch (error) {
      console.error('Upsert profile failed:', error)
      throw error
    }
  }

  /**
   * Delete user profile (reset to empty)
   */
  async deleteProfile(userId: string): Promise<void> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/profile?user_id=${encodeURIComponent(userId)}`,
        { method: 'DELETE', mode: 'cors' }
      )

      if (!response.ok) {
        throw new Error(`Delete profile failed: ${response.status}`)
      }
    } catch (error) {
      console.error('Delete profile failed:', error)
      throw error
    }
  }

  // ==========================================================================
  // TIER 2: Standing Orders (Rules) Endpoints
  // ==========================================================================

  /**
   * Get all standing orders for a user
   */
  async getRules(userId: string): Promise<StandingOrder[]> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/rules?user_id=${encodeURIComponent(userId)}`,
        { method: 'GET', mode: 'cors' }
      )

      if (!response.ok) {
        throw new Error(`Get rules failed: ${response.status}`)
      }

      const data = await response.json()
      return data.rules || []
    } catch (error) {
      console.error('Get rules failed:', error)
      throw error
    }
  }

  /**
   * Add a new standing order
   */
  async addRule(userId: string, ruleText: string): Promise<StandingOrder> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/rules?user_id=${encodeURIComponent(userId)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ rule_text: ruleText }),
          mode: 'cors'
        }
      )

      if (!response.ok) {
        throw new Error(`Add rule failed: ${response.status}`)
      }

      const data = await response.json()
      return data.rule
    } catch (error) {
      console.error('Add rule failed:', error)
      throw error
    }
  }

  /**
   * Update an existing standing order
   */
  async updateRule(userId: string, ruleId: number, ruleText: string): Promise<StandingOrder> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/rules/${ruleId}?user_id=${encodeURIComponent(userId)}`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ rule_text: ruleText }),
          mode: 'cors'
        }
      )

      if (!response.ok) {
        throw new Error(`Update rule failed: ${response.status}`)
      }

      const data = await response.json()
      return data.rule
    } catch (error) {
      console.error('Update rule failed:', error)
      throw error
    }
  }

  /**
   * Delete a standing order
   */
  async deleteRule(userId: string, ruleId: number): Promise<void> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/rules/${ruleId}?user_id=${encodeURIComponent(userId)}`,
        { method: 'DELETE', mode: 'cors' }
      )

      if (!response.ok) {
        throw new Error(`Delete rule failed: ${response.status}`)
      }
    } catch (error) {
      console.error('Delete rule failed:', error)
      throw error
    }
  }

  // ==========================================================================
  // TIER 3: Global Facts Endpoints
  // ==========================================================================

  /**
   * Get all facts for a user
   */
  async getFacts(userId: string, limit: number = 100): Promise<GlobalFact[]> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/facts?user_id=${encodeURIComponent(userId)}&limit=${limit}`,
        { method: 'GET', mode: 'cors' }
      )

      if (!response.ok) {
        throw new Error(`Get facts failed: ${response.status}`)
      }

      const data = await response.json()
      return data.facts || []
    } catch (error) {
      console.error('Get facts failed:', error)
      throw error
    }
  }

  /**
   * Add a text note as a fact
   */
  async addFactText(userId: string, text: string, sourceName: string = 'manual_note'): Promise<any> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/facts/text?user_id=${encodeURIComponent(userId)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, source_name: sourceName }),
          mode: 'cors'
        }
      )

      if (!response.ok) {
        throw new Error(`Add fact text failed: ${response.status}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Add fact text failed:', error)
      throw error
    }
  }

  /**
   * Upload a file as fact(s)
   */
  async uploadFactFile(userId: string, file: File): Promise<any> {
    try {
      const formData = new FormData()
      formData.append('file', file)

      const response = await fetch(
        `${this.baseUrl}/context/facts/file?user_id=${encodeURIComponent(userId)}`,
        {
          method: 'POST',
          body: formData,
          mode: 'cors'
        }
      )

      if (!response.ok) {
        throw new Error(`Upload fact file failed: ${response.status}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Upload fact file failed:', error)
      throw error
    }
  }

  /**
   * Delete a fact chunk
   */
  async deleteFact(userId: string, chunkId: string): Promise<void> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/facts/${encodeURIComponent(chunkId)}?user_id=${encodeURIComponent(userId)}`,
        { method: 'DELETE', mode: 'cors' }
      )

      if (!response.ok) {
        throw new Error(`Delete fact failed: ${response.status}`)
      }
    } catch (error) {
      console.error('Delete fact failed:', error)
      throw error
    }
  }

  // ==========================================================================
  // Context Utilities
  // ==========================================================================

  /**
   * Get context statistics for a user
   */
  async getStats(userId: string): Promise<ContextStats> {
    try {
      const response = await fetch(
        `${this.baseUrl}/context/stats?user_id=${encodeURIComponent(userId)}`,
        { method: 'GET', mode: 'cors' }
      )

      if (!response.ok) {
        throw new Error(`Get stats failed: ${response.status}`)
      }

      const data = await response.json()
      return data.stats
    } catch (error) {
      console.error('Get stats failed:', error)
      throw error
    }
  }

  // ==========================================================================
  // Authentication API (/auth/*)
  // ==========================================================================

  /**
   * Login with email and password
   * Returns access token, also sets HTTP-only cookies
   */
  async login(email: string, password: string): Promise<{ access_token: string }> {
    const response = await fetch(`${this.baseUrl}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include', // Send/receive cookies
      body: JSON.stringify({ email, password }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Login failed' }))
      throw new Error(error.detail || 'Login failed')
    }

    return await response.json()
  }

  /**
   * Register a new account
   */
  async register(data: {
    email: string
    password: string
    full_name?: string
    firm_name?: string
    jurisdiction?: string
  }): Promise<{ access_token: string }> {
    const response = await fetch(`${this.baseUrl}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Registration failed' }))
      throw new Error(error.detail || 'Registration failed')
    }

    return await response.json()
  }

  /**
   * Logout - clears auth cookies
   */
  async logout(): Promise<void> {
    await fetch(`${this.baseUrl}/auth/logout`, {
      method: 'POST',
      credentials: 'include',
    })
  }

  /**
   * Check if user is authenticated
   */
  async checkAuth(): Promise<{ authenticated: boolean; user_id?: number; email?: string }> {
    try {
      const response = await fetch(`${this.baseUrl}/auth/check`, {
        method: 'GET',
        credentials: 'include',
      })
      return await response.json()
    } catch {
      return { authenticated: false }
    }
  }

  /**
   * Get current user profile
   */
  async getMe(): Promise<{
    id: number
    email: string
    full_name: string | null
    firm_name: string | null
    jurisdiction: string | null
    created_at: string
  }> {
    const response = await fetch(`${this.baseUrl}/auth/me`, {
      method: 'GET',
      credentials: 'include',
    })

    if (!response.ok) {
      throw new Error('Not authenticated')
    }

    return await response.json()
  }

  /**
   * Refresh access token using refresh cookie
   */
  async refreshToken(): Promise<{ access_token: string }> {
    const response = await fetch(`${this.baseUrl}/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
    })

    if (!response.ok) {
      throw new Error('Token refresh failed')
    }

    return await response.json()
  }

  // ==========================================================================
  // BHR API - Cases (/bhr/cases)
  // ==========================================================================

  /**
   * List all cases for the authenticated user
   */
  async getCases(statusFilter?: 'active' | 'closed' | 'archived'): Promise<any[]> {
    const url = statusFilter
      ? `${this.baseUrl}/bhr/cases?status_filter=${statusFilter}`
      : `${this.baseUrl}/bhr/cases`

    const response = await fetch(url, {
      method: 'GET',
      credentials: 'include',
    })

    if (!response.ok) throw new Error('Failed to get cases')
    return await response.json()
  }

  /**
   * Create a new case
   */
  async createCase(data: {
    case_id: string
    client_name: string
    case_title: string
    jurisdiction?: string
    matter_type?: string
  }): Promise<any> {
    const response = await fetch(`${this.baseUrl}/bhr/cases`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create case' }))
      throw new Error(error.detail)
    }

    return await response.json()
  }

  /**
   * Update a case
   */
  async updateCase(caseId: string, data: {
    client_name?: string
    case_title?: string
    jurisdiction?: string
    matter_type?: string
    status?: string
  }): Promise<any> {
    const response = await fetch(`${this.baseUrl}/bhr/cases/${encodeURIComponent(caseId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify(data),
    })

    if (!response.ok) throw new Error('Failed to update case')
    return await response.json()
  }

  /**
   * Archive (soft delete) a case
   */
  async archiveCase(caseId: string): Promise<void> {
    const response = await fetch(`${this.baseUrl}/bhr/cases/${encodeURIComponent(caseId)}`, {
      method: 'DELETE',
      credentials: 'include',
    })

    if (!response.ok) throw new Error('Failed to archive case')
  }

  // ==========================================================================
  // BHR API - Reports (/bhr/reports)
  // ==========================================================================

  /**
   * Generate a billable hours report
   */
  async generateReport(caseId: string, periodStart?: string, periodEnd?: string): Promise<any> {
    const response = await fetch(`${this.baseUrl}/bhr/reports/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ case_id: caseId, period_start: periodStart, period_end: periodEnd }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to generate report' }))
      throw new Error(error.detail)
    }

    return await response.json()
  }

  /**
   * List all generated reports
   */
  async getReports(caseId?: string): Promise<{ reports: any[] }> {
    const url = caseId
      ? `${this.baseUrl}/bhr/reports?case_id=${encodeURIComponent(caseId)}`
      : `${this.baseUrl}/bhr/reports`

    const response = await fetch(url, {
      method: 'GET',
      credentials: 'include',
    })

    if (!response.ok) throw new Error('Failed to get reports')
    return await response.json()
  }

  /**
   * Get a specific report
   */
  async getReport(reportId: number): Promise<any> {
    const response = await fetch(`${this.baseUrl}/bhr/reports/${reportId}`, {
      method: 'GET',
      credentials: 'include',
    })

    if (!response.ok) throw new Error('Report not found')
    return await response.json()
  }

  // ==========================================================================
  // BHR API - Activity (/bhr/activity)
  // ==========================================================================

  /**
   * List activity snapshots
   */
  async getActivity(options?: {
    case_id?: string
    start_date?: string
    end_date?: string
    limit?: number
    offset?: number
  }): Promise<{ snapshots: any[]; count: number }> {
    const params = new URLSearchParams()
    if (options?.case_id) params.append('case_id', options.case_id)
    if (options?.start_date) params.append('start_date', options.start_date)
    if (options?.end_date) params.append('end_date', options.end_date)
    if (options?.limit) params.append('limit', options.limit.toString())
    if (options?.offset) params.append('offset', options.offset.toString())

    const response = await fetch(`${this.baseUrl}/bhr/activity?${params.toString()}`, {
      method: 'GET',
      credentials: 'include',
    })

    if (!response.ok) throw new Error('Failed to get activity')
    return await response.json()
  }

  /**
   * Reassign activity to a different case
   */
  async reassignActivity(activityId: number, caseId: string): Promise<void> {
    const response = await fetch(
      `${this.baseUrl}/bhr/activity/${activityId}/reassign?case_id=${encodeURIComponent(caseId)}`,
      { method: 'PUT', credentials: 'include' }
    )

    if (!response.ok) throw new Error('Failed to reassign activity')
  }

  /**
   * Delete an activity snapshot
   */
  async deleteActivity(activityId: number): Promise<void> {
    const response = await fetch(`${this.baseUrl}/bhr/activity/${activityId}`, {
      method: 'DELETE',
      credentials: 'include',
    })

    if (!response.ok) throw new Error('Failed to delete activity')
  }
}

export const ragApi = new RAGApiService()
