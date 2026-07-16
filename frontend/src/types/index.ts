// ─── Auth / User ──────────────────────────────────────────────────────────────

export interface User {
  id: number
  email: string
  full_name: string
  is_active: boolean
  created_at: string
}

// ─── Leads ────────────────────────────────────────────────────────────────────

export type LeadStatus = 'new' | 'qualified' | 'disqualified' | 'contacted'

export interface Lead {
  id: number
  name: string
  email: string
  company: string
  job_title: string
  industry: string
  website?: string
  phone?: string
  notes?: string
  status: LeadStatus
  score?: number
  score_reason?: string
  owner_id: number
  created_at: string
  updated_at: string
}

// ─── Outreach ─────────────────────────────────────────────────────────────────

export type OutreachStatus = 'draft' | 'sent' | 'opened' | 'replied'

export interface OutreachMessage {
  id: number
  lead_id: number
  owner_id: number
  subject: string
  body: string
  status: OutreachStatus
  generated_at: string
  sent_at?: string
  created_at: string
}

// ─── Analytics ────────────────────────────────────────────────────────────────

export interface AnalyticsSummary {
  total_leads: number
  qualified_leads: number
  disqualified_leads: number
  new_leads: number
  contacted_leads: number
  total_outreach: number
  sent_outreach: number
  draft_outreach: number
  replied_outreach: number
  qualification_rate: number
  reply_rate: number
  avg_score: number
}

// ─── API Utilities ────────────────────────────────────────────────────────────

export interface ApiError {
  detail: string
}

export interface PaginationParams {
  skip?: number
  limit?: number
}
