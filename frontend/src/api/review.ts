import client from './client'

export interface DesignUploadResponse {
  review_id: string
  status: string
  message: string
}

export interface DimensionScore {
  key: string
  dimension: string
  score: number
  weight: number
  issues: string[]
  suggestions: string[]
}

export interface IssueItem {
  priority: 'high' | 'medium' | 'low'
  dimension: string
  description: string
  location: string
  suggestion: string
}

export interface ReviewSummary {
  highlights: string[]
  core_improvements: string[]
  overall_comment: string
  review_conclusion: string
}

export interface FinalScores {
  dimension_scores: DimensionScore[]
  weighted_score: number
  ai_weighted_score: number
  action: 'approve' | 'modify'
}

export interface ReviewDetail {
  review_id: string
  status: 'processing' | 'pending_review' | 'published' | 'failed'
  error_msg?: string
  designer_name?: string
  weighted_score?: number
  dimension_scores?: DimensionScore[]
  issues?: IssueItem[]
  summary?: ReviewSummary
  final_scores?: FinalScores | null
  reviewer_comment?: string
  reviewed_at?: string | null
}

export interface ReviewListItem {
  review_id: string
  status: string
  created_at: string
  weighted_score?: number
}

export interface PendingDesignReview {
  review_id: string
  designer_name: string
  created_at: string
  weighted_score: number
  issue_count: number
  high_issue_count: number
  review_conclusion: string
}

export interface ReviewConfirmPayload {
  action: 'approve' | 'modify'
  reviewer_comment?: string
  modifications?: Array<{ key?: string; dimension?: string; score?: number; comment?: string }>
}

export const reviewApi = {
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return client.post<DesignUploadResponse>('/review/upload', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  getReview: (reviewId: string) =>
    client.get<ReviewDetail>(`/review/reviews/${reviewId}`),

  listReviews: () =>
    client.get<{ items: ReviewListItem[]; total: number }>('/review/reviews'),

  deleteReview: (reviewId: string) =>
    client.delete(`/review/reviews/${reviewId}`),

  listPending: () =>
    client.get<{ items: PendingDesignReview[]; total: number }>('/review/reviews/pending'),

  confirm: (reviewId: string, payload: ReviewConfirmPayload) =>
    client.post<{
      review_id: string
      status: string
      reviewer_comment: string
      reviewed_at: string | null
      final_scores: FinalScores
    }>(`/review/reviews/${reviewId}/confirm`, payload),
}
